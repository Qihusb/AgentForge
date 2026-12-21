"""Real-model evaluation on a synthetic repository; no user's project is read."""
import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.config import get_settings
from backend.core.llm.registry import ModelRegistry
from backend.core.agent.prompts import READ_ONLY_AGENT_PROMPT
from backend.core.agent.runtime import run_agent
from backend.core.agent.read_tools import RetrievalPolicy, read_only_registry
from backend.core.rag import projects
from backend.core.rag.index import chunks_for

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / 'fixture'


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--real', action='store_true', help='Allow real model requests (may incur cost)')
    parser.add_argument('--output', required=True)
    parser.add_argument('--limit', type=int, default=10, choices=range(1, 11))
    args = parser.parse_args()
    if not args.real:
        parser.error('Use --real to authorize external model requests.')
    files = [p for p in FIXTURE.iterdir() if p.is_file() and p.suffix in ('.py', '.md')]
    index = {'files': {p.name: {'chunks': chunks_for(p, p.read_text(encoding='utf8'))} for p in files}}
    projects.get_project_root = lambda _: str(FIXTURE)
    projects.list_project_files = lambda _: [{'path': p.name, 'indexed': True} for p in files]
    projects.get_index = lambda _: index
    tasks = [json.loads(line) for line in (HERE / 'tasks.jsonl').read_text(encoding='utf8').splitlines()][:args.limit]
    registry = ModelRegistry(get_settings())
    model, client = registry.resolve(None)
    rows = []
    try:
        for task in tasks:
            events = []
            async def emit(event):
                events.append(event)
            start = time.perf_counter()
            try:
                tools = read_only_registry('fixture', RetrievalPolicy(mode='bm25', rerank=False))
                result = await asyncio.wait_for(run_agent(client, model.model, task['query'], tools,
                    max_steps=8, max_tool_calls=15, tool_timeout=30, on_event=emit,
                    system_prompt=READ_ONLY_AGENT_PROMPT, run_id='benchmark-' + task['id']), timeout=120)
                answer = result.get('answer') or ''
                sources = result.get('sources', [])
                evidence = any(s.get('path') == task['expected_path'] for s in sources) if task['expected_path'] else True
                keyword = all(word.lower() in answer.lower() for word in task['expected_terms'])
                row = {'id': task['id'], 'status': result['status'], 'answer': answer,
                       'events': events, 'sources': sources, 'evidence_check': bool(evidence and keyword),
                       'manual_review_required': True}
            except Exception as exc:
                row = {'id': task['id'], 'status': 'error', 'error_type': type(exc).__name__,
                       'events': events, 'manual_review_required': True}
            row['latency_ms'] = round((time.perf_counter() - start) * 1000, 1)
            rows.append(row)
            print(task['id'], row['status'], 'tools', len([x for x in events if x['type'] == 'tool.completed']), flush=True)
    finally:
        await registry.aclose()
    calls = [e for row in rows for e in row['events'] if e['type'] == 'tool.completed']
    summary = {'tasks': len(rows), 'completed': sum(r['status'] == 'completed' for r in rows),
               'tool_success_rate': sum(e.get('status') == 'success' for e in calls) / len(calls) if calls else None,
               'average_tool_calls': len(calls) / len(rows),
               'average_observed_steps': statistics.mean(max((e.get('step', 0) for e in r['events']), default=1) for r in rows),
               'latency_ms_mean': statistics.mean(r['latency_ms'] for r in rows),
               'timeout_rate': sum(r.get('error_type') == 'TimeoutError' for r in rows) / len(rows),
               'task_success_rate': None, 'note': 'Task success and source accuracy require manual review; token usage not aggregated.'}
    Path(args.output).write_text(json.dumps({'model': 'configured model (identifier omitted)', 'summary': summary, 'tasks': rows}, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    asyncio.run(main())
