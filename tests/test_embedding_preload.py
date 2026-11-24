import sys
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from backend.core.rag import semantic


def test_embedding_concurrent_load_is_shared(monkeypatch):
    calls = []
    class Model:
        def __init__(self, path, **kwargs):
            calls.append(path)
            time.sleep(.05)
            self.device = SimpleNamespace(type='cpu')
    monkeypatch.setattr(semantic, '_embedding_models', semantic.OrderedDict())
    monkeypatch.setattr(semantic, 'embedding_device', lambda: 'cpu')
    monkeypatch.setitem(sys.modules, 'sentence_transformers', SimpleNamespace(SentenceTransformer=Model))
    phases = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: semantic.embedding_model('test-model', lambda stage, *_: phases.append(stage)), range(2)))
    assert results[0] is results[1]
    assert calls == ['test-model']
    assert 'embedding_wait' in phases and 'embedding_cached' in phases


def test_preload_disabled_by_default_and_enabled(monkeypatch):
    monkeypatch.setattr('dotenv.dotenv_values', lambda *_: {})
    monkeypatch.delenv('RAG_PRELOAD_EMBEDDING', raising=False)
    assert not semantic.preloading_enabled()
    monkeypatch.setenv('RAG_PRELOAD_EMBEDDING', 'true')
    assert semantic.preloading_enabled()
