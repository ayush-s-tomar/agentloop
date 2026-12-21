import pytest

from tracer.trace import estimate_cost


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("openai/gpt-oss-20b", 0.53),
        ("openai/gpt-oss-120b", 1.04),
    ],
)
def test_gpt_oss_cost_rates(model, expected):
    assert estimate_cost(model, 1_000_000, 1_000_000) == pytest.approx(expected)
