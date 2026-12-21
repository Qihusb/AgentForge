"""Tests use fake model responses and temporary projects; no external API."""
import json
import pytest
from pydantic import BaseModel
from backend.core.agent.retrieval_policy import select_retrieval_mode
from backend.core.agent.runtime import Tool, ToolRegistry, run_agent
from backend.core.rag.security import sensitive_path, redact_secrets
from backend.api.main import AgentOptions
from pydantic import ValidationError


@pytest.mark.parametrize('query,ready,expected', [
    ('run_agent', True, 'bm25'), ('项目如何融合检索结果', True, 'vector'),
    ('解释 run_agent 执行循环', True, 'hybrid'), ('解释调用流程', False, 'bm25'),
    ('explain how the search works', True, 'vector'),
])
def test_auto_routing(query, ready, expected):
    assert select_retrieval_mode(query, ready)[0] == expected


def test_sensitive_paths_and_redaction():
    assert sensitive_path('.env')
    assert sensitive_path('config/credentials.json')
    assert sensitive_path('.ssh/id_rsa')
    assert not sensitive_path('src/main.py')
    assert 'example-secret' not in redact_secrets('api_key = "example-secret"')


def test_stale_index_cannot_return_sensitive_file():
    from backend.core.rag.index import search
    chunk = {'name': 'key', 'context': '', 'text': 'example key', 'start_line': 1, 'end_line': 1, 'language': 'api'}
    assert search({'files': {'credentials.json': {'chunks': [chunk]}}}, 'example', mode='bm25', rerank=False) == []


def test_sensitive_file_cannot_be_previewed(tmp_path):
    from backend.core.rag.projects import resolve_preview_path
    (tmp_path / '.env').write_text('secret=example', encoding='utf8')
    with pytest.raises(ValueError):
        resolve_preview_path(tmp_path, '.env')


def test_server_budget_bounds():
    assert AgentOptions().max_steps == 8
    with pytest.raises(ValidationError):
        AgentOptions(max_tool_calls=999)


class EmptyArgs(BaseModel):
    pass


@pytest.mark.asyncio
async def test_multiple_tools_correlate_and_capture_actual_sources():
    registry = ToolRegistry()
    async def read(args):
        return {'path': 'demo.py', 'start_line': 1, 'content': 'def example():\n    pass'}
    registry.register(Tool('read_file', 'read', EmptyArgs, read))
    class Model:
        async def chat_with_tools(self, messages, *args):
            if len(messages) == 1:
                return {'message': {'role': 'assistant', 'tool_calls': [
                    {'id': 'a', 'function': {'name': 'read_file', 'arguments': '{}'}},
                    {'id': 'b', 'function': {'name': 'read_file', 'arguments': '{}'}}]}}
            assert [m['tool_call_id'] for m in messages if m['role'] == 'tool'] == ['a', 'b']
            return {'message': {'role': 'assistant', 'content': 'done'}}
    result = await run_agent(Model(), 'mock', 'test', registry)
    assert result['status'] == 'completed'
    assert len(result['sources']) == 1
    assert result['sources'][0]['path'] == 'demo.py'


@pytest.mark.asyncio
async def test_duplicate_ids_and_total_tool_budget():
    registry = ToolRegistry()
    class Model:
        async def chat_with_tools(self, messages, *args):
            return {'message': {'role': 'assistant', 'tool_calls': [
                {'id': 'same', 'function': {'name': 'missing', 'arguments': '{}'}},
                {'id': 'same', 'function': {'name': 'missing', 'arguments': '{}'}}]}}
    result = await run_agent(Model(), 'mock', 'task', registry)
    assert result['status'] == 'failed'


@pytest.mark.asyncio
async def test_tool_output_limit_is_structured():
    registry = ToolRegistry()
    async def output(args):
        return 'x' * 5000
    registry.register(Tool('large', 'large', EmptyArgs, output))
    class Model:
        async def chat_with_tools(self, messages, *args):
            if len(messages) == 1:
                return {'message': {'role': 'assistant', 'tool_calls': [{'id': 'a', 'function': {'name': 'large', 'arguments': '{}'}}]}}
            assert json.loads(messages[-1]['content'])['code'] == 'output_limit_exceeded'
            return {'message': {'role': 'assistant', 'content': 'too large'}}
    result = await run_agent(Model(), 'mock', 'test', registry, output_limit=300)
    assert result['status'] == 'completed'


