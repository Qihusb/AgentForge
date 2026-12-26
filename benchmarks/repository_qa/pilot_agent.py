"""Run a bounded real-model pilot; checkpoints are local and may contain source text."""
import argparse
import asyncio
import json
import logging
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from backend.config import get_settings
from backend.core.llm.registry import ModelRegistry
from backend.core.agent.prompts import READ_ONLY_AGENT_PROMPT
from backend.core.agent.read_tools import RetrievalPolicy, read_only_registry
from backend.core.agent.runtime import run_agent
from backend.core.rag import projects
from backend.core.rag.index import chunks_for, search


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True).stdout


def corpus(entry):
    repo = ROOT if entry['name'] == 'AgentForge' else ROOT / 'data' / 'repository-benchmark' / entry['name'].lower()
    target = ROOT / 'data' / 'repository-benchmark' / 'corpus' / entry['name'].lower()
    target.mkdir(parents=True, exist_ok=True)
    marker = target / '.corpus-commit'
    if marker.exists() and marker.read_text(encoding='utf8') != entry['commit']:
        raise RuntimeError('Existing corpus has another revision; refusing to overwrite')
    paths = git(repo, 'ls-tree', '-r', '--name-only', entry['commit'], '--', entry['source_root']).decode().splitlines()
    index = {'files': {}}
    for path in paths:
        if not path.endswith('.py'):
            continue
        try:
            data = git(repo, 'show', f"{entry['commit']}:{path}")
            content = data.decode('utf8')
        except UnicodeDecodeError:
            continue
        dest = target / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and dest.read_bytes() != data:
            raise RuntimeError(f'Existing corpus differs: {path}')
        if not dest.exists():
            dest.write_bytes(data)
        index['files'][path] = {'chunks': chunks_for(Path(path), content)}
    marker.write_text(entry['commit'], encoding='utf8')
    return target, index


class MeteredClient:
    def __init__(self, client):
        self.client = client
        self.usage = []
    async def chat_with_tools(self, *args):
        self.usage.append({})
        result = await self.client.chat_with_tools(*args)
        self.usage[-1] = result.get('usage') or {}
        return result


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--real', action='store_true')
    args = parser.parse_args()
    if not args.real:
        parser.error('--real is required: model requests may incur charges')
    logging.disable(logging.CRITICAL)
    entries = json.loads((HERE / 'repositories.json').read_text(encoding='utf8'))
    tasks = json.loads((HERE / 'pilot.json').read_text(encoding='utf8'))
    # The source and model output remain local, under an ignored directory.
    output = ROOT / 'data' / 'repository-benchmark' / 'pilot-agent-results.jsonl'
    output.parent.mkdir(parents=True, exist_ok=True)
    existing = { (r['id'], r['method']) for r in (json.loads(line) for line in output.read_text(encoding='utf8').splitlines()) } if output.exists() else set()
    registry = ModelRegistry(get_settings())
    model, client = registry.resolve(None)
    try:
        for entry in entries:
            target, index = corpus(entry)
            listed = [{'path': p, 'indexed': True} for p in index['files']]
            projects.get_project_root = lambda _, root=target: str(root)
            projects.list_project_files = lambda _, files=listed: files
            projects.get_index = lambda _, value=index: value
            selected = [t for t in tasks if t['repository'] == entry['name']][:2]
            for task in selected:
                question = f"请定位 {task['symbol']} 的定义，说明它的主要职责，并给出代码路径及行号。"
                for method in ('direct', 'traditional_bm25', 'agent_bm25'):
                    if (task['id'], method) in existing:
                        continue
                    started = time.perf_counter()
                    row = {'id': task['id'], 'repository': entry['name'], 'commit': entry['commit'], 'method': method,
                           'model': model.model, 'question': question, 'status': 'failed', 'usage': []}
                    try:
                        prompt = '根据已有证据回答，引用实际路径和行号；证据不足时请明确说明。'
                        if method == 'agent_bm25':
                            events = []
                            row['events'] = events
                            async def emit(event): events.append(event)
                            meter = MeteredClient(client)
                            row['usage'] = meter.usage
                            tools = read_only_registry('pilot', RetrievalPolicy(mode='bm25', rerank=False))
                            response = await asyncio.wait_for(run_agent(meter, model.model, question, tools,
                                max_steps=4, max_tool_calls=8, tool_timeout=30, on_event=emit,
                                system_prompt=READ_ONLY_AGENT_PROMPT, run_id='pilot-'+task['id'],
                                model_options={'temperature': 0, 'max_tokens': 1024}), timeout=120)
                            row.update(status=response['status'], answer=response.get('answer'), events=events,
                                       sources=response.get('sources', []), usage=meter.usage)
                        else:
                            context = ''
                            if method == 'traditional_bm25':
                                hits = search(index, task['query'], top_k=5, mode='bm25', rerank=False)
                                context = '\n\n'.join(f"{h['path']}:{h['start_line']}-{h['end_line']}\n{h['text']}" for h in hits)
                            messages = [{'role':'system','content':prompt}, {'role':'user','content':question+'\n\n'+context}]
                            response = await asyncio.wait_for(client.chat(messages, model.model, {'temperature':0, 'max_tokens':1024}, 'pilot-'+task['id']), timeout=120)
                            row.update(status='completed', answer=response.content, usage=[response.usage])
                    except Exception as exc:
                        row['error_type'] = type(exc).__name__
                    row['latency_ms'] = round((time.perf_counter()-started)*1000, 1)
                    with output.open('a', encoding='utf8') as f:
                        f.write(json.dumps(row, ensure_ascii=False)+'\n')
                    print(task['id'], method, row['status'], flush=True)
    finally:
        await registry.aclose()


if __name__ == '__main__':
    asyncio.run(main())
