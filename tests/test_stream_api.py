import pytest
from httpx import ASGITransport, AsyncClient
from backend.api.main import app
from backend.core.llm.client import LLMError
from types import SimpleNamespace

class FakeRegistry:
    def __init__(self, client):
        self.client = client
    def resolve(self, model_id):
        return SimpleNamespace(model="model"), self.client

@pytest.mark.asyncio
async def test_stream_endpoint_emits_deltas_and_done():
    class FakeClient:
        async def stream_chat(self, messages, model, options, request_id):
            assert messages[0]['content'] == 'hello'
            yield '你'
            yield '好'
    app.state.registry = FakeRegistry(FakeClient())
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        response = await client.post('/api/chat/stream', json={'messages': [{'role': 'user', 'content': 'hello'}]})
    assert response.status_code == 200
    assert response.headers['content-type'].startswith('text/event-stream')
    assert '"content": "你"' in response.text
    assert '"content": "好"' in response.text
    assert '"type": "done"' in response.text

@pytest.mark.asyncio
async def test_stream_endpoint_reports_error_after_partial_output():
    class FakeClient:
        async def stream_chat(self, messages, model, options, request_id):
            yield 'partial'
            raise LLMError('连接失败')
    app.state.registry = FakeRegistry(FakeClient())
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        response = await client.post('/api/chat/stream', json={'messages': [{'role': 'user', 'content': 'hello'}]})
    assert 'partial' in response.text
    assert '"type": "error"' in response.text
    assert '"type": "done"' not in response.text