@pytest.mark.asyncio
async def test_tool_call_budget_counts_each_call():
    class Model:
        async def chat_with_tools(self, messages, *args):
            return {'message': {'role': 'assistant', 'tool_calls': [
                {'id': str(i), 'function': {'name': 'missing', 'arguments': '{}'}} for i in range(3)]}}
    result = await run_agent(Model(), 'mock', 'task', ToolRegistry(), max_tool_calls=2)
    assert result['status'] == 'limit_reached'
    assert sum(message['role'] == 'tool' for message in result['messages']) == 2


@pytest.mark.asyncio
async def test_retrieval_progress_is_bound_to_real_tool_call(monkeypatch):
    from backend.core.agent import read_tools
    monkeypatch.setattr(read_tools.projects, 'get_project_root', lambda _: '.')
    monkeypatch.setattr(read_tools.projects, 'get_index', lambda _: {'files': {}})
    def search(index, query, top_k, path, language, mode, rerank, progress):
        progress('sparse', 1, 2, None)
        return []
    monkeypatch.setattr(read_tools, 'search', search)
    registry = read_tools.read_only_registry('project')
    events = []
    async def emit(event):
        events.append(event)
    registry.progress = emit
    class Model:
        async def chat_with_tools(self, messages, *args):
            if len(messages) == 1:
                return {'message': {'role': 'assistant', 'tool_calls': [
                    {'id': 'call-1', 'function': {'name': 'retrieve_knowledge', 'arguments': '{"query":"test"}'}}]}}
            return {'message': {'role': 'assistant', 'content': 'done'}}
    result = await run_agent(Model(), 'mock', 'test', registry, on_event=emit)
    assert result['status'] == 'completed'
    progress = [e for e in events if e['type'] == 'retrieval.progress']
    assert len(progress) == 1
    assert progress[0]['call_id'] == 'call-1' and progress[0]['stage'] == 'sparse'


@pytest.mark.asyncio
async def test_api_agent_lifecycle_and_source_persistence(tmp_path, monkeypatch):
    import asyncio
    import httpx
    from types import SimpleNamespace
    from backend.api.main import app
    from backend.core.agent import service
    from backend.core.rag import projects

    monkeypatch.setattr(projects, 'DATA', tmp_path / 'projects.sqlite3')
    root = tmp_path / 'repo'
    root.mkdir()
    (root / 'app.py').write_text('def example():\n    return 1\n', encoding='utf8')
    project = projects.add_project(str(root))
    class Client:
        async def chat_with_tools(self, messages, *args):
            if messages[-1]['role'] != 'tool':
                return {'message': {'role': 'assistant', 'tool_calls': [
                    {'id': 'call-1', 'function': {'name': 'read_file', 'arguments': '{"path":"app.py"}'}}]}}
            return {'message': {'role': 'assistant', 'content': 'app.py contains example'}}
    monkeypatch.setattr(app.state, 'registry', SimpleNamespace(resolve=lambda _: (SimpleNamespace(model='mock'), Client())), raising=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        response = await client.post('/api/agent/read-only/runs', json={'project_id': project['id'], 'task': 'find example'})
        assert response.status_code == 200
        run_id = response.json()['id']
        for _ in range(200):
            state = (await client.get('/api/agent/read-only/runs/' + run_id)).json()
            if state['status'] != 'running': break
            await asyncio.sleep(.01)
        assert state['status'] == 'completed'
        assert state['sources'][0]['path'] == 'app.py'
        assert any(event['type'] == 'tool.completed' for event in state['events'])
        if run_id in service.tasks:
            await service.tasks[run_id]
        persisted = (await client.get('/api/agent/read-only/runs/' + run_id)).json()
        assert persisted['sources'][0]['path'] == 'app.py'
