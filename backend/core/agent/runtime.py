"""Small, provider-independent Agent loop with bounded tool execution."""
import asyncio
import json
import time
from typing import Any

from backend.core.agent.tool_runtime import Tool, ToolRegistry, bounded_result
from backend.core.agent.context import trim_context
from backend.core.rag.security import redact_secrets


async def run_agent(client, model: str, task: str, registry: ToolRegistry, *, max_steps: int = 12, tool_timeout: float = 15, max_repeats: int = 3, on_event=None, run_id="agent", history=None, system_prompt=None, max_tool_calls=15, output_limit=32000, total_output_limit=128000, model_options=None, emit_model_events=False):
    """Run sequential calls; consumers own policy, persistence and cancellation."""
    # Recent completed conversational turns only; tool messages remain local to a run.
    messages: list[dict[str, Any]] = ([{"role": "system", "content": system_prompt}] if system_prompt else []) + list(history or []) + [{"role": "user", "content": task}]
    previous = None
    repeats = 0
    total_calls = 0
    output_used = 0
    sources = []
    recent_calls = []
    for step in range(max_steps):
        request_id = f"{run_id}-{step}"
        if on_event and emit_model_events:
            await on_event({"type": "model.started", "step": step + 1, "request_id": request_id, "status": "running"})
        bounded_messages = trim_context(messages)
        if bounded_messages is None:
            return {"status": "limit_reached", "reason": "上下文长度达到上限", "error_code": "CONTEXT_LIMIT", "messages": messages}
        messages = bounded_messages
        response = await client.chat_with_tools(messages, model, registry.schemas(), model_options or {}, request_id)
        message = response["message"]
        messages.append(message)
        calls = message.get("tool_calls") or []
        if not calls:
            return {"status": "completed", "answer": message.get("content"), "messages": messages, "sources": sources}
        ids = [call.get("id") for call in calls if isinstance(call, dict)]
        if len(ids) != len(calls) or any(not isinstance(x, str) or not x for x in ids) or len(set(ids)) != len(ids):
            return {"status": "failed", "reason": "模型返回的工具调用 ID 缺失或重复", "messages": messages}
        for call in calls:
            fn = call["function"]
            total_calls += 1
            if total_calls > max_tool_calls:
                return {"status": "limit_reached", "reason": "工具调用次数达到上限", "messages": messages}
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
                try:
                    args_obj = json.loads(fn["arguments"])
                    summary = {k: redact_secrets(str(args_obj[k]))[:160] for k in ("path", "query", "start_line", "end_line", "top_k", "limit") if k in args_obj}
                except (ValueError, TypeError):
                    summary = {}
                await on_event({"type": "tool.started", "name": fn["name"], "call_id": call["id"], "step": step + 1, "request_id": request_id, "arguments": summary})
            started = time.perf_counter()
            registry.current_context = {"step": step + 1, "call_id": call["id"], "name": fn["name"]}
            try:
                result = await registry.invoke(fn["name"], fn["arguments"], tool_timeout)
            finally:
                registry.current_context = None
            tool_definition = registry.tools.get(fn["name"])
            remaining = min(output_limit, tool_definition.output_limit if tool_definition else output_limit, total_output_limit - output_used)
            if remaining <= 0:
                return {"status": "limit_reached", "reason": "工具输出总量达到上限", "messages": messages}
            result = bounded_result(result, remaining)
            content = json.dumps(result, ensure_ascii=False)
            if len(content) > remaining:
                return {"status": "limit_reached", "reason": "工具输出总量达到上限", "messages": messages}
            output_used += len(content)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})
            recent_calls.append((key, content))
            recent_calls = recent_calls[-6:]
            alternating = (len(recent_calls) == 6 and recent_calls[0][0] != recent_calls[1][0]
                           and recent_calls[0::2] == [recent_calls[0]] * 3
                           and recent_calls[1::2] == [recent_calls[1]] * 3)
            data = result.get("data") if isinstance(result.get("data"), dict) else {}
            candidates = []
            if fn["name"] == "retrieve_knowledge":
                candidates = data.get("sources", [])
            elif fn["name"] == "search_code":
                candidates = [{"path": x["path"], "start_line": x["line"], "end_line": x["line"], "text": x["content"]} for x in data.get("matches", [])]
            elif fn["name"] == "read_file" and data.get("path") and data.get("content"):
                candidates = [{"path": data["path"], "start_line": data["start_line"], "end_line": data["start_line"] + len(data["content"].splitlines()) - 1, "text": data["content"]}]
            for source in candidates:
                if len(sources) >= 30:
                    break
                if not isinstance(source, dict) or not source.get("path") or not source.get("start_line") or not source.get("end_line"):
                    continue
                entry = {key: source[key] for key in ("path", "start_line", "end_line", "text", "score") if key in source}
                entry.update(source_id=f"S{len(sources) + 1}", tool_call_id=call["id"], text=str(entry.get("text", ""))[:2000])
                if data.get("actual_mode"):
                    entry["retrieval_mode"] = data["actual_mode"]
                if not any((x["path"], x["start_line"], x["end_line"]) == (entry["path"], entry["start_line"], entry["end_line"]) for x in sources):
                    sources.append(entry)
            if on_event:
                await on_event({"type": "tool.completed", "name": fn["name"], "call_id": call["id"],
                                "step": step + 1, "request_id": request_id,
                                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                                "status": result["status"], "error_code": result.get("code"),
                                "requested_mode": data.get("requested_mode"), "actual_mode": data.get("actual_mode"),
                                "requested_rerank": data.get("requested_rerank"), "actual_rerank": data.get("actual_rerank"),
                                "selection_reason": data.get("selection_reason"),
                                "retrieval_latency_ms": data.get("retrieval_latency_ms"), "rerank_latency_ms": data.get("rerank_latency_ms"),
                                "top_k": data.get("top_k"), "fallback_reason": data.get("fallback_reason"),
                                "result_count": len(data["sources"]) if isinstance(data.get("sources"), list) else len(data["matches"]) if isinstance(data.get("matches"), list) else len(data["files"]) if isinstance(data.get("files"), list) else None})
            if alternating:
                return {"status": "limit_reached", "reason": "重复交替工具调用且结果无变化", "messages": messages}
    return {"status": "limit_reached", "reason": "模型轮数达到上限", "messages": messages}
