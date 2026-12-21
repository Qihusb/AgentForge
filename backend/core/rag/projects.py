'''
RAG检索系统的项目（Projects）存储层代码，SQLite持久化，数据库文件 projects.sqlite3
'''

import asyncio
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from backend.core.rag.index import build_index, search, EXCLUDED
from backend.core.rag.security import sensitive_path

DATA = Path(__file__).resolve().parents[3] / 'data' / 'projects.sqlite3'
_schema_lock = threading.Lock()

# 拿到sqlite连接，开启行工厂；自动建表、自动补全缺失字段
def connect():
    DATA.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATA)
    db.row_factory = sqlite3.Row
    with _schema_lock:
        db.execute('CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, name TEXT, root TEXT UNIQUE, status TEXT, updated TEXT, error TEXT, index_json TEXT)')
        columns = {row[1] for row in db.execute('PRAGMA table_info(projects)')}
        for name, kind in [('processed', 'INTEGER'), ('total', 'INTEGER'), ('current_file', 'TEXT'), ('phase', 'TEXT'), ('vector_status', 'TEXT'), ('vector_error', 'TEXT'), ('indexed_paths_json', 'TEXT')]:
            if name not in columns: db.execute(f'ALTER TABLE projects ADD COLUMN {name} {kind}')
        db.commit()
    return db

# 过滤返回字段，对外暴露安全字段
def public(row):
    return {k: row[k] for k in ('id', 'name', 'root', 'status', 'updated', 'error', 'processed', 'total', 'current_file', 'phase', 'vector_status', 'vector_error')}

# 查询所有项目，按名称排序，返回经过 public() 过滤的项目列表
def list_projects():
    with connect() as db:
        return [public(r) for r in db.execute('SELECT id, name, root, status, updated, error, processed, total, current_file, phase, vector_status, vector_error FROM projects ORDER BY name')]

# 按项目id查完整一行数据库记录
def get_project(project_id):
    with connect() as db:
        row = db.execute('SELECT * FROM projects WHERE id=?', (project_id,)).fetchone()
        return dict(row) if row else None

# 只查项目对应本地根目录路径
def get_project_root(project_id):
    with connect() as db:
        row = db.execute('SELECT root FROM projects WHERE id=?', (project_id,)).fetchone()
        return row['root'] if row else None

# 输出目录下所有文件，并标记文件 indexed:true/false
def list_project_files(project_id):
    with connect() as db:
        row = db.execute('SELECT root, indexed_paths_json FROM projects WHERE id=?', (project_id,)).fetchone()
        if not row: raise KeyError(project_id)
        if row['indexed_paths_json'] is None:
            old = db.execute('SELECT index_json FROM projects WHERE id=?', (project_id,)).fetchone()['index_json']
            paths = sorted(json.loads(old).get('files', {})) if old else []
            db.execute('UPDATE projects SET indexed_paths_json=? WHERE id=? AND indexed_paths_json IS NULL', (json.dumps(paths, ensure_ascii=False), project_id))
            db.commit()
            indexed = set(paths)
        else:
            indexed = set(json.loads(row['indexed_paths_json']))
    root = Path(row['root']).resolve(strict=True)
    files = []
    for directory, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in EXCLUDED and not d.endswith('.egg-info') and not Path(directory, d).is_symlink()]
        for name in names:
            item = Path(directory, name)
            if item.is_symlink() or not item.is_file(): continue
            rel = item.relative_to(root).as_posix()
            if sensitive_path(rel): continue
            files.append({'path': rel, 'indexed': rel in indexed})
    return sorted(files, key=lambda item: item['path'].casefold())

# [安全校验]根据项目根目录+相对路径，解析出真实文件
def resolve_preview_path(root_path, relative):
    root = Path(root_path).resolve(strict=True)
    path = Path(relative)
    if not relative or sensitive_path(relative) or path.is_absolute() or path.drive or any(part in ('.', '..') for part in path.parts):
        raise ValueError('文件路径无效')
    current = root
    for part in path.parts:
        current = current / part
        if current.is_symlink(): raise ValueError('不支持预览符号链接')
    resolved = current.resolve(strict=True)
    if not resolved.is_relative_to(root) or not resolved.is_file(): raise ValueError('文件不可访问')
    return resolved

# 新增项目文件
def add_project(path):
    root = Path(path).expanduser().resolve(strict=True)
    if not root.is_dir(): raise ValueError('请选择本地项目目录')
    with connect() as db:
        existing = db.execute('SELECT * FROM projects WHERE root=?', (str(root),)).fetchone()
        if existing: return public(existing)
        project_id = uuid4().hex
        db.execute('INSERT INTO projects (id,name,root,status,updated,error,index_json) VALUES (?, ?, ?, ?, ?, ?, ?)', (project_id, root.name, str(root), 'pending', None, None, None))
        return public(db.execute('SELECT * FROM projects WHERE id=?', (project_id,)).fetchone())

# 核心索引构建逻辑，index.py中build_index增量构建，传入report回调实时回写进度
def update(project_id):
    project = get_project(project_id)
    if not project: raise KeyError(project_id)
    try:
        previous = json.loads(project['index_json']) if project['index_json'] else None
        def report(processed, total, current):
            with connect() as db:
                db.execute('UPDATE projects SET processed=?,total=?,current_file=?,phase=? WHERE id=?', (processed, total, None if current == '向量化' else current, 'embedding' if current == '向量化' else 'scanning', project_id))
        index = build_index(project['root'], previous, report)
        with connect() as db:
            db.execute('UPDATE projects SET status=?,updated=?,error=?,index_json=?,phase=?,vector_status=?,vector_error=?,indexed_paths_json=? WHERE id=?', ('ready', datetime.now(timezone.utc).isoformat(), None, json.dumps(index, ensure_ascii=False), 'complete', index['vector_status'], index['vector_error'], json.dumps(sorted(index['files']), ensure_ascii=False), project_id))
    except Exception as exc:
        with connect() as db:
            db.execute('UPDATE projects SET status=?,error=? WHERE id=?', ('failed', str(exc), project_id))

# 索引任务启动前置
def start_update(project_id):
    with connect() as db:
        result = db.execute("UPDATE projects SET status='indexing',error=NULL,phase='scanning',processed=0,total=NULL,current_file=NULL WHERE id=? AND status!='indexing'", (project_id,))
        return result.rowcount > 0

# 读取项目的索引快照
def get_index(project_id):
    project = get_project(project_id)
    if not project: raise KeyError(project_id)
    if project['status'] != 'ready' or not project['index_json']: raise ValueError('项目索引尚未就绪，请等待或更新索引')
    return json.loads(project['index_json'])

# 服务启动恢复函数
def recover_interrupted():
    with connect() as db:
        db.execute("UPDATE projects SET status='failed', error='上次索引构建中断，请重新更新索引' WHERE status='indexing'")
