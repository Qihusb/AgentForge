'''
RAG系统的核心检索与索引构建系统
包括：
文件结构化分块Chunking
增量索引构建
BM25稀疏检索
向量检索
RRF多路融合检索
去重
Rerank重排
'''
import ast
import hashlib
import json
import math
import os
import re
from collections import Counter
from pathlib import Path
from backend.core.rag import semantic
from backend.core.rag.security import sensitive_path

VERSION = 2
CHUNK_CHAR_BUDGET = 1600
CHUNK_OVERLAP_LINES = 2
OVERLAP_THRESHOLD = 0.8
EXCLUDED = {'.git', '.venv', 'venv', '__pycache__', 'node_modules', 'dist', 'build', '.pytest_cache', '.mypy_cache', '.tox', 'logs'}
EXTENSIONS = {'.py': 'python', '.md': 'markdown', '.rst': 'documentation', '.yaml': 'api', '.yml': 'api', '.json': 'api',
              '.js': 'javascript', '.jsx': 'javascript', '.ts': 'typescript', '.tsx': 'typescript',
              '.vue': 'vue', '.java': 'java', '.c': 'c', '.h': 'c', '.cc': 'cpp', '.cpp': 'cpp', '.hpp': 'cpp'}

# 文本分词函数，提取标识符、中文字符、给BM25做词项统计
def tokens(text):
    return re.findall(r'[a-zA-Z_][a-zA-Z_0-9]*|[\u4e00-\u9fff]', text.lower())

# 在给定起止行范围内，按字符预算切分chunk
def _bounded_blocks(lines, start, end, name, kind, context):
    """Split on line boundaries; a single oversized line is kept intact for traceability."""
    cursor = start
    while cursor <= end:
        last = cursor - 1
        size = 0
        while last < end:
            line_size = len(lines[last]) + 1
            if last >= cursor and size + line_size > CHUNK_CHAR_BUDGET: break
            size += line_size
            last += 1
        yield {'start_line': cursor, 'end_line': last, 'name': name, 'kind': kind,
               'context': context, 'text': '\n'.join(lines[cursor-1:last]), 'language': ''}
        if last >= end: break
        cursor = max(cursor + 1, last - CHUNK_OVERLAP_LINES + 1)

# 根据文件后缀，用AST解析Python、标题解析Markdown/RST、yaml节点解析配置文件，做结构化分块，没有识别到结构就降级按文件整体分块
def chunks_for(path, content):
    lines = content.splitlines()
    language = EXTENSIONS[path.suffix.lower()]
    blocks = []
    if language == 'python':
        try:
            # 抽象语法树的根节点
            tree = ast.parse(content)

            # 递归遍历 Python 抽象语法树，遇到普通函数、异步函数、类节点时，拼接完整层级名称并记录起止行号存入分块列表，其他节点继续保持父级上下文向下递归
            def visit(node, parents):
                for child in ast.iter_child_nodes(node):
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        qualified = '.'.join([*parents, child.name])
                        blocks.append((child.lineno, child.end_lineno or child.lineno, qualified, type(child).__name__, qualified))
                        visit(child, [*parents, child.name])
                    else: visit(child, parents)
            visit(tree, [])
        except SyntaxError: pass
    elif language in ('markdown', 'documentation'):
        headings = []
        for i, line in enumerate(lines):
            m = re.match(r'^(#{1,6})\s+(.+?)\s*#*\s*$', line) if language == 'markdown' else None
            if m: headings.append((i+1, len(m.group(1)), m.group(2)))
            elif language == 'documentation' and i + 1 < len(lines) and line.strip() and re.fullmatch(r'([=\-~^"`:+*#])\1{2,}\s*', lines[i+1]) and len(lines[i+1].strip()) >= len(line.strip()):
                headings.append((i+1, '=~-^"`:+*#'.find(lines[i+1].strip()[0])+1, line.strip()))
        if headings:
            if headings[0][0] > 1: blocks.append((1, headings[0][0]-1, path.name, 'section', ''))
            stack = []
            for i, (start, level, title) in enumerate(headings):
                while stack and stack[-1][0] >= level: stack.pop()
                stack.append((level, title)); context = ' / '.join(x[1] for x in stack)
                blocks.append((start, headings[i+1][0]-1 if i+1 < len(headings) else len(lines), title, 'section', context))
    elif language == 'api':
        try:
            import yaml
            if path.suffix.lower() == '.json': json.loads(content)
            node = yaml.compose(content, Loader=yaml.SafeLoader)
            if isinstance(node, yaml.MappingNode):
                entries = node.value
                for i, (key, value) in enumerate(entries):
                    start = key.start_mark.line + 1
                    end = entries[i+1][0].start_mark.line if i+1 < len(entries) else len(lines)
                    label = str(key.value)
                    blocks.append((start, end, label, 'key', label))
        except Exception:
            # Invalid/unsupported files fall back to line blocks.
            blocks = []
    if not blocks and lines: blocks = [(1, len(lines), path.name, 'file', '')]
    elif language == 'python':
        covered = {line for a,b,_,_,_ in blocks for line in range(a,b+1)}
        for start in range(1, len(lines)+1, 80):
            end = min(start+79, len(lines))
            if any(i not in covered and lines[i-1].strip() for i in range(start,end+1)):
                blocks.append((start,end,path.name,'file',''))
    result = []
    for start,end,name,kind,context in blocks:
        for chunk in _bounded_blocks(lines,start,end,name,kind,context):
            chunk['language'] = language; result.append(chunk)
    return result

