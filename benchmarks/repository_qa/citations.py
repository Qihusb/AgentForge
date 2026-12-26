"""Validate explicit citations against a fixed Git commit, without checking out files."""
import ast
import subprocess
from pathlib import Path, PurePosixPath


def validate_citation(repo: Path, commit: str, path: str, start: int, end: int, symbol: str | None = None) -> dict:
    """Check file, line range and optional Python symbol; semantic support is unknown."""
    parts = PurePosixPath(path)
    result = {"file_valid": False, "line_valid": False, "symbol_valid": None, "support": "unknown"}
    if not path or parts.is_absolute() or ".." in parts.parts or "\\" in path:
        return result
    proc = subprocess.run(["git", "-C", str(repo), "show", f"{commit}:{path}"], capture_output=True)
    if proc.returncode:
        return result
    try:
        text = proc.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return result
    result["file_valid"] = True
    lines = text.splitlines()
    result["line_valid"] = type(start) is int and type(end) is int and 1 <= start <= end <= len(lines)
    if symbol:
        result["symbol_valid"] = False
        if result["line_valid"] and path.endswith(".py"):
            try:
                nodes = ast.walk(ast.parse(text))
                result["symbol_valid"] = any(
                    isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                    and node.name == symbol and start <= node.end_lineno and end >= node.lineno
                    for node in nodes
                )
            except SyntaxError:
                pass
    return result


def citation_rates(results: list[dict]) -> dict:
    """Report explicit denominators; absence of citations has undefined accuracy."""
    total = len(results)
    files = sum(bool(r.get("file_valid")) for r in results)
    valid_lines = sum(bool(r.get("line_valid")) for r in results)
    return {"citation_count": total, "file_valid_count": files, "line_valid_count": valid_lines,
            "file_validity_rate": files / total if total else None,
            "line_validity_rate": valid_lines / total if total else None}
