"""只读工具注册、参数校验与执行。"""
import asyncio
import json
from dataclasses import dataclass
from typing import Any, Awaitable, Callable
from pydantic import BaseModel, ValidationError
from backend.core.rag.semantic import ModelUnavailable


def bounded_result(result, limit):
    """Keep useful provenance for common outputs, or return a structured error."""
    if len(json.dumps(result, ensure_ascii=False)) <= limit:
        return result
    data = result.get("data")
    if isinstance(data, dict):
        data = dict(data)
        if isinstance(data.get("content"), str):
            data["content"] = data["content"][:max(0, min(2000, limit - 1000))]
            data["truncated"] = True
        if isinstance(data.get("sources"), list):
            data["sources"] = [{**item, "text": str(item.get("text", ""))[:500]} for item in data["sources"][:3] if isinstance(item, dict)]
        if isinstance(data.get("matches"), list):
            data["matches"] = data["matches"][:5]
        if isinstance(data.get("files"), list):
            data["files"] = data["files"][:20]
        candidate = {"status": result.get("status", "success"), "data": data, "truncated": True}
        if len(json.dumps(candidate, ensure_ascii=False)) <= limit:
            return candidate
    return {"status": "error", "code": "output_limit_exceeded", "message": "工具输出过长，请缩小查询范围", "truncated": True}


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: type[BaseModel]
    execute: Callable[[BaseModel], Awaitable[Any]]
    permission_level: str = "READ_ONLY"
    timeout: float | None = None
    output_limit: int = 32000

    def schema(self):
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": self.parameters.model_json_schema()}}


class ToolRegistry:
    def __init__(self):
        self.tools: dict[str, Tool] = {}
        self.progress = None
        self.current_context = None

    def register(self, tool: Tool):
        if tool.name in self.tools:
            raise ValueError("重复工具名称")
        if tool.permission_level != "READ_ONLY":
            raise ValueError("当前运行时只允许注册只读工具")
        if tool.output_limit < 1 or (tool.timeout is not None and tool.timeout <= 0):
            raise ValueError("工具限制无效")
        self.tools[tool.name] = tool

    def schemas(self):
        return [tool.schema() for tool in self.tools.values()]

    async def invoke(self, name: str, arguments: str, timeout: float):
        tool = self.tools.get(name)
        if tool is None:
            return {"status": "error", "code": "unknown_tool", "message": "工具不存在"}
        # Registration is not an authorization boundary: validate again at execution.
        if tool.permission_level != "READ_ONLY":
            return {"status": "error", "code": "permission_denied", "message": "当前任务仅允许只读工具"}
        try:
            args = tool.parameters.model_validate_json(arguments)
        except (ValidationError, ValueError):
            return {"status": "error", "code": "invalid_arguments", "message": "工具参数不符合要求"}
        try:
            data = await asyncio.wait_for(tool.execute(args), timeout=min(timeout, tool.timeout) if tool.timeout is not None else timeout)
            return {"status": "success", "data": data}
        except asyncio.TimeoutError:
            return {"status": "error", "code": "timeout", "message": "工具调用超时"}
        except ModelUnavailable:
            return {"status": "error", "code": "model_unavailable", "message": "检索模型不可用"}
        except ValueError as exc:
            return {"status": "error", "code": "execution_error", "message": str(exc)}
        except OSError:
            return {"status": "error", "code": "execution_error", "message": "文件访问失败"}
        except Exception:
            return {"status": "error", "code": "execution_error", "message": "工具执行失败"}
