"""Mocked model and retrieval tests: no real API or local model required."""
import asyncio
import json

import pytest
from backend.core.agent import read_tools
from backend.core.agent.runtime import run_agent
from backend.core.rag.semantic import ModelUnavailable


@pytest.fixture
def project(monkeypatch):
    monkeypatch.setattr(read_tools.projects, "get_project_root", lambda _: ".")
    monkeypatch.setattr(read_tools.projects, "get_index", lambda _: {"files": {}})


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,rerank", [("bm25", False), ("vector", False), ("hybrid", False), ("hybrid", True)])
async def test_modes_and_cost_limit(project, monkeypatch, mode, rerank):
    calls = []
    def fake_search(index, query, top_k, path, language, selected, use_rerank, progress=None):
        calls.append((selected, use_rerank, top_k))
        return [{"path": "example.py", "embedding": [0.1, 0.2]}]
    monkeypatch.setattr(read_tools, "search", fake_search)
    policy = read_tools.RetrievalPolicy(mode=mode, top_k=3, rerank=rerank)
    registry = read_tools.read_only_registry("p", policy)
    result = await registry.invoke("retrieve_knowledge", '{"query":"test","top_k":20}', 1)
    assert calls == [(mode, rerank, 3)]
    assert result["data"]["actual_mode"] == mode
    assert result["data"]["actual_rerank"] == rerank
    assert result["data"]["candidate_limit"] == 20
    assert "embedding" not in result["data"]["sources"][0]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["embedding", "reranker"])
async def test_model_fallback_is_visible(project, monkeypatch, failure):
    def fake_search(index, query, top_k, path, language, mode, rerank, progress=None):
        if failure == "embedding" and mode != "bm25":
            raise ModelUnavailable("embedding")
        if failure == "reranker" and rerank:
            raise ModelUnavailable("reranker")
        return []
    monkeypatch.setattr(read_tools, "search", fake_search)
    registry = read_tools.read_only_registry("p", read_tools.RetrievalPolicy(mode="hybrid", rerank=True))
    data = (await registry.invoke("retrieve_knowledge", '{"query":"test"}', 1))["data"]
    assert data["requested_mode"] == "hybrid"
    assert data["actual_mode"] == ("bm25" if failure == "embedding" else "hybrid")
    assert not data["actual_rerank"]
    assert data["fallback_reason"] and data["sources"] == []


@pytest.mark.asyncio
async def test_strict_mode_does_not_fallback(project, monkeypatch):
    def unavailable(*args):
        raise ModelUnavailable("not available")
    monkeypatch.setattr(read_tools, "search", unavailable)
    registry = read_tools.read_only_registry("p", read_tools.RetrievalPolicy(mode="hybrid", allow_fallback=False))
    assert (await registry.invoke("retrieve_knowledge", '{"query":"test"}', 1))["code"] == "model_unavailable"
    assert (await registry.invoke("retrieve_knowledge", '{"query":42}', 1))["code"] == "invalid_arguments"


@pytest.mark.asyncio
async def test_timeout(project, monkeypatch):
    def slow(*args):
        import time
        time.sleep(.1)
        return []
    monkeypatch.setattr(read_tools, "search", slow)
    registry = read_tools.read_only_registry("p")
    assert (await registry.invoke("retrieve_knowledge", '{"query":"test"}', .01))["code"] == "timeout"


@pytest.mark.asyncio
async def test_agent_receives_retrieval_result_and_emits_metadata(project, monkeypatch):
    monkeypatch.setattr(read_tools, "search", lambda *args: [{"path": "example.py"}])
    registry = read_tools.read_only_registry("p", read_tools.RetrievalPolicy(mode="hybrid"))
    events = []
    async def emit(event):
        events.append(event)
    class Model:
        async def chat_with_tools(self, messages, *args):
            if len(messages) == 1:
                return {"message": {"role": "assistant", "tool_calls": [{"id": "a", "type": "function",
                    "function": {"name": "retrieve_knowledge", "arguments": '{"query":"find"}'}}]}}
            assert json.loads(messages[-1]["content"])["data"]["actual_mode"] == "hybrid"
            return {"message": {"role": "assistant", "content": "done"}}
    result = await run_agent(Model(), "mock", "find", registry, on_event=emit, run_id="test")
    assert result["status"] == "completed"
    assert events[-1]["request_id"] == "test-0"
    assert events[-1]["actual_mode"] == "hybrid"
    assert events[-1]["result_count"] == 1


@pytest.mark.asyncio
async def test_agent_api_accepts_legacy_and_validates_policy(monkeypatch):
    import httpx
    from types import SimpleNamespace
    from backend.api.main import app
    from backend.core.agent import service

    app.state.registry = SimpleNamespace(resolve=lambda _: (SimpleNamespace(model="mock"), object()))
    seen = []
    async def start(project_id, task, client, model, retrieval=None):
        seen.append(retrieval)
        return {"id": "run"}
    monkeypatch.setattr(service, "start", start)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        base = {"project_id": "p", "task": "find"}
        assert (await client.post("/api/agent/read-only/runs", json=base)).status_code == 200
        assert seen[-1] is None
        body = {**base, "retrieval": {"mode": "hybrid", "rerank": True, "top_k": 7}}
        assert (await client.post("/api/agent/read-only/runs", json=body)).status_code == 200
        assert seen[-1].mode == "hybrid" and seen[-1].top_k == 7
        body["retrieval"]["top_k"] = 1000
        assert (await client.post("/api/agent/read-only/runs", json=body)).status_code == 422