# 检索召回后去重，同文件内块重叠比例超过阈值0.8就判定重复，只保留一条
def deduplicate_ranked(items, docs):
    selected = []
    for idx, score in items:
        doc = docs[idx]
        duplicate = False
        for prev_idx, _ in selected:
            prev = docs[prev_idx]
            if doc['path'] != prev['path']: continue
            overlap = max(0, min(doc['end_line'], prev['end_line']) - max(doc['start_line'], prev['start_line']) + 1)
            shorter = min(doc['end_line']-doc['start_line']+1, prev['end_line']-prev['start_line']+1)
            if shorter and overlap / shorter >= OVERLAP_THRESHOLD:
                duplicate = True; break
        if not duplicate: selected.append((idx, score))
    return selected


# 遍历项目目录，过滤排除目录与后缀，增量对比文件hash，文件不变复用旧chunk；新的或者变更文件走chunks_for分块；
# 比对embedding模型指纹，只对需要更新的chunk批量向量化，向量失败时清空chunk向量，返回完整索引对象。
def build_index(root, previous=None, progress=None):
    root = Path(root).resolve(strict=True)
    if not root.is_dir(): raise ValueError('项目路径必须是目录')
    prior = previous.get('files', {}) if previous and previous.get('version') == VERSION else {}
    files = {}
    total = 0
    for directory, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in EXCLUDED and not Path(directory, d).is_symlink() and not d.endswith('.egg-info')]
        total += sum(1 for name in names if Path(name).suffix.lower() in EXTENSIONS and not Path(directory, name).is_symlink())
    processed = 0
    if progress: progress(0, total, '')
    for directory, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in EXCLUDED and not Path(directory, d).is_symlink() and not d.endswith('.egg-info')]
        for name in names:
            path = Path(directory, name)
            if path.is_symlink() or path.suffix.lower() not in EXTENSIONS: continue
            processed += 1
            if progress: progress(processed, total, path.relative_to(root).as_posix())
            if path.stat().st_size > 1_000_000: continue
            try:
                raw = path.read_bytes()
                text = raw.decode('utf-8-sig')
            except (OSError, UnicodeError): continue
            rel = path.relative_to(root).as_posix()
            if sensitive_path(rel): continue
            digest = hashlib.sha256(raw).hexdigest()
            if rel in prior and prior[rel]['hash'] == digest:
                files[rel] = prior[rel]
            else:
                files[rel] = {'hash': digest, 'chunks': chunks_for(path, text)}
    # Store lexical statistics once; filtered searches derive subset statistics.
    document_frequency = Counter()
    total_terms = 0
    document_count = 0
    for rel, info in files.items():
        for chunk in info['chunks']:
            if 'term_counts' not in chunk:
                chunk['term_counts'] = dict(Counter(tokens(rel + ' ' + chunk['name'] + ' ' + chunk.get('context', '') + ' ' + chunk['text'])))
            counts = chunk['term_counts']
            document_frequency.update(counts.keys())
            total_terms += sum(counts.values())
            document_count += 1
    index = {'version': VERSION, 'root': str(root), 'files': files, 'vector_status': 'unavailable', 'vector_error': None,
             'sparse_stats': {'df': dict(document_frequency), 'total_terms': total_terms, 'documents': document_count}}
    try:
        fingerprint = semantic.embedding_fingerprint()
        old_fingerprint = previous.get('embedding_fingerprint') if previous else None
        pending = []
        for rel, info in files.items():
            for chunk in info['chunks']:
                if fingerprint != old_fingerprint or not chunk.get('embedding'):
                    pending.append((rel, chunk))
        total_vectors = sum(len(item['chunks']) for item in files.values())
        finished = total_vectors - len(pending)
        if progress: progress(finished, total_vectors, '向量化')
        for start in range(0, len(pending), 8):
            batch = pending[start:start + 8]
            vectors = semantic.embed([rel + '\n' + chunk.get('context', '') + '\n' + chunk['text'][:4000] for rel, chunk in batch])
            if len(vectors) != len(batch): raise ValueError('向量数量不匹配')
            for (_, chunk), vector in zip(batch, vectors): chunk['embedding'] = vector
            finished += len(batch)
            if progress: progress(finished, total_vectors, '向量化')
        index['embedding_fingerprint'] = fingerprint
        index['vector_status'] = 'ready'
    except (semantic.ModelUnavailable, OSError, ValueError) as exc:
        index['vector_error'] = str(exc)
        for info in files.values():
            for chunk in info['chunks']: chunk.pop('embedding', None)
    return index

