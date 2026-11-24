import pytest
from backend.core.rag import semantic

@pytest.fixture(autouse=True)
def skip_real_models(monkeypatch):
    def unavailable(): raise semantic.ModelUnavailable("未配置模型")
    monkeypatch.setattr(semantic, "embedding_fingerprint", unavailable)

from pathlib import Path
from backend.core.rag.index import build_index, search


def test_index_incremental_and_search(tmp_path: Path):
    (tmp_path / 'main.py').write_text('def greet(name):\n    return "hello " + name\n', encoding='utf-8')
    (tmp_path / 'README.md').write_text('# Overview\nThe greet function says hello.\n', encoding='utf-8')
    (tmp_path / '.git').mkdir()
    (tmp_path / '.git' / 'hidden.py').write_text('def secret(): pass', encoding='utf-8')
    index = build_index(tmp_path)
    assert set(index['files']) == {'main.py', 'README.md'}
    result = search(index, 'greet', path_filter='main.py', mode='bm25', rerank=False)
    assert result and result[0]['start_line'] == 1 and result[0]['end_line'] == 2
    assert not search(index, 'greet', language='api', mode='bm25', rerank=False)
    unchanged = build_index(tmp_path, index)
    assert unchanged['files']['main.py'] == index['files']['main.py']
    (tmp_path / 'main.py').write_text('def updated():\n    pass\n', encoding='utf-8')
    updated = build_index(tmp_path, unchanged)
    assert updated['files']['main.py']['hash'] != index['files']['main.py']['hash']
    assert search(updated, 'updated', mode='bm25', rerank=False)[0]['name'] == 'updated'
