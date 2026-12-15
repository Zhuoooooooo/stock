"""籌碼指標與支撐/壓力計算測試。執行：python -m pytest tests/ -q"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import chips
import strategy


def test_resistance_level():
    # 前 20 日（突破窗格）之前的高點才是壓力
    highs = [50.0] * 30 + [60.0] + [55.0] * 20
    assert strategy.resistance_level(highs, 20) == 60.0
    assert strategy.resistance_level([55.0] * 10, 20) is None
    assert strategy.resistance_level([], 20) is None


def test_chip_metrics(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rows = []
    # 2330：外資+投信連買 3 日，之前賣超
    nets = [(-1000, 0), (2000, 500), (3000, 0), (1000, 1000)]
    for i, (f, t) in enumerate(nets):
        rows.append({"date": f"2026-12-{8 + i:02d}", "code": "2330",
                     "foreign_net": f, "trust_net": t,
                     "dealer_net": 0, "total_net": f + t})
    chips.upsert(rows)
    m = chips.metrics_by_code()["2330"]
    assert m["ft_streak"] == 3
    assert m["ft_5d"] == -1000 + 2500 + 3000 + 2000
    assert m["days"] == 4
