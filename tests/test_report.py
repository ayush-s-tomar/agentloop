import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "evals"))

import report  # noqa: E402


def row(topic, a, b):
    mk = lambda n: {"relevance": n, "completeness": n, "support": n}  # noqa: E731
    return {"topic": topic, "agent_scores": mk(a), "base_scores": mk(b)}


def test_render_groups_topics_and_counts_outcomes():
    data = {"meta": {"mode": "deep"}, "runs": [row("A", 5, 3), row("A", 4, 4), row("B", 2, 4), {"topic": "B", "error": "x"}]}
    text = report.render(data)
    assert "Judged runs: 3 of 4" in text
    assert "| A | 2 |" in text and "| B | 1 |" in text
    assert "wins 1, ties 1, baseline wins 1" in text and "mode=deep" in text


def test_render_with_no_valid_runs():
    assert "Judged runs: 0 of 1" in report.render({"runs": [{"error": "x"}]})


def test_compare_supports_out_and_metadata():
    src = (pathlib.Path(__file__).resolve().parent.parent / "evals" / "compare.py").read_text(encoding="utf-8")
    assert '"--out"' in src and '"meta": meta' in src