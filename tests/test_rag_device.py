import sys
from types import SimpleNamespace
import pytest
from backend.core.rag.semantic import ModelUnavailable, embedding_device

@pytest.mark.parametrize(('setting', 'available', 'expected'), [('auto', True, 'cuda'), ('auto', False, 'cpu'), ('cpu', True, 'cpu'), ('cuda', True, 'cuda')])
def test_device_selection(monkeypatch, setting, available, expected):
    monkeypatch.setenv('RAG_DEVICE', setting)
    monkeypatch.setitem(sys.modules, 'torch', SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: available)))
    assert embedding_device() == expected

def test_explicit_cuda_unavailable(monkeypatch):
    monkeypatch.setenv('RAG_DEVICE', 'cuda')
    monkeypatch.setitem(sys.modules, 'torch', SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False)))
    with pytest.raises(ModelUnavailable, match='CUDA'):
        embedding_device()
