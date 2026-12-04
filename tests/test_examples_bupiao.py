from __future__ import annotations

import importlib.util
from pathlib import Path


STRATEGY_PATH = Path(__file__).parents[1] / "examples" / "strategies" / "bupiao_joinquant.py"


def load_strategy():
    spec = importlib.util.spec_from_file_location("bupiao_joinquant", STRATEGY_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_wave_value_uses_highest_close_not_high_price():
    strategy = load_strategy()
    closes = [10.0, 12.0, 11.0]
    lows = [9.0, 10.0, 10.0]

    assert strategy.wave_value(closes, lows, 2, 3) == 100.0 * 2.0 / 3.0


def test_matches_bupiao_formula_keeps_condition_three_excluded():
    strategy = load_strategy()
    closes = [50.0] * 18 + [90.0, 95.0, 100.0, 90.0]
    lows = [50.0, 0.0] + [50.0] * 16 + [90.0, 95.0, 100.0, 90.0]

    assert strategy.matches_bupiao_formula(closes, lows)


def test_matches_bupiao_formula_rejects_insufficient_history():
    strategy = load_strategy()

    assert not strategy.matches_bupiao_formula([1.0] * 21, [1.0] * 21)
