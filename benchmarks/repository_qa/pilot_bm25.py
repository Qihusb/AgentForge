"""Run a small symbol-location pilot against pinned Git blobs; not a held-out benchmark."""
import ast
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from backend.core.rag.index import chunks_for, search


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True).stdout


def main():
    entries = json.loads((HERE / 'repositories.json').read_text(encoding='utf-8'))
    tasks = json.loads((HERE / 'pilot.json').read_text(encoding='utf-8'))
    output = []
    for entry in entries:
        repo = ROOT if entry['name'] == 'AgentForge' else ROOT / 'data' / 'repository-benchmark' / entry['name'].lower()
        rev = entry['commit']
        paths = git(repo, 'ls-tree', '-r', '--name-only', rev, '--', entry['source_root']).decode('utf-8').splitlines()
        index = {'files': {}}
        for path in paths:
            if not path.endswith('.py'):
                continue
            try:
                content = git(repo, 'show', f'{rev}:{path}').decode('utf-8')
            except UnicodeDecodeError:
                continue
            index['files'][path] = {'chunks': chunks_for(Path(path), content)}
        for task in (t for t in tasks if t['repository'] == entry['name']):
            content = git(repo, 'show', f"{rev}:{task['path']}").decode('utf-8')
            matches = [n for n in ast.walk(ast.parse(content)) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == task['symbol']]
            if len(matches) != 1:
                raise ValueError(f"Ambiguous or missing symbol: {task['id']}")
            target = matches[0]
            start = time.perf_counter()
            hits = search(index, task['query'], top_k=10, mode='bm25', rerank=False)
            latency = (time.perf_counter() - start) * 1000
            rank = next((i for i, h in enumerate(hits, 1) if h['path'] == task['path'] and h['start_line'] <= target.end_lineno and h['end_line'] >= target.lineno), None)
            output.append({**task, 'commit': rev, 'target_start': target.lineno, 'target_end': target.end_lineno,
                           'rank': rank, 'latency_ms': round(latency, 3), 'chunks': sum(len(x['chunks']) for x in index['files'].values())})
            print(task['id'], rank, flush=True)
    result = {'note': 'Diagnostic exact-symbol pilot; one un-warmed measurement per query; no general performance or accuracy claim.',
              'count': len(output), 'hit_at_1': sum(r['rank'] == 1 for r in output) / len(output),
              'hit_at_10': sum(r['rank'] is not None for r in output) / len(output),
              'median_latency_ms': statistics.median(r['latency_ms'] for r in output), 'tasks': output}
    (HERE / 'pilot-bm25-results.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
