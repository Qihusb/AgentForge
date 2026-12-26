"""Prepare pinned third-party repositories without modifying existing checkouts."""
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def git(*args):
    return subprocess.run(['git', *map(str, args)], check=True, capture_output=True, text=True).stdout.strip()


def main():
    entries = json.loads((HERE / 'repositories.json').read_text(encoding='utf-8'))
    root = ROOT / 'data' / 'repository-benchmark'
    root.mkdir(parents=True, exist_ok=True)
    for entry in entries:
        if entry['name'] == 'AgentForge':
            git('-C', ROOT, 'cat-file', '-e', entry['commit'] + '^{commit}')
            print(entry['name'], entry['commit'], 'available in current repository')
            continue
        target = root / entry['name'].lower()
        if not target.exists():
            git('clone', '--no-checkout', entry['url'], target)
            git('-C', target, 'checkout', '--detach', entry['commit'])
        else:
            if not (target / '.git').exists():
                raise RuntimeError(f'{target}: existing directory is not a Git checkout')
            if git('-C', target, 'status', '--porcelain'):
                raise RuntimeError(f'{target}: existing checkout has changes; refusing to modify')
            if git('-C', target, 'rev-parse', 'HEAD') != entry['commit']:
                raise RuntimeError(f'{target}: existing checkout has a different commit; refusing to modify')
        print(entry['name'], git('-C', target, 'rev-parse', 'HEAD'))


if __name__ == '__main__':
    main()
