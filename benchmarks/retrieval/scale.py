"""Synthetic cached-BM25 comparison against the pre-optimization implementation."""
import copy
import hashlib
import json
import platform
import statistics
import subprocess
import sys
import time
import types
from collections import Counter
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.core.rag import index

BASE = '517a9a4'


def measure(fn, repeat=7):
    fn()
    elapsed = []
    for _ in range(repeat):
        start = time.perf_counter()
        fn()
        elapsed.append((time.perf_counter() - start) * 1000)
    return statistics.median(elapsed)


def main():
    source = subprocess.check_output(['git', 'show', f'{BASE}:backend/core/rag/index.py'], cwd=ROOT).decode('utf8')
    previous = types.ModuleType('baseline_index')
    exec(compile(source, '<historical-index>', 'exec'), previous.__dict__)
    results = []
    for count in (100, 1000, 5000):
        old = {'files': {}}
        stats = Counter()
        total = 0
        for i in range(count):
            path = f'src/module_{i}.py'
            chunk = {'name': f'function_{i}', 'text': f'def function_{i}(): return repository analysis token_{i % 31}',
                     'context': '', 'start_line': 1, 'end_line': 1, 'language': 'python'}
            old['files'][path] = {'chunks': [chunk]}
        optimized = copy.deepcopy(old)
        for path, info in optimized['files'].items():
            chunk = info['chunks'][0]
            counter = Counter(index.tokens(path + ' ' + chunk['name'] + ' ' + chunk['context'] + ' ' + chunk['text']))
            chunk['term_counts'] = dict(counter)
            stats.update(counter.keys())
            total += sum(counter.values())
        optimized['sparse_stats'] = {'df': dict(stats), 'total_terms': total, 'documents': count}
        query = 'repository token_5'
        old_run = lambda: previous.search(old, query, mode='bm25', rerank=False)
        new_run = lambda: index.search(optimized, query, mode='bm25', rerank=False)
        assert old_run() == new_run(), 'ranking or score changed'
        row = {'chunks': count, 'prior_p50_ms': measure(old_run), 'optimized_p50_ms': measure(new_run), 'ranking_and_score_equal': True}
        # Deterministic in-memory vectors isolate retrieval arithmetic from model inference.
        query_vector = [1.0 / (j + 1) for j in range(64)]
        for n, path in enumerate(old['files']):
            vector = [float((n * 17 + j * 13) % 97) / 97 for j in range(64)]
            old['files'][path]['chunks'][0]['embedding'] = vector
            optimized['files'][path]['chunks'][0]['embedding'] = vector
        old.update(vector_status='ready', embedding_fingerprint='mock')
        optimized.update(vector_status='ready', embedding_fingerprint='mock')
        with patch.object(index.semantic, 'embedding_fingerprint', return_value='mock'), patch.object(index.semantic, 'embed', return_value=[query_vector]):
            old_dense = lambda: previous.search(old, query, mode='vector', rerank=False)
            new_dense = lambda: index.search(optimized, query, mode='vector', rerank=False)
            assert [item['path'] for item in old_dense()] == [item['path'] for item in new_dense()], 'vector ranking changed'
            row.update(dense_prior_p50_ms=measure(old_dense), dense_optimized_p50_ms=measure(new_dense), dense_ranking_equal=True)
        results.append(row)
    output = {'baseline_revision': BASE, 'index_source_sha256': hashlib.sha256(Path(index.__file__).read_bytes()).hexdigest(),
              'python': platform.python_version(), 'platform': platform.system(), 'processor': platform.processor(),
              'notes': 'Synthetic data, one warmup and seven repeats; dense uses mocked 64-dimensional embeddings. Excludes index build and model inference. Not a production benchmark.',
              'results': results}
    target = ROOT / 'benchmarks/retrieval/scale-results.json'
    target.write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps(results, ensure_ascii=False))


if __name__ == '__main__':
    main()
