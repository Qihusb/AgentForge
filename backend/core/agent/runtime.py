"""Small, provider-independent Agent loop with bounded tool execution."""
import asyncio
import json
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from pydantic import BaseModel, ValidationError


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
        except (ValueError, OSError) as exc:
            return {"status": "error", "code": "execution_error", "message": str(exc)}


async def run_agent(client, model: str, task: str, registry: ToolRegistry, *, max_steps: int = 12, tool_timeout: float = 15, max_repeats: int = 3, on_event=None):
    """Run sequential calls; consumers own policy, persistence and cancellation."""
    messages: list[dict[str, Any]] = [{"role": "user", "content": task}]
    previous = None
    repeats = 0
    for step in range(max_steps):
        response = await client.chat_with_tools(messages, model, registry.schemas(), {}, f"agent-{step}")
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
                await on_event({"type": "tool.started", "name": fn["name"], "call_id": call["id"]})
            result = await registry.invoke(fn["name"], fn["arguments"], tool_timeout)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result, ensure_ascii=False)})
            if on_event:
                await on_event({"type": "tool.completed", "name": fn["name"], "call_id": call["id"], "result": result})
    return {"status": "limit_reached", "reason": "模型轮数达到上限", "messages": messages}
