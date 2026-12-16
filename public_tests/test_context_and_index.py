import copy
from pathlib import Path

import pytest
from backend.core.agent.runtime import ToolRegistry, run_agent
from backend.core.rag import index, semantic


@pytest.mark.asyncio
async def test_agent_includes_previous_turns():
    class Model:
        async def chat_with_tools(self, messages, *args):
            assert messages == [
                {'role': 'user', 'content': 'Explain RRF.'},
                {'role': 'assistant', 'content': 'RRF uses a constant of 60.'},
                {'role': 'user', 'content': 'Why that constant?'},
            ]
            return {'message': {'role': 'assistant', 'content': 'It moderates rank differences.'}}
    history = [{'role': 'user', 'content': 'Explain RRF.'},
               {'role': 'assistant', 'content': 'RRF uses a constant of 60.'}]
    result = await run_agent(Model(), 'mock', 'Why that constant?', ToolRegistry(), history=history)
    assert result['status'] == 'completed'
    assert len(history) == 2


@pytest.mark.asyncio
async def test_agent_api_forwards_history_and_rejects_oversized(monkeypatch):
    import httpx
    from types import SimpleNamespace
    from backend.api.main import app
    from backend.core.agent import service

    app.state.registry = SimpleNamespace(resolve=lambda _: (SimpleNamespace(model='mock'), object()))
    seen = []
    async def start(project, task, client, model, retrieval, history):
        seen.append(history)
        return {'id': 'r'}
    monkeypatch.setattr(service, 'start', start)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        history = [{'role': 'user', 'content': '分析混合检索'}, {'role': 'assistant', 'content': '使用 RRF'}]
        request = {'project_id': 'p', 'task': '为什么用 60？', 'history': history}
        assert (await client.post('/api/agent/read-only/runs', json=request)).status_code == 200
        assert seen == [history]
        request['history'] = [{'role': 'user', 'content': 'a' * 9000}] * 3
        assert (await client.post('/api/agent/read-only/runs', json=request)).status_code == 422
        request['history'] = [{'role': 'system', 'content': 'invalid'}]
        assert (await client.post('/api/agent/read-only/runs', json=request)).status_code == 422


@pytest.mark.parametrize('extension,language', [('.js', 'javascript'), ('.ts', 'typescript'), ('.vue', 'vue'),
                                                ('.java', 'java'), ('.c', 'c'), ('.cpp', 'cpp')])
def test_new_languages_are_indexed_and_searchable(tmp_path, monkeypatch, extension, language):
    monkeypatch.setattr(semantic, 'embedding_fingerprint', lambda: (_ for _ in ()).throw(semantic.ModelUnavailable()))
    (tmp_path / ('example' + extension)).write_text('function uniqueToken() { return 42; }\n', encoding='utf8')
    built = index.build_index(tmp_path)
    result = index.search(built, 'uniqueToken', mode='bm25', rerank=False, language=language)
    assert result[0]['language'] == language
    assert result[0]['start_line'] == 1


def test_cached_sparse_stats_match_legacy_and_filters(tmp_path, monkeypatch):
    monkeypatch.setattr(semantic, 'embedding_fingerprint', lambda: (_ for _ in ()).throw(semantic.ModelUnavailable()))
    (tmp_path / 'a.py').write_text('def hello():\n    return 1\n', encoding='utf8')
    (tmp_path / 'b.py').write_text('def hello_again():\n    return hello()\n', encoding='utf8')
    optimized = index.build_index(tmp_path)
    legacy = copy.deepcopy(optimized)
    legacy.pop('sparse_stats')
    for item in legacy['files'].values():
        for chunk in item['chunks']:
            chunk.pop('term_counts')
    for path in ('', 'a.py'):
        assert index.search(optimized, 'hello', path_filter=path, mode='bm25', rerank=False) == index.search(legacy, 'hello', path_filter=path, mode='bm25', rerank=False)


def test_dense_mode_skips_sparse_tokenization(monkeypatch):
    monkeypatch.setattr(semantic, 'embedding_fingerprint', lambda: 'same')
    monkeypatch.setattr(semantic, 'embed', lambda _: [[1.0, 0.0]])
    doc = {'name': 'a', 'text': 'hello', 'start_line': 1, 'end_line': 1, 'language': 'python', 'embedding': [1.0, 0.0]}
    database = {'files': {'a.py': {'chunks': [doc]}}, 'vector_status': 'ready', 'embedding_fingerprint': 'same'}
    original = index.tokens
    calls = []
    monkeypatch.setattr(index, 'tokens', lambda text: calls.append(text) or original(text))
    assert index.search(database, 'hello', mode='vector', rerank=False)
    assert calls == ['hello']
