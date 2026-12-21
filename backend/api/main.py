# FastAPI 服务入口：定义模型对话、项目知识库与会话管理接口。
import json
import asyncio
import logging
import threading
from contextlib import asynccontextmanager
from uuid import uuid4
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import Literal
from backend.config import get_settings
from backend.logging_config import configure_logging
from backend.core.llm.client import LLMError
from backend.core.llm.registry import ModelRegistry
from backend.core.rag import projects, conversations, semantic
from backend.core.rag.index import search
from backend.core.rag.semantic import ModelUnavailable
from backend.core.agent.read_tools import RetrievalPolicy

logging.basicConfig(level=logging.INFO)

# 初始化日志、模型注册表与可选预加载，并在服务关闭时释放客户端。
@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_dir)
    await asyncio.to_thread(projects.recover_interrupted)
    app.state.registry = ModelRegistry(settings)
    preload_task = asyncio.create_task(asyncio.to_thread(semantic.preload_embedding)) if semantic.preloading_enabled() else None
    try:
        yield
    finally:
        if preload_task and not preload_task.done(): preload_task.cancel()
        await app.state.registry.aclose()

app = FastAPI(title="AgentForge", lifespan=lifespan)

# 定义对话消息的角色与文本内容。
class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)

# 定义模型对话请求的消息、模型及生成参数。
class ChatRequest(BaseModel):
    messages: list[Message] = Field(min_length=1)
    model: str | None = None
    temperature: float = Field(default=0.7, ge=0, le=2)
    top_p: float = Field(default=1, gt=0, le=1)
    max_tokens: int = Field(default=2048, gt=0)
    stop: list[str] | None = None

# 检查后端服务是否正常运行。
@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.get("/api/retrieval/models")
async def retrieval_models():
    # Check configured directories only; this does not load models or prove inference works.
    def available(name):
        try:
            semantic.model_path(name)
            return True
        except ModelUnavailable:
            return False
    return {"embedding_directory_available": available("RAG_EMBEDDING_MODEL"),
            "reranker_directory_available": available("RAG_RERANKER_MODEL")}

# 返回可用模型列表、显示名称及默认模型。
@app.get("/api/models")
async def models(request: Request):
    registry = request.app.state.registry
    return {"models": list(registry.models), "names": {item.id: item.name for item in registry.models.values()}, "default": registry.default_id}


# 根据请求中的模型标识获取对应配置和客户端。
def resolve_model(request: Request, model_id: str | None):
    try:
        return request.app.state.registry.resolve(model_id)
    except KeyError:
        raise HTTPException(status_code=400, detail="未知的模型，请刷新模型列表") from None

# 接收会话消息并调用指定模型，返回完整回答及用量。
@app.post("/api/chat")
async def chat(body: ChatRequest, request: Request):
    request_id = str(uuid4())
    options = body.model_dump(include={"temperature", "top_p", "max_tokens", "stop"}, exclude_none=True)
    selected, client = resolve_model(request, body.model)
    try:
        result = await client.chat([m.model_dump() for m in body.messages], selected.model, options, request_id)
    except LLMError as exc:
        raise HTTPException(status_code=502, detail={"request_id": request_id, "message": str(exc)}) from exc
    return {"request_id": request_id, "message": {"role": "assistant", "content": result.content}, "usage": result.usage}


# 以 SSE 流式返回模型回答、完成状态或错误。
@app.post("/api/chat/stream")
async def chat_stream(body: ChatRequest, request: Request):
    request_id = str(uuid4())
    options = body.model_dump(include={"temperature", "top_p", "max_tokens", "stop"}, exclude_none=True)
    messages = [message.model_dump() for message in body.messages]
    selected, client = resolve_model(request, body.model)

    async def events():
        try:
            async for content in client.stream_chat(messages, selected.model, options, request_id):
                yield f"data: {json.dumps({'type': 'delta', 'content': content}, ensure_ascii=False)}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'request_id': request_id})}\n\n"
        except LLMError as exc:
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc), 'request_id': request_id}, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# 定义本地项目导入路径及授权确认。
class ProjectImport(BaseModel):
    path: str = Field(min_length=1)
    authorized: bool

# 定义项目检索的查询、筛选、方式和结果数量。
class SearchRequest(BaseModel):
    query: str = Field(min_length=1)
    path: str = ""
    language: str = ""
    mode: Literal["hybrid", "vector", "bm25"] = "hybrid"
    rerank: bool = True
    top_k: int = Field(default=5, ge=1, le=20)

