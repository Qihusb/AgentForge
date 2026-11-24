import pytest
from backend.core.rag import index, semantic, projects, conversations

def test_vector_incremental_and_model_change(tmp_path, monkeypatch):
    fingerprint = ['v1']
    calls = []
    monkeypatch.setattr(semantic, 'embedding_fingerprint', lambda: fingerprint[0])
    def embed(texts):
        calls.extend(texts)
        return [[1.0, 0.0] for _ in texts]
    monkeypatch.setattr(semantic, 'embed', embed)
    (tmp_path / 'a.py').write_text('def first():\n    pass\n')
    first = index.build_index(tmp_path)
    assert first['vector_status'] == 'ready' and calls
    calls.clear()
    second = index.build_index(tmp_path, first)
    assert not calls
    (tmp_path / 'b.py').write_text('def second():\n    pass\n')
    third = index.build_index(tmp_path, second)
    assert calls and all(text.startswith('b.py') for text in calls)
    calls.clear()
    fingerprint[0] = 'v2'
    fourth = index.build_index(tmp_path, third)
    assert calls and fourth['embedding_fingerprint'] == 'v2'
    assert index.search(fourth, 'first', mode='vector', rerank=False)

def test_conversation_import_does_not_overwrite_server(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, 'DATA', tmp_path / 'db.sqlite3')
    conversations.upsert({'id': '1', 'title': 'server', 'messages': [], 'updated': 2})
    conversations.upsert({'id': '1', 'title': 'old', 'messages': [], 'updated': 1}, False)
    assert conversations.all_chats()[0]['title'] == 'server'
    conversations.upsert({'id': '1', 'title': 'updated', 'messages': [], 'updated': 3})
    assert conversations.all_chats()[0]['title'] == 'updated'
    assert conversations.delete('1') == 1

def test_import_preserves_divergent_local_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, 'DATA', tmp_path / 'db.sqlite3')
    conversations.upsert({'id': 'same', 'title': 'server', 'messages': [], 'updated': 2})
    local = {'id': 'same', 'title': 'local', 'messages': [], 'updated': 1}
    merged = conversations.import_local([local])
    assert len(merged) == 2
    assert {c['title'] for c in merged} == {'server', 'local（本地备份）'}
    assert len(conversations.import_local([local])) == 2

@pytest.mark.asyncio
async def test_conversation_api_round_trip_and_import(tmp_path, monkeypatch):
    import httpx
    from backend.api.main import app
    monkeypatch.setattr(projects, 'DATA', tmp_path / 'db.sqlite3')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        chat = {'id': 'c1', 'title': 'project', 'messages': [{'role': 'user', 'content': 'hello'}], 'updated': 42, 'projectId': 'p1', 'pinned': True}
        assert (await client.put('/api/conversations/c1', json=chat)).status_code == 200
        result = await client.get('/api/conversations')
        assert result.json() == [chat]
        old = {**chat, 'title': 'local'}
        result = await client.post('/api/conversations/import', json=[old])
        assert len(result.json()['conversations']) == 2
        assert (await client.delete('/api/conversations/c1')).status_code == 200
        assert len((await client.get('/api/conversations')).json()) == 1
