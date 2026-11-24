import httpx
import pytest
from backend.config import Settings
from backend.core.llm.client import LLMClient, LLMError

@pytest.mark.asyncio
async def test_chat_sends_messages_and_reads_usage():
    def handler(request):
        assert request.url.path == "/chat/completions"
        assert b"hello" in request.content
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}], "usage": {"total_tokens": 3}})
    client = LLMClient(Settings(llm_api_key="test"), httpx.MockTransport(handler))
    result = await client.chat([{"role": "user", "content": "hello"}], "model", {}, "id")
    assert result.content == "hi"
    assert result.usage["total_tokens"] == 3

@pytest.mark.asyncio
async def test_provider_failure_is_wrapped():
    client = LLMClient(Settings(llm_api_key="test"), httpx.MockTransport(lambda request: httpx.Response(500)))
    with pytest.raises(LLMError):
        await client.chat([], "model", {}, "id")

@pytest.mark.asyncio
async def test_retry_and_reuse():
    calls = 0
    def handler(request):
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(502)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})
    client = LLMClient(Settings(llm_api_key="test"), httpx.MockTransport(handler))
    try:
        assert (await client.chat([], "model", {}, "id")).content == "ok"
        assert (await client.chat([], "model", {}, "id2")).content == "ok"
        assert calls == 3
    finally:
        await client.aclose()
    assert client.client.is_closed

@pytest.mark.asyncio
async def test_empty_choices_logs_diagnostic(caplog):
    client = LLMClient(Settings(llm_api_key="test"), httpx.MockTransport(lambda request: httpx.Response(200, json={"choices": []})))
    try:
        with pytest.raises(LLMError):
            await client.chat([], "model", {}, "req-empty")
        assert "非空 choices" in caplog.text
        assert "req-empty" in caplog.text
    finally:
        await client.aclose()

@pytest.mark.asyncio
async def test_stream_deltas_and_truncated_stream():
    body = 'data: {"choices":[{"delta":{"content":"你"}}]}\n\ndata: {"choices":[{"delta":{"content":"好"}}]}\n\ndata: [DONE]\n\n'
    client = LLMClient(Settings(llm_api_key="test"), httpx.MockTransport(lambda request: httpx.Response(200, text=body)))
    try:
        assert [chunk async for chunk in client.stream_chat([], "model", {}, "stream-id")] == ["你", "好"]
    finally:
        await client.aclose()
    client = LLMClient(Settings(llm_api_key="test"), httpx.MockTransport(lambda request: httpx.Response(200, text='data: {"choices":[{"delta":{"content":"x"}}]}\n\n')))
    try:
        with pytest.raises(LLMError):
            _ = [chunk async for chunk in client.stream_chat([], "model", {}, "stream-id")]
    finally:
        await client.aclose()

@pytest.mark.asyncio
async def test_stream_usage_is_recorded_and_requested(caplog):
    import json
    import logging
    def handler(request):
        assert json.loads(request.content)['stream_options'] == {'include_usage': True}
        body = 'data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: {"choices":[],"usage":{"prompt_tokens":4,"completion_tokens":2,"total_tokens":6}}\n\ndata: [DONE]\n\n'
        return httpx.Response(200, text=body)
    client = LLMClient(Settings(llm_api_key='test'), httpx.MockTransport(handler))
    try:
        with caplog.at_level(logging.INFO, logger='backend.core.llm.client'):
            assert [part async for part in client.stream_chat([], 'model', {}, 'usage-id')] == ['ok']
        record = next(r.request_data for r in caplog.records if getattr(r, 'request_data', {}).get('request_id') == 'usage-id')
        assert record['usage']['total_tokens'] == 6
        assert record['status'] == 'success'
    finally:
        await client.aclose()

@pytest.mark.asyncio
async def test_missing_stream_usage_is_null(caplog):
    import logging
    client = LLMClient(Settings(llm_api_key='test'), httpx.MockTransport(lambda request: httpx.Response(200, text='data: [DONE]\n\n')))
    try:
        with caplog.at_level(logging.INFO, logger='backend.core.llm.client'):
            assert [part async for part in client.stream_chat([], 'model', {}, 'no-usage')] == []
        record = next(r.request_data for r in caplog.records if getattr(r, 'request_data', {}).get('request_id') == 'no-usage')
        assert record['usage'] is None
    finally:
        await client.aclose()

def test_json_file_logging(tmp_path):
    import json
    import logging
    from backend.logging_config import configure_logging
    logger = logging.getLogger('backend.core.llm.client')
    configure_logging(str(tmp_path))
    configure_logging(str(tmp_path))
    handlers = [h for h in logger.handlers if getattr(h, 'baseFilename', None) == str(tmp_path / 'llm.jsonl')]
    assert len(handlers) == 1
    try:
        logger.info('LLM request completed', extra={'request_data': {'request_id': 'test-id', 'usage': None}})
        handlers[0].flush()
        record = json.loads((tmp_path / 'llm.jsonl').read_text(encoding='utf-8'))
        assert record['request_id'] == 'test-id'
        assert record['usage'] is None
        assert record['timestamp']
    finally:
        logger.removeHandler(handlers[0])
        handlers[0].close()

@pytest.mark.asyncio
async def test_stream_reports_token_limit_after_partial_answer():
    from backend.core.llm.client import LLMTruncatedError
    body = 'data: {"choices":[{"delta":{"content":"partial"},"finish_reason":null}]}\n\ndata: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\ndata: [DONE]\n\n'
    client = LLMClient(Settings(llm_api_key='test'), httpx.MockTransport(lambda request: httpx.Response(200, text=body)))
    result = []
    try:
        with pytest.raises(LLMTruncatedError, match='Token'):
            async for chunk in client.stream_chat([], 'model', {}, 'limited'):
                result.append(chunk)
        assert result == ['partial']
    finally:
        await client.aclose()
