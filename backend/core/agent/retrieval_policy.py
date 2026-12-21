"""Deterministic retrieval selection; this does not select Agent tools."""
import re

def select_retrieval_mode(query: str, vector_ready: bool) -> tuple[str, str]:
    text = query.strip()
    has_symbol = bool(re.search(r'\b(?:[a-zA-Z]+_[A-Za-z_0-9]+|[a-z]+[A-Z][A-Za-z0-9]*|[A-Z]{2,}[0-9]*|[A-Za-z_][A-Za-z_0-9]*\.[A-Za-z_][A-Za-z_0-9]*)\b', text))
    exact = bool(re.fullmatch(r'[A-Za-z_][A-Za-z_0-9.]*|[^\s]+[/\\][^\s]+|[^\s]+\.(?:py|ts|js|vue|java|cpp|c|h)', text))
    if exact:
        return 'bm25', '精确符号或路径优先关键词检索'
    if not vector_ready:
        return 'bm25', '向量索引未就绪，自动策略使用关键词检索'
    if has_symbol:
        return 'hybrid', '查询同时包含技术符号和描述'
    return 'vector', '自然语言查询优先语义检索'