# 列出已导入项目及其索引状态。
@app.get("/api/projects")
async def project_list():
    return await asyncio.to_thread(projects.list_projects)

# 导入已获授权的本地项目，并在后台启动索引构建。
@app.post("/api/projects")
async def import_project(body: ProjectImport):
    if not body.authorized:
        raise HTTPException(400, "请确认你有权导入该项目")
    try:
        project = await asyncio.to_thread(projects.add_project, body.path)
    except (OSError, ValueError) as exc:
        raise HTTPException(400, "无法访问项目目录") from exc
    if await asyncio.to_thread(projects.start_update, project['id']):
        asyncio.create_task(asyncio.to_thread(projects.update, project['id']))
    return project

# 获取项目详情及已索引文件列表。
@app.get("/api/projects/{project_id}")
async def project_detail(project_id: str):
    project = await asyncio.to_thread(projects.get_project, project_id)
    if not project: raise HTTPException(404, "项目不存在")
    index = json.loads(project.pop('index_json')) if project.get('index_json') else None
    project.pop('index_json', None)
    project['files'] = sorted(index['files']) if index else []
    return project

# 列出项目文件并标记其是否已纳入索引。
@app.get("/api/projects/{project_id}/files")
async def project_files(project_id: str):
    try:
        return {"files": await asyncio.to_thread(projects.list_project_files, project_id)}
    except KeyError: raise HTTPException(404, "项目不存在") from None
    except OSError as exc: raise HTTPException(404, "无法访问项目目录") from exc

# 校验项目内文件路径并返回限量文本预览。
@app.get("/api/projects/{project_id}/file")
async def project_file(project_id: str, path: str):
    root = await asyncio.to_thread(projects.get_project_root, project_id)
    if not root: raise HTTPException(404, "项目不存在")
    try:
        def read_file():
            target = projects.resolve_preview_path(root, path)
            with target.open('rb') as stream:
                data = stream.read(512 * 1024 + 1)
            if b'\x00' in data: raise ValueError('二进制文件不支持文本预览')
            return data[:512 * 1024].decode('utf-8', errors='replace'), len(data) > 512 * 1024
        content, truncated = await asyncio.to_thread(read_file)
    except OSError as exc: raise HTTPException(404, "无法读取文件") from exc
    except ValueError as exc: raise HTTPException(400, str(exc)) from exc
    return {"path": path, "content": content, "truncated": truncated}

# 为指定项目启动后台索引更新。
@app.post("/api/projects/{project_id}/index")
async def rebuild_project(project_id: str):
    if not await asyncio.to_thread(projects.get_project, project_id): raise HTTPException(404, "项目不存在")
    if await asyncio.to_thread(projects.start_update, project_id):
        asyncio.create_task(asyncio.to_thread(projects.update, project_id))
    return {"status": "indexing"}

# 按指定检索方式和筛选条件返回项目来源片段。
@app.post("/api/projects/{project_id}/search")
async def search_project(project_id: str, body: SearchRequest):
    try:
        index = await asyncio.to_thread(projects.get_index, project_id)
    except KeyError: raise HTTPException(404, "项目不存在") from None
    except ValueError as exc: raise HTTPException(409, str(exc)) from None
    try:
        return {"sources": await asyncio.to_thread(search, index, body.query, body.top_k, body.path, body.language, body.mode, body.rerank)}
    except ModelUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


# 以 SSE 推送项目检索进度、结果及错误。
@app.post("/api/projects/{project_id}/search/stream")
async def search_project_stream(project_id: str, body: SearchRequest, request: Request):
    async def events():
        loop = asyncio.get_running_loop()
        queue = asyncio.Queue()
        stopped = threading.Event()
        def report(stage, done, total, eta):
            if stopped.is_set(): raise RuntimeError('检索已取消')
            loop.call_soon_threadsafe(queue.put_nowait, {'type':'progress', 'stage':stage, 'done':done, 'total':total, 'eta':eta})
        async def work():
            try:
                report('preparing', 0, 0, None)
                index = await asyncio.to_thread(projects.get_index, project_id)
                result = await asyncio.to_thread(search, index, body.query, body.top_k, body.path, body.language, body.mode, body.rerank, report)
                await queue.put({'type':'result', 'sources':result})
            except Exception as exc:
                await queue.put({'type':'error', 'message':str(exc) or '检索失败'})
        task = asyncio.create_task(work())
        try:
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=10)
                except asyncio.TimeoutError:
                    yield ': keep-alive\n\n'
                    continue
                yield 'data: ' + json.dumps(item, ensure_ascii=False) + '\n\n'
                if item['type'] in ('result', 'error'): break
        finally:
            stopped.set()
            if not task.done(): task.cancel()
    return StreamingResponse(events(), media_type='text/event-stream', headers={'Cache-Control':'no-cache', 'X-Accel-Buffering':'no'})


