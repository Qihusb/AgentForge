# 大模型客户端：封装模型请求、流式与非流式响应、重试及错误处理。
import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx

from backend.config import Settings

logger = logging.getLogger(__name__)


# 表示模型配置、调用或传输过程中的统一错误。
class LLMError(Exception):
    pass


# 表示模型因输出长度限制而提前结束。
class LLMTruncatedError(LLMError):
    """The provider stopped because the output token limit was reached."""


# 保存非流式模型回答和用量统计。
@dataclass(frozen=True)
class LLMResult:
    content: str
    usage: dict[str, int]


# 管理模型 HTTP 连接、并发限制和对话请求。
class LLMClient:
    """Reusable Chat Completions client. Close it when the application stops."""

    # 初始化异步 HTTP 客户端及模型调用并发限制。
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.semaphore = asyncio.Semaphore(max(1, settings.llm_max_concurrency))
        self.client = httpx.AsyncClient(timeout=settings.llm_timeout_seconds, transport=transport)

    # 关闭异步 HTTP 客户端并释放连接。
    async def aclose(self) -> None:
        await self.client.aclose()

    # 校验密钥并构造兼容 Chat Completions 的请求。
    def _request(self, messages: list[dict[str, str]], model: str, options: dict[str, Any], stream: bool) -> httpx.Request:
        if not self.settings.llm_api_key:
            raise LLMError("未配置 LLM_API_KEY")
        return self.client.build_request(
            "POST", self.settings.llm_base_url.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {self.settings.llm_api_key}"},
            json={**options, "model": model, "messages": messages, "stream": stream},
        )

    # 发送请求，并对响应体消费前的暂时性故障进行有限重试。
    async def _send(self, messages: list[dict[str, str]], model: str, options: dict[str, Any], stream: bool) -> httpx.Response:
        # Only retry transient failures before a response body has been consumed.
        for attempt in range(3):
            try:
                response = await self.client.send(self._request(messages, model, options, stream), stream=stream)
                try:
                    response.raise_for_status()
                except httpx.HTTPStatusError:
                    await response.aclose()
                    raise
                return response
            except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError) as exc:
                retryable = not isinstance(exc, httpx.HTTPStatusError) or exc.response.status_code in (429, 502, 503, 504)
                if not retryable or attempt == 2:
                    raise
                await asyncio.sleep(0.2 * (2 ** attempt))
        raise AssertionError("unreachable")

    # 校验模型响应并提取第一条候选结果。
    @staticmethod
    def _first_choice(data: Any) -> dict[str, Any]:
        if not isinstance(data, dict) or not isinstance(data.get("choices"), list) or not data["choices"]:
            raise ValueError("模型响应缺少非空 choices 列表")
        choice = data["choices"][0]
        if not isinstance(choice, dict):
            raise ValueError("模型响应的第一个 choice 格式无效")
        return choice

    # 调用非流式模型接口，返回完整文本和用量信息。
    async def chat(self, messages: list[dict[str, str]], model: str, options: dict[str, Any], request_id: str) -> LLMResult:
        started = time.perf_counter()
        usage: dict[str, int] = {}
        status = "cancelled"
        error_type = None
        try:
            async with self.semaphore:
                response = await self._send(messages, model, options, False)
                data = response.json()
                choice = self._first_choice(data)
                if choice.get("finish_reason") == "length":
                    raise LLMTruncatedError("模型回答因输出 Token 限制而截断")
                content = choice.get("message", {}).get("content")
                if not isinstance(content, str) or not content.strip():
                    raise ValueError("模型响应缺少有效的 message.content")
                usage = data.get("usage") or {}
                status = "success"
                return LLMResult(content, usage)
        except LLMError as exc:
            status, error_type = "error", type(exc).__name__
            logger.exception("模型配置错误 request_id=%s", request_id)
            raise
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
            status, error_type = "error", type(exc).__name__
            logger.exception("模型调用失败 request_id=%s", request_id)
            raise LLMError("模型服务调用失败，请检查配置或稍后重试") from exc
        finally:
            logger.info("LLM request completed", extra={"request_data": {"request_id": request_id, "model": model, "stream": False, "status": status, "latency_ms": round((time.perf_counter() - started) * 1000, 1), "usage": usage or None, "error_type": error_type}})

    async def chat_with_tools(self, messages: list[dict[str, Any]], model: str, tools: list[dict[str, Any]], options: dict[str, Any], request_id: str) -> dict[str, Any]:
        """Return a validated Chat Completions message including tool calls."""
        started = time.perf_counter()
        status = "cancelled"
        error_type = None
        usage = None
        try:
            async with self.semaphore:
                response = await self._send(messages, model, {**options, "tools": tools}, False)
                data = response.json()
                choice = self._first_choice(data)
                if choice.get("finish_reason") == "length":
                    raise LLMTruncatedError("模型工具调用因输出长度限制而截断")
                message = choice.get("message")
                if not isinstance(message, dict) or message.get("role") != "assistant":
                    raise ValueError("模型响应缺少 assistant 消息")
                content, calls = message.get("content"), message.get("tool_calls") or []
                if content is not None and not isinstance(content, str):
                    raise ValueError("模型输出文本格式无效")
                if not isinstance(calls, list) or (not calls and (not content or not content.strip())):
                    raise ValueError("模型未返回文本或工具调用")
                for call in calls:
                    if not isinstance(call, dict) or call.get("type") != "function" or not isinstance(call.get("id"), str) or not call["id"]:
                        raise ValueError("工具调用格式无效")
                    function = call.get("function")
                    if not isinstance(function, dict) or not isinstance(function.get("name"), str) or not function["name"] or not isinstance(function.get("arguments"), str):
                        raise ValueError("工具函数格式无效")
                usage = data.get("usage") or {}
                status = "success"
                return {"message": message, "usage": usage, "finish_reason": choice.get("finish_reason")}
        except LLMError as exc:
            status, error_type = "error", type(exc).__name__
            raise
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
            status, error_type = "error", type(exc).__name__
            raise LLMError("模型不支持工具调用或响应格式无效") from exc
        finally:
            logger.info("LLM tool request completed", extra={"request_data": {"request_id": request_id, "model": model, "stream": False, "status": status, "latency_ms": round((time.perf_counter() - started) * 1000, 1), "usage": usage, "error_type": error_type}})

    # 解析 SSE 增量内容，处理截断和传输错误并记录请求日志。
    async def stream_chat(self, messages: list[dict[str, str]], model: str, options: dict[str, Any], request_id: str) -> AsyncIterator[str]:
        """Yield text deltas from SSE; failures after streaming starts are not retried."""
        started = time.perf_counter()
        usage = None
        status = "cancelled"
        error_type = None
        finish_reason = None
        try:
            async with self.semaphore:
                stream_options = {**options, "stream_options": {"include_usage": True}}
                response = await self._send(messages, model, stream_options, True)
                try:
                    data_lines: list[str] = []
                    async for line in response.aiter_lines():
                        if line.startswith(":"):
                            continue
                        if line.startswith("data:"):
                            data_lines.append(line[5:].removeprefix(" "))
                        elif not line and data_lines:
                            payload = "\n".join(data_lines)
                            data_lines.clear()
                            if payload == "[DONE]":
                                if finish_reason == "length":
                                    raise LLMTruncatedError("回答达到最大输出 Token 限制，内容可能不完整；可在设置中调大后重试。")
                                if finish_reason not in (None, "stop"):
                                    raise LLMError(f"模型提前结束回答（原因：{finish_reason}），已保留收到的内容。")
                                status = "success"
                                return
                            data = json.loads(payload)
                            if isinstance(data, dict) and isinstance(data.get("usage"), dict):
                                usage = data["usage"]
                            # Some providers send a usage-only final event.
                            if isinstance(data, dict) and data.get("choices") == [] and data.get("usage") is not None:
                                continue
                            choice = self._first_choice(data)
                            if choice.get("finish_reason") is not None:
                                finish_reason = choice["finish_reason"]
                            delta = choice.get("delta", {})
                            content = delta.get("content")
                            if content is not None:
                                if not isinstance(content, str):
                                    raise ValueError("流式响应 content 格式无效")
                                yield content
                    raise ValueError("流式响应在 [DONE] 之前结束")
                finally:
                    await response.aclose()
        except LLMError as exc:
            status, error_type = "error", type(exc).__name__
            logger.exception("模型配置错误 request_id=%s", request_id)
            raise
        except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
            status, error_type = "error", type(exc).__name__
            logger.exception("模型流式调用失败 request_id=%s", request_id)
            raise LLMError("回答传输失败，已保留收到的内容，请检查网络或稍后重试。") from exc
        finally:
            logger.info("LLM request completed", extra={"request_data": {"request_id": request_id, "model": model, "stream": True, "status": status, "latency_ms": round((time.perf_counter() - started) * 1000, 1), "usage": usage, "error_type": error_type}})
