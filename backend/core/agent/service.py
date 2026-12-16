"""Read-only Agent runs; writing and test execution remain disabled."""
import asyncio
from uuid import uuid4
from backend.core.agent.runtime import run_agent
from backend.core.agent.read_tools import read_only_registry
from backend.core.rag.projects import connect
import json
import logging

logger = logging.getLogger(__name__)

runs = {}
tasks = {}

def save(state):
    with connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS agent_runs (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        db.execute("INSERT OR REPLACE INTO agent_runs VALUES (?, ?)", (state['id'], json.dumps(state, ensure_ascii=False)))

def get(run_id):
    if run_id in runs:
        return runs[run_id]
    with connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS agent_runs (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        row = db.execute("SELECT data FROM agent_runs WHERE id=?", (run_id,)).fetchone()
    if not row: return None
    state = json.loads(row['data'])
    if state['status'] == 'running':
        state.update(status='interrupted', reason='服务重启或任务中断')
        save(state)
    return state


async def start(project_id, task, client, model, retrieval=None, history=None):
    registry = await asyncio.to_thread(read_only_registry, project_id, retrieval) if retrieval else await asyncio.to_thread(read_only_registry, project_id)
    run_id = uuid4().hex
    state = {"id": run_id, "project_id": project_id, "status": "running", "events": []}
    runs[run_id] = state
    await asyncio.to_thread(save, state.copy())
    async def emit(event):
        state["events"].append(event)
        await asyncio.to_thread(save, json.loads(json.dumps(state, ensure_ascii=False)))
    async def work():
        try:
            # A cold local reranker can exceed the generic 15-second runtime default.
            result = await run_agent(client, model, task, registry, on_event=emit, run_id=run_id, tool_timeout=120, history=history)
            state.update({key: value for key, value in result.items() if key != 'messages'})
        except asyncio.CancelledError:
            state['status'] = 'cancelled'
            raise
        except Exception:
            logger.exception('Agent run failed: %s', run_id)
            state.update(status='failed', reason='模型或工具调用失败，请检查服务配置及日志')
        finally:
            await asyncio.to_thread(save, state.copy())
            tasks.pop(run_id, None)
    tasks[run_id] = asyncio.create_task(work())
    def completed(task):
        # A task cancelled before its coroutine starts never enters its finally block.
        if task.cancelled() and state['status'] == 'running':
            state['status'] = 'cancelled'
            save(state)
        tasks.pop(run_id, None)
    tasks[run_id].add_done_callback(completed)
    return state

def cancel(run_id):
    task = tasks.get(run_id)
    if task:
        task.cancel()
        return True
    return False
