from pathlib import Path
from backend.core.rag.index import chunks_for, deduplicate_ranked, CHUNK_CHAR_BUDGET, VERSION

def test_python_context_and_budget():
    text = 'class Box:\n    def run(self):\n' + ''.join(f'        value_{i} = {i}\n' for i in range(180))
    chunks = chunks_for(Path('a.py'), text)
    methods = [c for c in chunks if c['name'] == 'Box.run']
    assert len(methods) > 1 and all(c['context'] == 'Box.run' for c in methods)
    assert all(len(c['text']) <= CHUNK_CHAR_BUDGET for c in methods)
    assert methods[1]['start_line'] <= methods[0]['end_line']
    assert VERSION >= 2

def test_markdown_context_and_config_fallback():
    blocks = chunks_for(Path('a.md'), '# Root\nintro\n## Child\ntext\n')
    assert any(c['context'] == 'Root / Child' for c in blocks)
    blocks = chunks_for(Path('a.json'), '{"alpha": 1,\n"beta": 2}')
    assert {c['name'] for c in blocks} == {'alpha', 'beta'}
    assert chunks_for(Path('a.yaml'), 'broken: [') [0]['kind'] == 'file'

def test_dedup_same_file_not_other_file():
    docs = [{'path':'a','start_line':1,'end_line':100}, {'path':'a','start_line':5,'end_line':30}, {'path':'b','start_line':5,'end_line':30}, {'path':'a','start_line':101,'end_line':150}]
    assert [i for i,_ in deduplicate_ranked([(i,4-i) for i in range(4)],docs)] == [0,2,3]