# 检索入口，支持路径过滤、语言过滤、BM25/vector/hybrid三种模式；分别计算BM25稀疏分数、向量相似度分数；
# RRF融合两路排名；重叠块去重；可选Rerank重排，最后返回top_k带分数的chunk结果
def search(index, query, top_k=5, path_filter='', language='', mode='hybrid', rerank=True, progress=None):
    if progress: progress('preparing', 0, 0, None)
    docs = []
    for path, info in index['files'].items():
        if sensitive_path(path): continue
        if path_filter and not (path == path_filter or path.startswith(path_filter.rstrip('/') + '/')): continue
        for chunk in info['chunks']:
            if language and chunk['language'] != language: continue
            docs.append({'path': path, **chunk})
    terms = tokens(query)
    if not terms or not docs: return []
    bm, vec = [], []
    if mode in ('bm25', 'hybrid'):
        counts = [Counter(d['term_counts']) if 'term_counts' in d else Counter(tokens(d['path'] + ' ' + d['name'] + ' ' + d.get('context', '') + ' ' + d['text'])) for d in docs]
        stats = index.get('sparse_stats') if not path_filter and not language else None
        if stats and stats['documents'] == len(docs):
            df = Counter(stats['df'])
            avg = stats['total_terms'] / len(docs) or 1
        else:
            df = Counter(t for term in set(terms) for t in [term] for c in counts if c[t])
            avg = sum(sum(c.values()) for c in counts) / len(counts) or 1
        if progress: progress('sparse', 0, 0, None)
        for i, c in enumerate(counts):
            length = sum(c.values())
            score = sum(math.log(1 + (len(docs)-df[t]+.5)/(df[t]+.5)) * c[t]*2.2/(c[t]+1.2*(.25+.75*length/avg)) for t in terms if c[t])
            if score > 0: bm.append((i, score))
        bm.sort(key=lambda x: x[1], reverse=True)
    if mode in ('vector', 'hybrid'):
        if index.get('vector_status') != 'ready' or index.get('embedding_fingerprint') != semantic.embedding_fingerprint():
            raise semantic.ModelUnavailable('向量索引不可用或模型已变化，请配置模型并更新项目索引')
        if progress:
            progress('loading_embedding', 0, 0, None)
            embedding = semantic.embedding_model(semantic.model_path('RAG_EMBEDDING_MODEL'), progress)
            progress('embedding_' + embedding.device.type, 0, 1, None)
        query_vector = semantic.embed([query])[0]
        if progress: progress('embedding_' + embedding.device.type, 1, 1, 0)
        if progress: progress('matching', 0, len(docs), None)
        try:
            import numpy as np
            matrix = np.asarray([d['embedding'] for d in docs], dtype=np.float64)
            values = matrix @ np.asarray(query_vector, dtype=np.float64)
            vec = sorted(enumerate(values.tolist()), key=lambda x: x[1], reverse=True)
        except ImportError:
            vec = sorted(((i, sum(a*b for a,b in zip(query_vector, d['embedding']))) for i, d in enumerate(docs)), key=lambda x: x[1], reverse=True)
        if progress: progress('matching', len(docs), len(docs), 0)
    if progress: progress('ranking', 0, 0, None)
    fused = Counter()
    for ranking in ([bm] if mode == 'bm25' else [vec] if mode == 'vector' else [bm, vec]):
        for rank, (i, _) in enumerate(ranking[:max(top_k * 5, 20)], 1): fused[i] += 1/(60+rank)
    candidates = deduplicate_ranked(fused.most_common(), docs)[:max(top_k * 5, 20)]
    if rerank and candidates:
        texts = [docs[i].get('context', '') + '\n' + docs[i]['text'][:4000] for i, _ in candidates]
        scores = semantic.rerank_progress(query, texts, progress) if progress else semantic.rerank(query, texts)
        candidates = sorted(((item[0], float(score)) for item, score in zip(candidates, scores)), key=lambda x: x[1], reverse=True)
    return [{**{k: v for k, v in docs[i].items() if k != 'term_counts'}, 'score': score} for i, score in candidates[:top_k]]
