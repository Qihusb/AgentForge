"""Small BM25 baseline on a fixed Git corpus; no external models."""
import ast
import json
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.core.rag.index import chunks_for, search

REVISION = "b4318575fbb19ee2afcbcff2eae6e5cb64c500e3"
HERE = Path(__file__).resolve().parent


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def main():
    # Limit the corpus to tracked backend Python files, excluding answers/docs.
    paths = git("ls-tree", "-r", "--name-only", REVISION, "backend").decode().splitlines()
    sources = {p: git("show", f"{REVISION}:{p}").decode("utf-8")
               for p in paths if p.endswith(".py")}
    index = {"files": {p: {"chunks": chunks_for(Path(p), source)}
                       for p, source in sources.items()}}
    queries = [json.loads(line) for line in (HERE / "dataset.jsonl").read_text(encoding="utf-8").splitlines()]
    rows = []
    for item in queries:
        tree = ast.parse(sources[item["file"]])
        nodes = [n for n in ast.walk(tree)
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == item["symbol"]]
        if len(nodes) != 1:
            raise ValueError(f"target is missing or ambiguous: {item['id']}")
        target = nodes[0]
        start = time.perf_counter()
        hits = search(index, item["query"], top_k=10, mode="bm25", rerank=False)
        elapsed = (time.perf_counter() - start) * 1000
        rank = next((i for i, hit in enumerate(hits, 1)
                     if hit["path"] == item["file"]
                     and hit["start_line"] <= target.end_lineno
                     and hit["end_line"] >= target.lineno), None)
        rows.append({"id": item["id"], "rank": rank, "latency_ms": elapsed,
                     "results": [{"path": h["path"], "start_line": h["start_line"],
                                  "end_line": h["end_line"], "score": h["score"]} for h in hits]})
    latency = sorted(r["latency_ms"] for r in rows)
    summary = {"hit_at_1": sum(r["rank"] == 1 for r in rows) / len(rows),
               "hit_at_5": sum(r["rank"] is not None and r["rank"] <= 5 for r in rows) / len(rows),
               "mrr_at_10": sum(1 / r["rank"] if r["rank"] else 0 for r in rows) / len(rows),
               "p50_ms": statistics.median(latency), "p95_ms": latency[18]}
    output = {"corpus_revision": REVISION, "corpus_scope": "tracked backend/*.py recursively",
              "method": "bm25", "rerank": False, "python": platform.python_version(),
              "platform": platform.system(), "processor": platform.processor(),
              "note": "single sequential pass; excludes index build; no model loaded",
              "summary": summary, "queries": rows}
    (HERE / "bm25-results.json").write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
