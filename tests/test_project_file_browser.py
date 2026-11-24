import asyncio
import json
import pytest
from fastapi import HTTPException
from backend.api import main
from backend.core.rag import projects


def test_file_listing_and_preview_are_independent_of_vector_index(tmp_path, monkeypatch):
    root = tmp_path / 'project'; root.mkdir()
    (root / 'indexed.py').write_text('print(1)', encoding='utf-8')
    (root / 'notes.txt').write_text('preview', encoding='utf-8')
    monkeypatch.setattr(projects, 'DATA', tmp_path / 'projects.db')
    project = projects.add_project(str(root))
    with projects.connect() as db:
        db.execute('UPDATE projects SET index_json=? WHERE id=?', (json.dumps({'files': {'indexed.py': {'chunks': []}}}), project['id']))
    files = projects.list_project_files(project['id'])
    assert {f['path']: f['indexed'] for f in files} == {'indexed.py': True, 'notes.txt': False}
    monkeypatch.setattr(projects, 'get_project', lambda *_: (_ for _ in ()).throw(AssertionError('unexpected index load')))
    assert asyncio.run(main.project_file(project['id'], 'notes.txt'))['content'] == 'preview'
    with pytest.raises(HTTPException): asyncio.run(main.project_file(project['id'], '../projects.db'))


def test_preview_rejects_symlink(tmp_path):
    root = tmp_path / 'root'; root.mkdir()
    target = root / 'target.txt'; target.write_text('text', encoding='utf-8')
    link = root / 'link.txt'
    try: link.symlink_to(target)
    except OSError: pytest.skip('symlinks unavailable')
    with pytest.raises(ValueError): projects.resolve_preview_path(root, 'link.txt')
