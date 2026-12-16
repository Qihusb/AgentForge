"""Deterministic unit tests; no real model or network is used."""
from pathlib import Path

import pytest
from pydantic import BaseModel

from backend.core.agent.runtime import Tool, ToolRegistry, run_agent
from backend.core.rag.index import chunks_for, search, deduplicate_ranked


class Args(BaseModel):
    query: str


@pytest.mark.asyncio
async def test_registry_validation_and_unknown_tool():
    async def execute(args):
        return args.query

    registry = ToolRegistry()
    registry.register(Tool("find", "find", Args, execute))
    assert (await registry.invoke("missing", "{}", 1))["code"] == "unknown_tool"
    assert (await registry.invoke("find", "{}", 1))["code"] == "invalid_arguments"
    assert (await registry.invoke("find", '{"query":"x"}', 1))["data"] == "x"
    with pytest.raises(ValueError):
        registry.register(Tool("find", "duplicate", Args, execute))


@pytest.mark.asyncio
async def test_agent_stops_repeated_tool_calls():
    async def execute(args):
        return args.query

    class Model:
        async def chat_with_tools(self, *args):
            return {"message": {"role": "assistant", "tool_calls": [{
                "id": "1", "type": "function",
                "function": {"name": "find", "arguments": '{"query":"x"}'},
            }]}}

    registry = ToolRegistry()
    registry.register(Tool("find", "find", Args, execute))
    result = await run_agent(Model(), "test", "task", registry, max_repeats=2)
    assert result["status"] == "limit_reached"
    assert len([m for m in result["messages"] if m["role"] == "tool"]) == 2


def test_python_chunk_and_bm25_search():
    content = "def find_needle():\n    return 'needle'\n"
    chunks = chunks_for(Path("example.py"), content)
    assert any(c["name"] == "find_needle" and c["start_line"] == 1 for c in chunks)
    index = {"files": {"example.py": {"chunks": chunks}}}
    assert search(index, "find_needle", mode="bm25", rerank=False)[0]["path"] == "example.py"


def test_deduplicate_overlapping_chunks():
    docs = [{"path": "a.py", "start_line": 1, "end_line": 10},
            {"path": "a.py", "start_line": 2, "end_line": 10},
            {"path": "b.py", "start_line": 1, "end_line": 10}]
    assert deduplicate_ranked([(0, 3), (1, 2), (2, 1)], docs) == [(0, 3), (2, 1)]
