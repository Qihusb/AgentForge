import sys
from types import SimpleNamespace
import pytest
from backend.core.rag import semantic

@pytest.mark.parametrize('setting,available,expected', [('cpu', True, 'cpu'), ('auto', True, 'cuda'), ('auto', False, 'cpu'), ('cuda', True, 'cuda')])
def test_reranker_device(monkeypatch, setting, available, expected):
    monkeypatch.setenv('RAG_RERANKER_DEVICE', setting)
    monkeypatch.setitem(sys.modules, 'torch', SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: available)))
    assert semantic.reranker_device() == expected

def test_reranker_cuda_unavailable(monkeypatch):
    monkeypatch.setenv('RAG_RERANKER_DEVICE', 'cuda')
    monkeypatch.setitem(sys.modules, 'torch', SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False)))
    with pytest.raises(semantic.ModelUnavailable, match='CUDA'): semantic.reranker_device()

def test_prediction_oom_has_actionable_error():
    class Model:
        def predict(self, pairs, **kwargs):
            assert kwargs['batch_size'] == 1
            raise RuntimeError('CUDA out of memory')
    with pytest.raises(semantic.ModelUnavailable, match='RAG_RERANKER_DEVICE=cpu'):
        semantic._predict_reranker(Model(), [('query', 'text')])

def test_reranker_cache_separates_devices(monkeypatch):
    created = []
    class Model:
        def __init__(self, path, **kwargs): created.append(kwargs['device'])
    monkeypatch.setitem(sys.modules, 'sentence_transformers', SimpleNamespace(CrossEncoder=Model))
    semantic._load_reranker.cache_clear()
    try:
        assert semantic._load_reranker('model', 'cpu') is semantic._load_reranker('model', 'cpu')
        assert semantic._load_reranker('model', 'cuda') is not semantic._load_reranker('model', 'cpu')
        assert created == ['cpu', 'cuda']
    finally: semantic._load_reranker.cache_clear()
