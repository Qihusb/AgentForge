"""Exploratory offline routing on existing v1 rankings, not a production policy."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def choose(query):
    # Whole-query identifiers or paths have a strong lexical signal.
    return 'bm25' if re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*|\S+[/\\]\S+', query.strip()) else 'dense'


def main():
    queries = [json.loads(line) for line in (ROOT / 'dataset.jsonl').read_text(encoding='utf8').splitlines()]
    runs = {name: json.loads((ROOT / 'results' / f'{name}.json').read_text(encoding='utf8'))
            for name in ('bm25', 'dense')}
    if any(run['status'] != 'ok' for run in runs.values()):
        raise ValueError('Completed BM25 and Dense runs required')
    selected = []
    for query in queries:
        method = choose(query['query'])
        row = next(row for row in runs[method]['rows'] if row['id'] == query['id'] and row['repeat'] == 0)
        selected.append({'id': query['id'], 'route': method, 'rank': row['rank']})
    output = {'status': 'exploratory', 'scope': 'v1 only, not independently held out; no live routing',
              'hit_at_1': sum(x['rank'] == 1 for x in selected) / len(selected),
              'hit_at_5': sum(x['rank'] is not None and x['rank'] <= 5 for x in selected) / len(selected),
              'mrr_at_10': sum(1 / x['rank'] if x['rank'] else 0 for x in selected) / len(selected),
              'queries': selected}
    (ROOT / 'results' / 'adaptive-exploratory.json').write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print({k: v for k, v in output.items() if k != 'queries'})


if __name__ == '__main__':
    main()
