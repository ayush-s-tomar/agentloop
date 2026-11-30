"""Render a compare results file as markdown.

    python evals/report.py compare_final.json
"""
import json
import statistics
import sys
from pathlib import Path

DIMS = ("relevance", "completeness", "support")


def total(scores):
    return sum(scores[d] for d in DIMS)


def _ms(values):
    return "%.1f +/- %.1f" % (statistics.mean(values), statistics.pstdev(values) if len(values) > 1 else 0.0)


def render(data):
    runs = data.get("runs", [])
    ok = [r for r in runs if r.get("agent_scores") and r.get("base_scores")]
    meta = data.get("meta", {})
    out = ["Judged runs: %d of %d (%d excluded as invalid or unjudged)." % (len(ok), len(runs), len(runs) - len(ok))]
    if meta:
        out.append("Settings: %s." % ", ".join("%s=%s" % (k, v) for k, v in meta.items()))
    if not ok:
        return "\n".join(out)
    by = {}
    for r in ok:
        by.setdefault(r["topic"], []).append(r)
    out += ["", "| Topic | Runs | AgentLoop total (of 15) | Baseline total (of 15) |", "|---|---|---|---|"]
    for topic, rs in by.items():
        out.append("| %s | %d | %s | %s |" % (
            topic, len(rs), _ms([total(r["agent_scores"]) for r in rs]), _ms([total(r["base_scores"]) for r in rs])))
    a = [total(r["agent_scores"]) for r in ok]
    b = [total(r["base_scores"]) for r in ok]
    wins = sum(1 for x, y in zip(a, b) if x > y)
    ties = sum(1 for x, y in zip(a, b) if x == y)
    sup_a = statistics.mean(r["agent_scores"]["support"] for r in ok)
    sup_b = statistics.mean(r["base_scores"]["support"] for r in ok)
    out += ["", "Overall total: AgentLoop %s vs baseline %s." % (_ms(a), _ms(b)),
            "Support dimension: AgentLoop %.2f vs baseline %.2f." % (sup_a, sup_b),
            "Per run: AgentLoop wins %d, ties %d, baseline wins %d." % (wins, ties, len(ok) - wins - ties)]
    return "\n".join(out)


if __name__ == "__main__":
    path = Path(__file__).resolve().parent / Path(sys.argv[1]).name
    print(render(json.loads(path.read_text(encoding="utf-8"))))