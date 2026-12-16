"""Generate charts from completed experiment results (matplotlib required)."""
import json
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent
ORDER = ["bm25", "dense", "hybrid", "hybrid_rerank"]
runs = [json.loads((ROOT / "results" / f"{name}.json").read_text(encoding="utf-8")) for name in ORDER]
if any(r["status"] != "ok" for r in runs):
    raise SystemExit("All four completed results are required for comparison plots.")
figdir = ROOT / "figures"
figdir.mkdir(exist_ok=True)


def save(name):
    plt.tight_layout()
    for ext in ("svg", "png"):
        plt.savefig(figdir / f"{name}.{ext}", dpi=150)
        if ext == "svg":
            path = figdir / f"{name}.{ext}"
            path.write_text("\n".join(line.rstrip() for line in path.read_text(encoding="utf-8").splitlines()) + "\n", encoding="utf-8")
    plt.close()


x = np.arange(len(ORDER))
plt.figure(figsize=(8, 4))
for offset, key, label in [(-.2, "hit_at_1", "Hit@1"), (0, "hit_at_5", "Hit@5"), (.2, "mrr_at_10", "MRR@10")]:
    plt.bar(x + offset, [r["metrics"][key] for r in runs], width=.2, label=label)
plt.xticks(x, ORDER)
plt.ylim(0, 1.1)
plt.ylabel("Score (20 internal queries)")
plt.legend()
save("retrieval-quality")

plt.figure(figsize=(8, 4))
for offset, key in [(-.18, "p50_ms"), (.18, "p95_ms")]:
    plt.bar(x + offset, [r["metrics"][key] for r in runs], width=.35, label=key.upper())
plt.xticks(x, ORDER)
plt.yscale("log")
plt.ylabel("Latency (ms, log scale)")
plt.legend()
save("retrieval-latency")

types = sorted({row["type"] for row in runs[0]["rows"]})
plt.figure(figsize=(10, 4))
for offset, run, name in zip([-.3, -.1, .1, .3], runs, ORDER):
    groups = defaultdict(list)
    for row in run["rows"]:
        groups[row["type"]].append(row["rank"] is not None and row["rank"] <= 5)
    plt.bar(np.arange(len(types)) + offset, [sum(groups[t])/len(groups[t]) for t in types], width=.2, label=name)
plt.xticks(np.arange(len(types)), types, rotation=15)
plt.ylim(0, 1.1)
plt.ylabel("Hit@5")
plt.legend(ncol=4)
save("retrieval-by-type")

plt.figure(figsize=(7, 4))
for run, name in zip(runs, ORDER):
    metrics = run["metrics"]
    plt.scatter(metrics["p50_ms"], metrics["mrr_at_10"], s=65)
    plt.annotate(name, (metrics["p50_ms"], metrics["mrr_at_10"]), xytext=(5, 5), textcoords="offset points")
plt.xscale("log")
plt.xlabel("P50 latency (ms, log scale)")
plt.ylabel("MRR@10")
plt.ylim(0, 1.05)
save("quality-latency")
