"""Bounded read-only tools over an explicitly selected project."""
import asyncio
import time
from pydantic import BaseModel, ConfigDict, Field
from backend.core.agent.runtime import Tool, ToolRegistry
from backend.core.rag import projects
from backend.core.rag.index import search
from backend.core.rag.semantic import ModelUnavailable
from typing import Literal
from backend.core.agent.retrieval_policy import select_retrieval_mode
from backend.core.rag.security import redact_secrets


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

class ListArgs(StrictArgs):
    limit: int = Field(default=100, ge=1, le=500)

class ReadArgs(StrictArgs):
    path: str = Field(min_length=1, max_length=1024)
    start_line: int = Field(default=1, ge=1)
    end_line: int = Field(default=200, ge=1)

class SearchArgs(StrictArgs):
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=20, ge=1, le=100)

class KnowledgeArgs(StrictArgs):
    query: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)

class RetrievalPolicy(BaseModel):
    """Caller-controlled cost limits; the model cannot change the mode."""
    mode: Literal["auto", "bm25", "vector", "hybrid"] = "bm25"
    top_k: int = Field(default=5, ge=1, le=20)
    rerank: bool = False
    allow_fallback: bool = True
    path: str = Field(default="", max_length=1024)
    language: Literal["", "python", "markdown", "api", "javascript", "typescript", "vue", "java", "c", "cpp"] = ""


def read_only_registry(project_id: str, policy: RetrievalPolicy | None = None) -> ToolRegistry:
    policy = policy or RetrievalPolicy()
    root = projects.get_project_root(project_id)
    if not root:
        raise ValueError("项目不存在")
    registry = ToolRegistry()

    async def list_files(args):
        files = await asyncio.to_thread(projects.list_project_files, project_id)
        return {"files": files[:args.limit], "truncated": len(files) > args.limit}

    async def read_file(args):
        if args.end_line < args.start_line or args.end_line - args.start_line > 499:
            raise ValueError("行范围无效或超过 500 行")
        def read():
            target = projects.resolve_preview_path(root, args.path)
            with target.open('rb') as f:
                raw = f.read(512 * 1024 + 1)
            if b'\x00' in raw:
                raise ValueError("不支持二进制文件")
            lines = raw[:512 * 1024].decode('utf-8', errors='replace').splitlines()
            return {"path": args.path, "start_line": args.start_line, "content": redact_secrets('\n'.join(lines[args.start_line-1:args.end_line])), "truncated": len(raw) > 512*1024 or len(lines) > args.end_line}
        return await asyncio.to_thread(read)

    async def search_code(args):
        def scan():
            files = projects.list_project_files(project_id)
            matches = []
            for item in files:
                try:
                    target = projects.resolve_preview_path(root, item['path'])
                    if target.stat().st_size > 512 * 1024: continue
                    text = target.read_text(encoding='utf-8')
                except (OSError, ValueError, UnicodeError):
                    continue
                for line_no, line in enumerate(text.splitlines(), 1):
                    if args.query in line:
                        matches.append({"path": item['path'], "line": line_no, "content": redact_secrets(line[:1000])})
                        if len(matches) >= args.limit:
                            return {"matches": matches, "truncated": True}
            return {"matches": matches, "truncated": False}
        return await asyncio.to_thread(scan)

    async def knowledge(args):
        index = await asyncio.to_thread(projects.get_index, project_id)
        loop = asyncio.get_running_loop()
        call_context = registry.current_context
        top_k = min(args.top_k, policy.top_k)
        mode, rerank = policy.mode, policy.rerank
        selection_reason = None
        if mode == "auto":
            mode, selection_reason = select_retrieval_mode(args.query, index.get("vector_status") == "ready")
        reasons = []
        timings = {}
        def search_once(selected_mode, selected_rerank):
            started = time.perf_counter()
            rerank_started = None
            last_stage = None
            last_emit = 0.0
            def report(stage, done, total, eta):
                nonlocal rerank_started, last_stage, last_emit
                if stage == 'loading_reranker' and rerank_started is None:
                    rerank_started = time.perf_counter()
                if registry.progress and call_context:
                    now = time.monotonic()
                    if stage == last_stage and now - last_emit < 0.25 and not (total and done >= total):
                        return
                    last_stage, last_emit = stage, now
                    async def emit_if_current():
                        if registry.current_context == call_context:
                            await registry.progress({"type": "retrieval.progress", **call_context,
                                                     "stage": stage, "done": done, "total": total, "eta": eta})
                    future = asyncio.run_coroutine_threadsafe(emit_if_current(), loop)
                    try:
                        future.result(timeout=2)
                    except Exception:
                        future.cancel()
            try:
                return search(index, args.query, top_k, policy.path, policy.language, selected_mode, selected_rerank, report)
            finally:
                end = time.perf_counter()
                timings['retrieval_latency_ms'] = round(((rerank_started or end) - started) * 1000, 2)
                timings['rerank_latency_ms'] = round((end - rerank_started) * 1000, 2) if rerank_started else 0
        try:
            sources = await asyncio.to_thread(search_once, mode, rerank)
        except ModelUnavailable:
            if not policy.allow_fallback:
                raise
            # Retry without rerank first: an embedding failure still fails here.
            if rerank:
                try:
                    sources = await asyncio.to_thread(search_once, mode, False)
                    rerank = False
                    reasons.append("重排模型不可用，已关闭重排")
                except ModelUnavailable:
                    mode, rerank = 'bm25', False
                    reasons.append("向量模型或索引不可用，已切换 BM25 并关闭重排")
                    sources = await asyncio.to_thread(search_once, mode, rerank)
            else:
                mode = 'bm25'
                reasons.append("向量模型或索引不可用，已切换 BM25")
                sources = await asyncio.to_thread(search_once, mode, False)
        # Stored vectors are implementation data, not useful context for the LLM.
        sources = [{key: redact_secrets(value) if key == "text" and isinstance(value, str) else value for key, value in source.items() if key != "embedding"} for source in sources]
        return {"sources": sources, "requested_mode": policy.mode, "actual_mode": mode,
                "selection_reason": selection_reason, "fallback_used": bool(reasons),
                **timings,
                "requested_rerank": policy.rerank, "actual_rerank": rerank,
                "top_k": top_k, "candidate_limit": max(top_k * 5, 20),
                "fallback_reason": "; ".join(reasons) or None,
                "note": "索引可能不是当前文件快照，请读取文件核对"}

    registry.register(Tool('list_files', '列出当前授权项目的相对文件路径；适合了解目录和查找文件，不读取文件内容。', ListArgs, list_files))
    registry.register(Tool('read_file', '按相对路径及行号读取当前项目的文本源码，返回路径和内容；不修改文件。', ReadArgs, read_file))
    registry.register(Tool('search_code', '对项目文本执行大小写敏感的精确子串搜索，适合定位函数名或符号；不是语义检索。', SearchArgs, search_code))
    registry.register(Tool('retrieve_knowledge', '查询已建立的项目知识索引，查找与自然语言问题或代码符号相关的片段；不是精确文本搜索。', KnowledgeArgs, knowledge))
    return registry
