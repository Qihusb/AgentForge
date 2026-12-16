"""Compare retrieval strategies on the frozen corpus; strict, no fallback."""
import ast
import hashlib
import json
import math
import os
import platform
import statistics
import subprocess
import time
from pathlib import Path

import evaluate as baseline
from backend.core.rag import index, semantic

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
REPEATS = 2
TOP_K = 10


def main():
    RESULTS.mkdir(exist_ok=True)
    revision = baseline.REVISION
    paths = baseline.git("ls-tree", "-r", "--name-only", revision, "backend").decode().splitlines()
    sources = {p: baseline.git("show", f"{revision}:{p}").decode("utf-8") for p in paths if p.endswith(".py")}
    dataset_bytes = (HERE / "dataset.jsonl").read_bytes()
    queries = [json.loads(line) for line in dataset_bytes.decode("utf-8").splitlines()]
    targets = {}
    for q in queries:
        nodes = [n for n in ast.walk(ast.parse(sources[q["file"]])) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == q["symbol"]]
        if len(nodes) != 1:
            raise ValueError("ambiguous target: " + q["id"])
        targets[q["id"]] = nodes[0]
    t = time.perf_counter()
    idx = {"files": {p: {"chunks": index.chunks_for(Path(p), source)} for p, source in sources.items()}}
    chunks = [(p, c) for p, f in idx["files"].items() for c in f["chunks"]]
    chunk_seconds = time.perf_counter() - t
    index_ok = True
    try:
        t = time.perf_counter()
        fingerprint = semantic.embedding_fingerprint()
        for start in range(0, len(chunks), 8):
            batch = chunks[start:start + 8]
            vectors = semantic.embed([p + "\n" + c.get("context", "") + "\n" + c["text"][:4000] for p, c in batch])
            for (_, c), vector in zip(batch, vectors):
                c["embedding"] = vector
        idx.update(vector_status="ready", embedding_fingerprint=fingerprint)
        embedding_seconds = time.perf_counter() - t
    except Exception as exc:
        print("embedding index unavailable:", type(exc).__name__, flush=True)
        index_ok = False
        embedding_seconds = None
    meta = {"corpus_revision": revision, "code_revision": baseline.git("rev-parse", "HEAD").decode().strip(),
            "dataset_sha256": hashlib.sha256(dataset_bytes).hexdigest(), "python": platform.python_version(),
            "platform": platform.platform(), "processor": platform.processor(), "chunk_budget": index.CHUNK_CHAR_BUDGET,
            "top_k": TOP_K, "rrf_k": 60, "candidate_limit": max(TOP_K * 5, 20),
            "repeats": REPEATS, "chunks": len(chunks), "chunk_build_seconds": chunk_seconds,
            "vector_build_seconds_including_cold_load": embedding_seconds,
            "index_json_bytes": len(json.dumps(idx, ensure_ascii=False).encode("utf-8")),
            "index_source_sha256": hashlib.sha256(Path(index.__file__).read_bytes()).hexdigest(),
            "embedding_model": Path(semantic.model_path("RAG_EMBEDDING_MODEL")).name if index_ok else None,
            "embedding_device": semantic.embedding_device() if index_ok else None}
    try:
        meta["reranker_model"] = Path(semantic.model_path("RAG_RERANKER_MODEL")).name
        meta["reranker_device"] = semantic.reranker_device()
        for key in ("RAG_EMBEDDING_MODEL", "RAG_RERANKER_MODEL"):
            config = Path(semantic.model_path(key)) / "config.json"
            meta[key.lower() + "_config_sha256"] = hashlib.sha256(config.read_bytes()).hexdigest()
    except (semantic.ModelUnavailable, OSError):
        pass
    try:
        from importlib.metadata import version
        meta["sentence_transformers"] = version("sentence-transformers")
    except Exception:
        pass
    try:
        import torch
        meta["torch"] = torch.__version__
        meta["gpu"] = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
    except ImportError:
        meta["gpu"] = None
    for label, mode, rerank in [("bm25", "bm25", False), ("dense", "vector", False),
                                 ("hybrid", "hybrid", False), ("hybrid_rerank", "hybrid", True)]:
        print("running", label, flush=True)
        output = {"metadata": meta, "method": label, "status": "failed", "rows": []}
        try:
            if mode != "bm25" and not index_ok:
                raise semantic.ModelUnavailable("vector index unavailable")
            t = time.perf_counter()
            index.search(idx, queries[0]["query"], top_k=TOP_K, mode=mode, rerank=rerank)
            output["warmup_seconds_including_model_load"] = time.perf_counter() - t
            rows = []
            for rep in range(REPEATS):
                for q in queries:
                    t = time.perf_counter()
                    hits = index.search(idx, q["query"], top_k=TOP_K, mode=mode, rerank=rerank)
                    elapsed = (time.perf_counter() - t) * 1000
                    target = targets[q["id"]]
                    rank = next((i for i, h in enumerate(hits, 1) if h["path"] == q["file"] and h["start_line"] <= target.end_lineno and h["end_line"] >= target.lineno), None)
                    rows.append({"id": q["id"], "type": q["type"], "repeat": rep, "rank": rank, "latency_ms": elapsed,
                                 "results": [{"path": h["path"], "start_line": h["start_line"], "end_line": h["end_line"], "score": h["score"]} for h in hits]})
                print(label, "repeat", rep + 1, "complete", flush=True)
            latency = sorted(r["latency_ms"] for r in rows)
            output.update(status="ok", rows=rows, metrics={
                **{f"hit_at_{k}": sum(r["rank"] is not None and r["rank"] <= k for r in rows)/len(rows) for k in [1, 3, 5, 10]},
                "mrr_at_10": sum(1/r["rank"] if r["rank"] else 0 for r in rows)/len(rows),
                "p50_ms": statistics.median(latency), "p95_ms": latency[math.ceil(.95*len(latency))-1]})
        except Exception as exc:
            output["error"] = type(exc).__name__
            print(label, "failed:", type(exc).__name__, flush=True)
        (RESULTS / (label + ".json")).write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(label, output.get("metrics", output["status"]), flush=True)


if __name__ == "__main__":
    main()