# 在本机桌面会话中打开目录选择窗口。
def _choose_local_directory():
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    try:
        root.withdraw()
        root.attributes('-topmost', True)
        return filedialog.askdirectory(parent=root, title='选择已获授权的本地项目', mustexist=True)
    finally:
        root.destroy()


# 仅允许本机调用，打开本地项目目录选择器。
@app.post("/api/projects/choose-directory")
async def choose_project_directory(request: Request):
    if request.client and request.client.host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(403, "只能在本机选择项目目录")
    try:
        path = await asyncio.to_thread(_choose_local_directory)
    except Exception as exc:
        raise HTTPException(503, "无法打开本机目录选择器，请确认后端运行在有桌面会话的本机") from exc
    return {"path": path or None}


# 定义会话标识并允许保存其他会话字段。
class ConversationPayload(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    model_config = {"extra": "allow"}

# 读取服务器保存的所有会话。
@app.get("/api/conversations")
async def list_conversations():
    return await asyncio.to_thread(conversations.all_chats)

# 导入本地会话，不覆盖已有服务器会话。
@app.post("/api/conversations/import")
async def import_conversations(items: list[ConversationPayload]):
    return {"conversations": await asyncio.to_thread(conversations.import_local, [item.model_dump() for item in items])}

# 校验会话标识并保存或更新指定会话。
@app.put("/api/conversations/{chat_id}")
async def save_conversation(chat_id: str, body: ConversationPayload):
    if body.id != chat_id: raise HTTPException(400, "会话标识不匹配")
    await asyncio.to_thread(conversations.upsert, body.model_dump())
    return {"ok": True}

# 删除指定的服务器会话。
@app.delete("/api/conversations/{chat_id}")
async def delete_conversation(chat_id: str):
    await asyncio.to_thread(conversations.delete, chat_id)
    return {"ok": True}


# 阶段 2 只读 Agent 接口；修改与执行工具尚未启用。
class AgentHistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=10000)

class AgentOptions(BaseModel):
    max_steps: int = Field(default=8, ge=1, le=20)
    max_tool_calls: int = Field(default=15, ge=1, le=40)
    temperature: float = Field(default=0.7, ge=0, le=2)
    max_tokens: int = Field(default=2048, ge=1, le=8192)


class ReadOnlyAgentRequest(BaseModel):
    project_id: str
    task: str = Field(min_length=1, max_length=10000)
    model: str | None = None
    retrieval: RetrievalPolicy | None = None
    history: list[AgentHistoryMessage] = Field(default_factory=list, max_length=20)
    options: AgentOptions | None = None

@app.post("/api/agent/read-only/runs")
async def start_read_only_agent(body: ReadOnlyAgentRequest, request: Request):
    from backend.core.agent import service
    selected, client = resolve_model(request, body.model)
    try:
        history = [message.model_dump() for message in body.history]
        if sum(len(message["content"]) for message in history) > 24000:
            raise HTTPException(422, "历史上下文超过字符限制")
        if body.options:
            return await service.start(body.project_id, body.task, client, selected.model, body.retrieval, history, body.options.model_dump())
        if history:
            return await service.start(body.project_id, body.task, client, selected.model, body.retrieval, history)
        return await service.start(body.project_id, body.task, client, selected.model, body.retrieval)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc

@app.get("/api/agent/read-only/runs/{run_id}")
async def get_read_only_agent(run_id: str):
    from backend.core.agent import service
    state = await asyncio.to_thread(service.get, run_id)
    if state is None: raise HTTPException(404, "任务不存在或服务已重启")
    return state

@app.post("/api/agent/read-only/runs/{run_id}/cancel")
async def cancel_read_only_agent(run_id: str):
    from backend.core.agent import service
    if await asyncio.to_thread(service.get, run_id) is None: raise HTTPException(404, "任务不存在")
    return {"cancellation_requested": service.cancel(run_id)}
