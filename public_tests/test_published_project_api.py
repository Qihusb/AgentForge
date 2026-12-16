import asyncio
import httpx
import pytest
from backend.api.main import app
from backend.core.rag import projects, semantic

@pytest.fixture(autouse=True)
def skip_real_models(monkeypatch):
    def unavailable(): raise semantic.ModelUnavailable("未配置模型")
    monkeypatch.setattr(semantic, "embedding_fingerprint", unavailable)

@pytest.mark.asyncio
async def test_project_import_index_and_search(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, 'DATA', tmp_path / 'state' / 'db.sqlite3')
    root = tmp_path / 'repo'
    root.mkdir()
    (root / 'app.py').write_text('def calculate_total(items):\n    return sum(items)\n', encoding='utf-8')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        rejected = await client.post('/api/projects', json={'path': str(root), 'authorized': False})
        assert rejected.status_code == 400
        response = await client.post('/api/projects', json={'path': str(root), 'authorized': True})
        assert response.status_code == 200
        pid = response.json()['id']
        for _ in range(100):
            detail = (await client.get('/api/projects/' + pid)).json()
            if detail['status'] != 'indexing': break
            await asyncio.sleep(.02)
        assert detail['status'] == 'ready'
        assert 'app.py' in detail['files']
        result = await client.post('/api/projects/' + pid + '/search', json={'query': 'calculate_total', 'mode': 'bm25', 'rerank': False})
        assert result.status_code == 200
        assert result.json()['sources'][0]['path'] == 'app.py'
        assert result.json()['sources'][0]['start_line'] == 1

@pytest.mark.asyncio
async def test_local_directory_chooser_cancel_and_selection(monkeypatch):
    import importlib
    api = importlib.import_module('backend.api.main')
    monkeypatch.setattr(api, '_choose_local_directory', lambda: '')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        result = await client.post('/api/projects/choose-directory')
        assert result.status_code == 200
        assert result.json()['path'] is None
        monkeypatch.setattr(api, '_choose_local_directory', lambda: 'C:/sample')
        result = await client.post('/api/projects/choose-directory')
        assert result.json()['path'] == 'C:/sample'
