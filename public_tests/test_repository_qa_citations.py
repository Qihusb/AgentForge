import subprocess

from benchmarks.repository_qa.citations import citation_rates, validate_citation


def test_citations_validate_against_commit(tmp_path):
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    subprocess.run(['git', '-C', str(tmp_path), 'config', 'user.email', 'test@example.invalid'], check=True)
    subprocess.run(['git', '-C', str(tmp_path), 'config', 'user.name', 'Test'], check=True)
    (tmp_path / 'example.py').write_text('def example():\n    return 1\n', encoding='utf8')
    subprocess.run(['git', '-C', str(tmp_path), 'add', 'example.py'], check=True)
    subprocess.run(['git', '-C', str(tmp_path), 'commit', '-qm', 'fixture'], check=True)
    assert validate_citation(tmp_path, 'HEAD', 'example.py', 1, 2, 'example')['symbol_valid']
    assert not validate_citation(tmp_path, 'HEAD', 'example.py', 3, 4)['line_valid']
    assert not validate_citation(tmp_path, 'HEAD', '../example.py', 1, 1)['file_valid']
    assert not validate_citation(tmp_path, 'HEAD', 'missing.py', 1, 1)['file_valid']
    assert not validate_citation(tmp_path, 'HEAD', 'example.py', 1, 1, 'missing')['symbol_valid']


def test_empty_citations_have_no_accuracy():
    assert citation_rates([])['file_validity_rate'] is None
    assert citation_rates([{'file_valid': True, 'line_valid': False}])['line_validity_rate'] == 0
