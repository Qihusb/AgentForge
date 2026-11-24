import json
import httpx
import pytest
from pydantic import ValidationError
from backend.api.main import app
from backend.config import Settings
from backend.core.llm.client import LLMClient
from backend.core.llm.registry import ModelRegistry


def settings_for_tests():
    return Settings(_env_file=None, llm_default_model='second', llm_models=[
        {'id': 'first', 'name': '第一个', 'base_url': 'https://first.example/v1', 'api_key': 'secret-one', 'model': 'provider-a'},
        {'id': 'second', 'name': '第二个', 'base_url': 'https://second.example/v1', 'api_key': 'secret-two', 'model': 'provider-b'},
    ])

@pytest.mark.asyncio
async def test_registry_routes_and_hides_credentials():
    calls = []
    def provider(request):
        payload = json.loads(request.content)
        calls.append((request.url.host, request.headers['authorization'], payload['model'], payload['stream']))
        if payload['stream']:
            return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"streamed"}}]}\n\ndata: [DONE]\n\n')
        return httpx.Response(200, json={'choices': [{'message': {'content': 'reply'}}]})
    settings = settings_for_tests()
    registry = ModelRegistry(settings)
    for model_id, old_client in registry.clients.items():
        await old_client.aclose()
        registry.clients[model_id] = LLMClient(old_client.settings, httpx.MockTransport(provider))
    app.state.registry = registry
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            listing = await client.get('/api/models')
            assert listing.json() == {'models': ['first', 'second'], 'names': {'first': '第一个', 'second': '第二个'}, 'default': 'second'}
            assert 'secret' not in listing.text and 'example' not in listing.text
            response = await client.post('/api/chat', json={'model': 'first', 'messages': [{'role': 'user', 'content': 'hi'}]})
            assert response.json()['message']['content'] == 'reply'
            response = await client.post('/api/chat/stream', json={'messages': [{'role': 'user', 'content': 'hi'}]})
            assert 'streamed' in response.text and '"type": "done"' in response.text
            response = await client.post('/api/chat/stream', json={'model': 'unknown', 'messages': [{'role': 'user', 'content': 'hi'}]})
            assert response.status_code == 400
        assert calls == [('first.example', 'Bearer secret-one', 'provider-a', False), ('second.example', 'Bearer secret-two', 'provider-b', True)]
    finally:
        await registry.aclose()


def test_legacy_configuration_and_invalid_models():
    legacy = Settings(_env_file=None, llm_models=[], llm_model='legacy', llm_api_key='secret', llm_default_model='')
    assert legacy.default_model_id() == 'legacy'
    assert legacy.available_models()[0].api_key.get_secret_value() == 'secret'
    model = {'id': 'same', 'name': 'model', 'base_url': 'https://example.com', 'api_key': 'secret', 'model': 'upstream'}
    with pytest.raises(ValidationError):
        Settings(_env_file=None, llm_models=[model, model], llm_default_model='')
    with pytest.raises(ValidationError):
        Settings(_env_file=None, llm_models=[model], llm_default_model='missing')
