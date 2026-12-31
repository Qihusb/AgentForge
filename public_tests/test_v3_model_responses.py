"""Protocol regressions use an in-memory mock provider, not a real model."""
import httpx
import pytest
from backend.config import Settings
from backend.core.llm.client import LLMClient, LLMError, LLMTruncatedError


@pytest.mark.asyncio
@pytest.mark.parametrize('content', ['', '   '])
async def test_empty_nonstream_answer_is_not_success(content):
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={
        'choices': [{'message': {'role': 'assistant', 'content': content}, 'finish_reason': 'stop'}]}))
    client = LLMClient(Settings(llm_api_key='test', _env_file=None), transport)
    try:
        with pytest.raises(LLMError):
            await client.chat([{'role': 'user', 'content': 'hello'}], 'mock', {}, 'test')
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_truncated_nonstream_answer_is_reported():
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={
        'choices': [{'message': {'role': 'assistant', 'content': 'partial'}, 'finish_reason': 'length'}]}))
    client = LLMClient(Settings(llm_api_key='test', _env_file=None), transport)
    try:
        with pytest.raises(LLMTruncatedError):
            await client.chat([{'role': 'user', 'content': 'hello'}], 'mock', {}, 'test')
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_whitespace_tool_response_without_calls_is_rejected():
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={
        'choices': [{'message': {'role': 'assistant', 'content': '  '}, 'finish_reason': 'stop'}]}))
    client = LLMClient(Settings(llm_api_key='test', _env_file=None), transport)
    try:
        with pytest.raises(LLMError):
            await client.chat_with_tools([{'role': 'user', 'content': 'hello'}], 'mock', [], {}, 'test')
    finally:
        await client.aclose()
