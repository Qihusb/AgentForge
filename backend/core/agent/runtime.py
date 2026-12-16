"""Small, provider-independent Agent loop with bounded tool execution."""
import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from pydantic import BaseModel, ValidationError
from backend.core.rag.semantic import ModelUnavailable


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: type[BaseModel]
    execute: Callable[[BaseModel], Awaitable[Any]]

    def schema(self):
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": self.parameters.model_json_schema()}}


class ToolRegistry:
    def __init__(self):
        self.tools: dict[str, Tool] = {}

    def register(self, tool: Tool):
        if tool.name in self.tools:
            raise ValueError("重复工具名称")
        self.tools[tool.name] = tool

    def schemas(self):
        return [tool.schema() for tool in self.tools.values()]

    async def invoke(self, name: str, arguments: str, timeout: float):
        tool = self.tools.get(name)
        if tool is None:
            return {"status": "error", "code": "unknown_tool", "message": "工具不存在"}
        try:
            args = tool.parameters.model_validate_json(arguments)
        except (ValidationError, ValueError):
            return {"status": "error", "code": "invalid_arguments", "message": "工具参数不符合要求"}
        try:
            data = await asyncio.wait_for(tool.execute(args), timeout=timeout)
            return {"status": "success", "data": data}
        except asyncio.TimeoutError:
            return {"status": "error", "code": "timeout", "message": "工具调用超时"}
        except ModelUnavailable:
            return {"status": "error", "code": "model_unavailable", "message": "检索模型不可用"}
        except (ValueError, OSError) as exc:
            return {"status": "error", "code": "execution_error", "message": str(exc)}


async def run_agent(client, model: str, task: str, registry: ToolRegistry, *, max_steps: int = 12, tool_timeout: float = 15, max_repeats: int = 3, on_event=None, run_id="agent", history=None):
    """Run sequential calls; consumers own policy, persistence and cancellation."""
    # Recent completed conversational turns only; tool messages remain local to a run.
    messages: list[dict[str, Any]] = list(history or []) + [{"role": "user", "content": task}]
    previous = None
    repeats = 0
    for step in range(max_steps):
        request_id = f"{run_id}-{step}"
        response = await client.chat_with_tools(messages, model, registry.schemas(), {}, request_id)
        message = response["message"]
        messages.append(message)
        calls = message.get("tool_calls") or []
        if not calls:
            return {"status": "completed", "answer": message.get("content"), "messages": messages}
        for call in calls:
            fn = call["function"]
            try:
                normalized = json.dumps(json.loads(fn["arguments"]), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            except (ValueError, TypeError):
                normalized = fn["arguments"]
            key = (fn["name"], normalized)
            repeats = repeats + 1 if key == previous else 1
            previous = key
            if repeats > max_repeats:
                return {"status": "limit_reached", "reason": "重复工具调用达到上限", "messages": messages}
            if on_event:
                await on_event({"type": "tool.started", "name": fn["name"], "call_id": call["id"], "step": step + 1, "request_id": request_id})
            started = time.perf_counter()
            result = await registry.invoke(fn["name"], fn["arguments"], tool_timeout)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result, ensure_ascii=False)})
            if on_event:
                data = result.get("data") if isinstance(result.get("data"), dict) else {}
                await on_event({"type": "tool.completed", "name": fn["name"], "call_id": call["id"],
                                "step": step + 1, "request_id": request_id,
                                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                                "status": result["status"], "error_code": result.get("code"),
                                "requested_mode": data.get("requested_mode"), "actual_mode": data.get("actual_mode"),
                                "requested_rerank": data.get("requested_rerank"), "actual_rerank": data.get("actual_rerank"),
                                "top_k": data.get("top_k"), "fallback_reason": data.get("fallback_reason"),
                                "result_count": len(data.get("sources", [])) if "sources" in data else None})
    return {"status": "limit_reached", "reason": "模型轮数达到上限", "messages": messages}
