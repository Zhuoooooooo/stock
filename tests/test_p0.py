"""P0 資料正確性修復的回歸測試。執行：python -m pytest tests/ -q"""

import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import config
import fetch
import prices


def test_is_common_stock_excludes_etf_and_tdr():
    assert config.is_common_stock("2330")
    assert config.is_common_stock("1101")
    assert not config.is_common_stock("0050")   # ETF，舊版 \d{4} 會誤入
    assert not config.is_common_stock("0056")
    assert not config.is_common_stock("00878")
    assert not config.is_common_stock("9103")   # TDR
    assert not config.is_common_stock("2881F")  # 特別股
    assert not config.is_common_stock("00631L")


def _rows(market, iso_date, n):
    return [{"date": iso_date, "code": f"{1000 + i}", "name": "x",
             "market": market, "open": 10, "high": 10, "low": 10,
             "close": 10, "volume": 1000, "amount": 10000}
            for i in range(n)]


def test_validate_rejects_thin_or_mixed_dates():
    with pytest.raises(RuntimeError):
        fetch._validate(_rows("TWSE", "2026-12-11", 10), "TWSE", 1000)
    mixed = _rows("TWSE", "2026-12-11", 1000) + _rows("TWSE", "2026-12-10", 1)
    with pytest.raises(RuntimeError):
        fetch._validate(mixed, "TWSE", 1000)


def test_fetch_all_date_mismatch_writes_nothing(monkeypatch):
    monkeypatch.setattr(fetch, "fetch_twse",
                        lambda: _rows("TWSE", "2026-12-11", 1100))
    monkeypatch.setattr(fetch, "fetch_tpex",
                        lambda: _rows("TPEx", "2026-12-10", 800))
    written = []
    monkeypatch.setattr(prices, "upsert", lambda rows: written.append(rows))
    monkeypatch.setattr(fetch.db, "init_db", lambda: None)
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)  # 跳過同步重試等待
    monkeypatch.setattr(fetch, "fetch_twse_date", lambda d: [])  # 指定日期 API 也未齊
    monkeypatch.setattr(fetch, "fetch_tpex_date", lambda d: [])
    with pytest.raises(RuntimeError):
        fetch.fetch_all()
    assert written == []


def test_adjustment_scales_only_pre_ex_dates(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    df = pd.DataFrame({
        "date": ["2026-06-01", "2026-06-02", "2026-06-03"],
        "code": ["2330"] * 3,
        "open": [100.0, 90.0, 92.0], "high": [101.0, 91.0, 93.0],
        "low": [99.0, 89.0, 91.0], "close": [100.0, 90.0, 92.0],
        "volume": [1000] * 3,
    })
    # 6/02 除息，參考價 90 / 前收 100 = 0.9
    prices.upsert_adj_factors([{"date": "2026-06-02", "code": "2330",
                                "factor": 0.9}])
    out = prices._apply_adjustment(df.copy())
    assert out.loc[0, "close"] == pytest.approx(90.0)   # 除息前還原
    assert out.loc[1, "close"] == pytest.approx(90.0)   # 除息當日不動
    assert out.loc[2, "close"] == pytest.approx(92.0)
    assert out.loc[0, "raw_close"] == 100.0             # 實際價保留


def test_gap_fill_skips_holiday_and_partial(monkeypatch):
    monkeypatch.setattr(prices, "existing_dates",
                        lambda s, e: {"2026-12-11"})
    # 12/10 兩市場皆空 = 假日；其餘平日單一市場有資料 = 不寫入
    monkeypatch.setattr(fetch, "fetch_twse_date",
                        lambda iso: [] if iso == "2026-12-10"
                        else _rows("TWSE", iso, 1100))
    monkeypatch.setattr(fetch, "fetch_tpex_date", lambda iso: [])
    written = []
    monkeypatch.setattr(prices, "upsert", lambda rows: written.append(rows) or len(rows))
    assert fetch._fill_gaps("2026-12-11") == 0
    assert written == []
