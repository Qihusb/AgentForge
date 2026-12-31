"""Read-only Agent runs; writing and test execution remain disabled."""
import asyncio
from uuid import uuid4
from backend.core.agent.runtime import run_agent
from backend.core.agent.read_tools import read_only_registry
from backend.core.agent.prompts import READ_ONLY_AGENT_PROMPT
from backend.core.llm.client import LLMError, LLMTruncatedError
from backend.core.rag.projects import connect
import json
import logging
from datetime import datetime, timezone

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


async def start(project_id, task, client, model, retrieval=None, history=None, options=None):
    registry = await asyncio.to_thread(read_only_registry, project_id, retrieval) if retrieval else await asyncio.to_thread(read_only_registry, project_id)
    run_id = uuid4().hex
    state = {"id": run_id, "project_id": project_id, "status": "running", "events": []}
    runs[run_id] = state
    await asyncio.to_thread(save, state.copy())
    async def emit(event, terminal=False):
        if state['status'] != 'running' and not terminal:
            return
        state["events"].append({**event, "run_id": run_id, "sequence": len(state["events"]) + 1,
                                "timestamp": datetime.now(timezone.utc).isoformat()})
        await asyncio.to_thread(save, json.loads(json.dumps(state, ensure_ascii=False)))
    registry.progress = emit
    await emit({"type": "run.started", "status": "running"})
    async def work():
        try:
            # A cold local reranker can exceed the generic 15-second runtime default.
            opts = options or {}
            result = await asyncio.wait_for(run_agent(client, model, task, registry, on_event=emit, run_id=run_id, tool_timeout=120, history=history,
                system_prompt=READ_ONLY_AGENT_PROMPT, max_steps=opts.get("max_steps", 8), max_tool_calls=opts.get("max_tool_calls", 15),
                model_options={"temperature": opts.get("temperature", 0.7), "max_tokens": opts.get("max_tokens", 2048)},
                emit_model_events=True), timeout=300)
            state.update({key: value for key, value in result.items() if key != 'messages'})
        except asyncio.TimeoutError:
            state.update(status='timeout', reason='任务执行超时')
        except asyncio.CancelledError:
            state['status'] = 'cancelled'
            raise
        except LLMTruncatedError as exc:
            logger.warning('Agent model response truncated: %s', run_id)
            state.update(status='failed', reason=str(exc), error_code='MODEL_TRUNCATED')
        except LLMError as exc:
            logger.warning('Agent model request failed: %s', run_id)
            state.update(status='failed', reason=str(exc), error_code='MODEL_ERROR')
        except Exception:
            logger.exception('Agent run failed: %s', run_id)
            state.update(status='failed', reason='任务内部错误，请检查服务日志', error_code='RUN_ERROR')
        finally:
            await emit({"type": "run." + state['status'], "status": state['status']}, terminal=True)
            await asyncio.to_thread(save, state.copy())
            tasks.pop(run_id, None)
            runs.pop(run_id, None)
    tasks[run_id] = asyncio.create_task(work())
    def completed(task):
        # A task cancelled before its coroutine starts never enters its finally block.
        if task.cancelled() and state['status'] == 'running':
            state['status'] = 'cancelled'
            state['events'].append({"type": "run.cancelled", "status": "cancelled", "run_id": run_id,
                                    "sequence": len(state["events"]) + 1,
                                    "timestamp": datetime.now(timezone.utc).isoformat()})
            save(state)
            runs.pop(run_id, None)
        tasks.pop(run_id, None)
    tasks[run_id].add_done_callback(completed)
    return state

def cancel(run_id):
    task = tasks.get(run_id)
    if task:
        task.cancel()
        return True
    return False
