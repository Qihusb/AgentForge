"""Bounded read-only tools over an explicitly selected project."""
import asyncio
from pydantic import BaseModel, ConfigDict, Field
from backend.core.agent.runtime import Tool, ToolRegistry
from backend.core.rag import projects
from backend.core.rag.index import search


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


def read_only_registry(project_id: str) -> ToolRegistry:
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
            return {"path": args.path, "start_line": args.start_line, "content": '\n'.join(lines[args.start_line-1:args.end_line]), "truncated": len(raw) > 512*1024 or len(lines) > args.end_line}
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
                        matches.append({"path": item['path'], "line": line_no, "content": line[:1000]})
                        if len(matches) >= args.limit:
                            return {"matches": matches, "truncated": True}
            return {"matches": matches, "truncated": False}
        return await asyncio.to_thread(scan)

    async def knowledge(args):
        index = await asyncio.to_thread(projects.get_index, project_id)
        sources = await asyncio.to_thread(search, index, args.query, args.top_k, '', '', 'bm25', False)
        return {"sources": sources, "note": "索引可能不是当前文件快照，请读取文件核对"}

    registry.register(Tool('list_files', '列出授权项目文件', ListArgs, list_files))
    registry.register(Tool('read_file', '读取授权项目的文本文件', ReadArgs, read_file))
    registry.register(Tool('search_code', '精确搜索授权项目代码', SearchArgs, search_code))
    registry.register(Tool('retrieve_knowledge', '从项目知识索引检索相关片段', KnowledgeArgs, knowledge))
    return registry
