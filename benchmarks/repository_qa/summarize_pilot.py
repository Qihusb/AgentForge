"""Summarize local real-model traces without publishing source snippets or answers."""
import json
import statistics
import subprocess
from pathlib import Path
from citations import extract_explicit_citations, validate_citation, citation_rates

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOCAL = ROOT / 'data' / 'repository-benchmark'


def main():
    entries = {x['name']: x for x in json.loads((HERE / 'repositories.json').read_text(encoding='utf8'))}
    rows = [json.loads(line) for line in (LOCAL / 'pilot-agent-results.jsonl').read_text(encoding='utf8').splitlines()]
    summaries = []
    for row in rows:
        entry = entries[row['repository']]
        repo = ROOT if row['repository'] == 'AgentForge' else LOCAL / row['repository'].lower()
        paths = subprocess.run(['git', '-C', str(repo), 'ls-tree', '-r', '--name-only', entry['commit'], '--', entry['source_root']],
                               capture_output=True, text=True, encoding='utf8', check=True).stdout.splitlines()
        citations = extract_explicit_citations(row.get('answer') or '')
        checked = []
        for cite in citations:
            path = cite['path']
            if path not in paths:
                matches = [p for p in paths if p.endswith('/' + path)]
                if len(matches) == 1:
                    path = matches[0]
            checked.append(validate_citation(repo, entry['commit'], path, cite['start'], cite['end']))
        usage = row.get('usage') or []
        summaries.append({'id': row['id'], 'repository': row['repository'], 'method': row['method'],
                          'run_status': row['status'], 'error_type': row.get('error_type'),
                          'answer_empty': not bool((row.get('answer') or '').strip()),
                          'latency_ms': row['latency_ms'], 'model_calls': len(usage) if usage else None,
                          'total_tokens': sum(x['total_tokens'] for x in usage if 'total_tokens' in x) if usage and all('total_tokens' in x for x in usage) else None,
                          'tool_calls': sum(e.get('type') == 'tool.completed' for e in row.get('events', [])),
                          **citation_rates(checked), 'task_correctness': 'unassessed', 'citation_support': 'unassessed'})
    groups = {}
    for method in sorted({r['method'] for r in summaries}):
        group = [r for r in summaries if r['method'] == method]
        groups[method] = {'count': len(group), 'run_completed': sum(r['run_status'] == 'completed' for r in group),
                          'empty_answers': sum(r['answer_empty'] for r in group),
                          'median_latency_ms': statistics.median(r['latency_ms'] for r in group),
                          'explicit_citations': sum(r['citation_count'] for r in group),
                          'line_valid': sum(r['line_valid_count'] for r in group)}
    report = {'description': 'Six exact-symbol pilot tasks; each method run once. Correctness and citation support unassessed.',
              'model': rows[0].get('model') if rows else None, 'groups': groups, 'rows': summaries}
    (HERE / 'pilot-agent-summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    print(json.dumps(groups, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
