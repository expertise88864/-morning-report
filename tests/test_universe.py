"""fetch_tw_top100_universe 測試：正常解析排名 / OpenAPI 失敗時 fallback。"""
import pytest

import morning_report as mr


class _FakeResp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


class _FakeCsvResp:
    def __init__(self, text):
        self.content = text.encode("utf-8")

    def raise_for_status(self):
        pass


_BASICS = [
    # 產業別為 TWSE 2 碼代碼(真實 OpenAPI 格式)→ 應映射成名稱
    {"公司代號": "2330", "公司簡稱": "台積電", "產業別": "24",
     "已發行普通股數或TDR原發行股數": "25930380458"},
    {"公司代號": "2317", "公司簡稱": "鴻海", "產業別": "31",
     "已發行普通股數或TDR原發行股數": "13868736199"},
    {"公司代號": "1234", "公司簡稱": "小型股", "產業別": "02",
     "已發行普通股數或TDR原發行股數": "100000000"},
    {"公司代號": "00878", "公司簡稱": "某 ETF", "產業別": "",
     "已發行普通股數或TDR原發行股數": "5000000000"},  # 5 位數代號，應被過濾
]
_PRICES = [
    {"Code": "2330", "ClosingPrice": "1,085.00"},
    {"Code": "2317", "ClosingPrice": "235.00"},
    {"Code": "1234", "ClosingPrice": "50.00"},
    {"Code": "00878", "ClosingPrice": "22.00"},
]


def test_universe_parses_and_ranks_by_market_cap(monkeypatch):
    def fake_get(url, **kwargs):
        if "t187ap03_L" in url:
            return _FakeResp(_BASICS)
        if "STOCK_DAY_ALL" in url:
            return _FakeResp(_PRICES)
        raise AssertionError(f"未預期的 URL: {url}")

    monkeypatch.setattr(mr.requests, "get", fake_get)
    uni = mr.fetch_tw_top100_universe(top_n=2)

    assert list(uni.keys()) == ["2330", "2317"]      # 依市值由大到小
    assert "00878" not in uni                         # 非 4 位數代號被過濾
    assert "1234" not in uni                          # top_n=2 截斷
    assert uni["2330"]["market_cap"] > uni["2317"]["market_cap"]
    assert uni["2330"]["name"] == "台積電"
    assert uni["2330"]["industry"] == "半導體業"      # 代碼 24 → 名稱
    assert uni["2317"]["industry"] == "其他電子業"     # 代碼 31 → 名稱


def test_industry_name_maps_code_and_passes_through():
    assert mr._industry_name("24") == "半導體業"
    assert mr._industry_name("15") == "航運業"
    assert mr._industry_name("17") == "金融保險業"
    assert mr._industry_name("半導體業") == "半導體業"   # 已是名稱 → 原樣
    assert mr._industry_name("99") == "99"             # 未知代碼 → 原樣(安全)
    assert mr._industry_name("") == ""
    assert mr._industry_name(None) == ""


def test_universe_fallback_when_openapi_fails(monkeypatch):
    def boom(url, **kwargs):
        raise mr.requests.exceptions.ConnectionError("network down")

    monkeypatch.setattr(mr.requests, "get", boom)
    uni = mr.fetch_tw_top100_universe(top_n=100)

    # fallback 應回硬編 0050 清單，且每筆標記 fallback=True
    assert set(uni.keys()) == set(mr.TW0050_CONSTITUENTS.keys())
    assert all(v.get("fallback") for v in uni.values())


_REVENUE = [
    {"公司代號": "2330", "資料年月": "11504",
     "營業收入-當月營收": "300,000,000",
     "營業收入-上月比較增減(%)": "5.2",
     "營業收入-去年同月增減(%)": "38.6",
     "累計營業收入-前期比較增減(%)": "41.0"},
    {"公司代號": "2317", "資料年月": "11504",
     "營業收入-當月營收": "550,000,000",
     "營業收入-上月比較增減(%)": "-2.1",
     "營業收入-去年同月增減(%)": "12.4",
     "累計營業收入-前期比較增減(%)": "10.0"},
    {"公司代號": "00878", "資料年月": "11504",   # 5 位代號應被略過
     "營業收入-當月營收": "0",
     "營業收入-上月比較增減(%)": "0",
     "營業收入-去年同月增減(%)": "0",
     "累計營業收入-前期比較增減(%)": "0"},
]


def test_monthly_revenue_parses(monkeypatch):
    monkeypatch.setattr(mr.requests, "get",
                        lambda url, **kw: _FakeResp(_REVENUE))
    rev = mr.fetch_tw_monthly_revenue()
    assert "00878" not in rev
    assert rev["2330"]["yoy_pct"] == 38.6
    assert rev["2330"]["mom_pct"] == 5.2
    assert rev["2330"]["rev"] == 300_000_000
    assert rev["2317"]["yoy_pct"] == 12.4


def test_monthly_revenue_fallback_on_failure(monkeypatch):
    def boom(url, **kw):
        raise mr.requests.exceptions.ConnectionError("down")
    monkeypatch.setattr(mr.requests, "get", boom)
    assert mr.fetch_tw_monthly_revenue() == {}


_TDCC_CSV = (
    "資料日期,證券代號,持股分級,人數,股數,占集保庫存數比例%\n"
    "20260509,2330,1,10000,5000000,2.00\n"          # 散戶分級，應排除
    "20260509,2330,12,500,400000000,1.93\n"
    "20260509,2330,13,300,300000000,1.50\n"
    "20260509,2330,14,200,250000000,2.10\n"
    "20260509,2330,15,150,9000000000,68.50\n"
    "20260509,2330,17,11150,9955000000,100.00\n"    # 合計，應排除
    "20260509,2317,15,5000,4000000000,40.00\n"
)


def test_tdcc_major_holders_parses(monkeypatch):
    monkeypatch.setattr(mr.requests, "get", lambda url, **kw: _FakeCsvResp(_TDCC_CSV))
    out = mr.fetch_tdcc_major_holders({"2330", "2317"})
    # 2330：分級 12-15 加總 = 1.93+1.50+2.10+68.50
    assert round(out["2330"]["major_holder_pct"], 2) == 74.03
    assert out["2317"]["major_holder_pct"] == 40.0
    assert out["2330"]["date"] == "20260509"


def test_tdcc_respects_target_codes(monkeypatch):
    monkeypatch.setattr(mr.requests, "get", lambda url, **kw: _FakeCsvResp(_TDCC_CSV))
    out = mr.fetch_tdcc_major_holders({"2330"})
    assert "2317" not in out


def test_tdcc_fallback_on_failure(monkeypatch):
    def boom(url, **kw):
        raise mr.requests.exceptions.ConnectionError("down")
    monkeypatch.setattr(mr.requests, "get", boom)
    assert mr.fetch_tdcc_major_holders() == {}


def test_margin_per_stock_parses_grouped_current_payload(monkeypatch):
    """MI_MARGN 現行格式將「融資」放在 groups，欄位本身只有前日/今日餘額。"""
    payload = {
        "stat": "OK",
        "tables": [{
            "title": "信用交易統計",
            "fields": ["項目", "前日餘額", "今日餘額"],
            "data": [["融資(交易單位)", "100", "120"]],
        }, {
            "title": "融資融券彙總 (全部)",
            "fields": ["代號", "名稱", "買進", "賣出", "現金償還", "前日餘額", "今日餘額",
                       "次一營業日限額", "買進", "賣出", "現券償還", "前日餘額", "今日餘額",
                       "次一營業日限額", "資券互抵", "註記"],
            "groups": [{"title": "股票", "span": 2}, {"title": "融資", "span": 6},
                       {"title": "融券", "span": 6}, {"title": "", "span": 1},
                       {"title": "", "span": 1}],
            "data": [["2330", "台積電", "2,142", "967", "260", "28,164", "29,079",
                      "6,483,131", "9", "2", "0", "106", "99", "6,483,131", "5", " "]],
        }],
    }
    monkeypatch.setattr(mr.requests, "get", lambda url, **kw: _FakeResp(payload))
    out = mr.fetch_twse_margin_per_stock({"2330"})
    assert out["2330"]["margin_balance"] == 29079
    assert out["2330"]["margin_change"] == 915


_STOCK_DAY_ALL = [
    {"Code": "2330", "Name": "台積電", "ClosingPrice": "1,085.00"},
    {"Code": "00662", "Name": "富邦NASDAQ", "ClosingPrice": "119.45"},
]


def test_twse_close_finds_etf(monkeypatch):
    monkeypatch.setattr(mr.requests, "get", lambda url, **kw: _FakeResp(_STOCK_DAY_ALL))
    # 00662 是 ETF（5 位代號），Yahoo 常落後 → 改用 TWSE 官方收盤
    assert mr.fetch_twse_close("00662") == 119.45
    assert mr.fetch_twse_close("2330") == 1085.0


def test_twse_close_not_found_returns_none(monkeypatch):
    monkeypatch.setattr(mr.requests, "get", lambda url, **kw: _FakeResp(_STOCK_DAY_ALL))
    assert mr.fetch_twse_close("9999") is None


def test_twse_close_fallback_on_failure(monkeypatch):
    def boom(url, **kw):
        raise mr.requests.exceptions.ConnectionError("down")
    monkeypatch.setattr(mr.requests, "get", boom)
    assert mr.fetch_twse_close("00662") is None


# === 大盤成交額 + 市場廣度 ===

_STOCK_DAY_ALL_BREADTH = [
    # Code, Name, Change, TradeValue
    {"Code": "2330", "Name": "x", "Change": "+5.00", "TradeValue": "100000000000"},
    {"Code": "2317", "Name": "x", "Change": "-2.00", "TradeValue": "50000000000"},
    {"Code": "2454", "Name": "x", "Change": "+0.50", "TradeValue": "20000000000"},
    {"Code": "1101", "Name": "x", "Change": "0.00",  "TradeValue": "5000000000"},
    {"Code": "00878", "Name": "etf", "Change": "+0.10", "TradeValue": "10"},   # 5 位代號排除
]


def test_market_breadth_parses_and_classifies(monkeypatch):
    monkeypatch.setattr(mr.requests, "get",
                        lambda url, **kw: _FakeResp(_STOCK_DAY_ALL_BREADTH))
    out = mr.fetch_twse_market_breadth()
    # 4 檔 4 位數: 2330(+), 2317(-), 2454(+), 1101(0)
    assert out["total"] == 4
    assert out["advance"] == 2
    assert out["decline"] == 1
    assert out["unchanged"] == 1
    assert out["advance_ratio"] == 50.0
    # 成交額 ≈ 1.75e11 ÷ 1e8 = 1750 億
    assert 1700 <= out["total_value_yi"] <= 1800
    # advance_ratio=50% 落在 45-55 → neutral
    assert out["breadth_state"] == "neutral"


def test_market_breadth_fallback_on_failure(monkeypatch):
    monkeypatch.setattr(mr.requests, "get",
                        lambda url, **kw: (_ for _ in ()).throw(
                            mr.requests.exceptions.ConnectionError("down")))
    assert mr.fetch_twse_market_breadth() == {}


# === TAIEX 官方收盤 override ===

_FMTQIK_DATA = [
    {"日期": "1150519", "成交股數": "x", "成交金額": "x",
     "成交筆數": "x", "發行量加權股價指數": "41,200.00", "漲跌點數": "+100.00"},
    {"日期": "1150520", "成交股數": "x", "成交金額": "x",
     "成交筆數": "x", "發行量加權股價指數": "41,368.45", "漲跌點數": "+168.45"},
]


def test_twse_taiex_close_parses_fmtqik(monkeypatch):
    # 模擬 FMTQIK 端點：取最後一筆的「發行量加權股價指數」
    monkeypatch.setattr(mr.requests, "get",
                        lambda url, **kw: _FakeResp(_FMTQIK_DATA))
    assert mr.fetch_twse_taiex_close() == 41368.45


def test_twse_taiex_close_falls_back_on_failure(monkeypatch):
    def boom(url, **kw):
        raise mr.requests.exceptions.ConnectionError("down")
    monkeypatch.setattr(mr.requests, "get", boom)
    assert mr.fetch_twse_taiex_close() is None


def test_twse_taiex_close_rejects_garbage_values(monkeypatch):
    """若 FMTQIK 回傳指數值 < 1000（不合理），應視為錯誤回 None。"""
    bad_data = [{"日期": "1150520", "發行量加權股價指數": "5.0"}]
    monkeypatch.setattr(mr.requests, "get",
                        lambda url, **kw: _FakeResp(bad_data))
    assert mr.fetch_twse_taiex_close() is None


def test_sec_cik_map_parses(monkeypatch):
    # 模擬 SEC company_tickers.json 結構
    payload = {
        "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
        "1": {"cik_str": 1045810, "ticker": "NVDA", "title": "NVIDIA Corp"},
    }
    monkeypatch.setattr(mr.requests, "get", lambda url, **kw: _FakeResp(payload))
    mr._SEC_CIK_CACHE.clear()    # 清快取以確保重新載入
    out = mr._load_sec_cik_map()
    assert out["AAPL"] == ("0000320193", "Apple Inc.")
    assert out["NVDA"] == ("0001045810", "NVIDIA Corp")


def test_sec_cik_map_fallback_on_failure(monkeypatch):
    monkeypatch.setattr(mr.requests, "get",
                        lambda url, **kw: (_ for _ in ()).throw(
                            mr.requests.exceptions.ConnectionError("down")))
    mr._SEC_CIK_CACHE.clear()
    assert mr._load_sec_cik_map() == {}


def test_snapshot_uses_universe_codes(monkeypatch):
    """fetch_tw0050_snapshot 應依傳入的 universe 決定要抓哪些代號。"""
    captured = {}

    def fake_inst():
        return {}

    def fake_inst_cum(days_back=30, target_codes=None, **kwargs):
        captured["target_codes"] = target_codes
        return {}

    def fake_download(tickers, **kwargs):
        captured["tickers"] = tickers
        import pandas as pd
        return pd.DataFrame()

    monkeypatch.setattr(mr, "fetch_twse_institutional", fake_inst)
    monkeypatch.setattr(mr, "fetch_twse_institutional_cumulative", fake_inst_cum)
    monkeypatch.setattr(mr, "fetch_tw_monthly_revenue", lambda: {})
    monkeypatch.setattr(mr, "fetch_tdcc_major_holders", lambda tc=None: {})
    monkeypatch.setattr(mr.yf, "download", fake_download)
    # 2026-07-28:這條先前漏 patch 內部走 TWSE 的路徑 —— 批#54 封鎖網路之前它會
    # **打真實的 openapi.twse.com.tw / www.twse.com.tw**(實測 9 次),封鎖之後則
    # 固定走降級路徑。給確定性資料,讓它驗的是**成功**路徑而不是失敗分支。
    monkeypatch.setattr(mr, "fetch_tw_eps", lambda *a, **k: {})
    monkeypatch.setattr(mr, "fetch_twse_short_balance", lambda *a, **k: {})
    monkeypatch.setattr(mr, "_fetch_twse_stock_day_all",
                        lambda *a, **k: [{"Code": "2330", "ClosingPrice": "1050",
                                          "TradeValue": "1050000",
                                          "TradeVolume": "1000"},
                                         {"Code": "2454", "ClosingPrice": "1200",
                                          "TradeValue": "600000",
                                          "TradeVolume": "500"}])


    universe = {"2330": {"name": "台積電", "industry": "半導體業", "market_cap": 1e13},
                "2454": {"name": "聯發科", "industry": "半導體業", "market_cap": 2e12}}
    mr.fetch_tw0050_snapshot(universe)
    assert captured["target_codes"] == {"2330", "2454"}
    assert "2330.TW" in captured["tickers"] and "2454.TW" in captured["tickers"]


@pytest.mark.parametrize("days, want", [(60, 10.0), (15, None)])
def test_the_month_change_starts_twenty_sessions_ago(monkeypatch, days, want):
    """12/23 信把三個月的跌幅寫成「單月跌 39.18%」:基準要是 20 個交易日前,不是下載範圍的第一天。"""
    import pandas as pd
    closes = [200.0] * (days - 21) + [100.0] * 20 + [110.0] if days > 21 else [100.0] * (days - 1) + [110.0]
    frame = pd.DataFrame({"Open": closes, "Close": closes, "Volume": [1000.0] * days},
                         index=pd.bdate_range(end="2026-12-24", periods=days))
    for name in ("fetch_twse_institutional", "fetch_twse_institutional_cumulative", "fetch_tw_monthly_revenue",
                 "fetch_tdcc_major_holders", "fetch_tw_eps", "fetch_twse_short_balance", "_fetch_twse_margin_per_stock"):
        monkeypatch.setattr(mr, name, lambda *a, **k: {}, raising=False)
    monkeypatch.setattr(mr, "_fetch_twse_stock_day_all", lambda *a, **k: [])
    monkeypatch.setattr(mr._oq, "align", lambda sub, code, rows: sub)
    monkeypatch.setattr(mr.yf, "download", lambda *a, **k: pd.concat({"2330.TW": frame}, axis=1))
    row, = mr.fetch_tw0050_snapshot({"2330": {"name": "台積電", "industry": "半導體業", "market_cap": 1e13}})
    assert row["month_pct"] == want


def test_parse_twse_historical_market_day():
    payload = {"stat": "OK", "tables": [{
        "fields": ["證券代號", "證券名稱", "成交股數", "成交金額", "開盤價", "收盤價"],
        "data": [
            ["2330", "台積電", "1,000", "1,050,000", "1,040", "1,050"],
            ["00878", "ETF", "1,000", "20,000", "20", "20"],
        ],
    }]}
    rows = mr._oq.parse_day(payload)
    assert rows == [{
        "code": "2330", "name": "台積電", "volume": 1000.0,
        "trade_value": 1050000.0, "open": 1040.0, "close": 1050.0,
    }]


def test_backfill_model_history_is_incremental_and_tagged(monkeypatch):
    sessions = ["2026-05-29", "2026-06-01", "2026-06-02"]
    monkeypatch.setattr(mr, "load_twse_top100_archive", lambda: [])
    monkeypatch.setattr(mr, "_fetch_twse_listing_basics", lambda: {
        "2330": {"name": "台積電", "industry": "半導體", "shares": 1000},
    })
    monkeypatch.setattr(mr, "fetch_twse_historical_market_day", lambda day: [{
        "code": "2330", "name": "台積電", "open": 99, "close": 100,
        "volume": 1000000, "trade_value": 100000000,
    }])
    monkeypatch.setattr(mr, "_historical_taiex_closes", lambda: {
        day: 20000 for day in sessions
    })
    saved = {}
    monkeypatch.setattr(mr, "save_model_history_records",
                        lambda records: saved.setdefault("records", records))
    records, report = mr.backfill_model_history([], sessions, max_days=2)
    assert [row["session_date"] for row in records] == sessions[:2]
    assert all(row["universe_method"] == "estimated_current_shares" for row in records)
    assert report["estimated_records_added"] == 2
    assert report["remaining_sessions"] == 1
    assert saved["records"] == records


# === 融券借券賣出餘額 (TWT93U) 空方訊號 ===

_TWT93U = {
    "stat": "OK",
    "fields": ["代號", "名稱", "前日餘額", "賣出", "買進", "現券", "今日餘額",
               "次一營業日限額", "前日餘額", "當日賣出", "當日還券", "當日調整",
               "當日餘額", "次一營業日可限額", "備註"],
    "data": [
        ["0050", "元大台灣50", "1,303,000", "47,000", "21,000", "0", "1,329,000",
         "x", "106,077,000", "6,000", "0", "0", "106,083,000", "x", " "],
        ["2330", "台積電", "500,000", "0", "100,000", "0", "400,000",
         "x", "8,000,000", "0", "2,000,000", "0", "6,000,000", "x", " "],
        ["00878", "某ETF", "0", "0", "0", "0", "0", "x", "0", "0", "0", "0", "0", "x", " "],
    ],
}


def test_short_balance_parses_and_computes_change(monkeypatch):
    monkeypatch.setattr(mr.requests, "get", lambda url, **kw: _FakeResp(_TWT93U))
    out = mr.fetch_twse_short_balance({"0050", "2330"})
    # 2330: 融券400k + 借券6M = 6.4M;前日 0.5M+8M=8.5M → chg = -2.1M(回補)
    assert out["2330"]["short_balance"] == 6_400_000
    assert out["2330"]["short_balance_chg"] == -2_100_000
    assert out["2330"]["sbl_short"] == 6_000_000
    # 0050: 1.329M + 106.083M = 107.412M
    assert out["0050"]["short_balance"] == 107_412_000
    assert "00878" not in out      # 5 位代號(非 4 碼普通股)排除


def test_short_balance_fallback_on_failure(monkeypatch):
    def boom(url, **kw):
        raise mr.requests.exceptions.ConnectionError("down")
    monkeypatch.setattr(mr.requests, "get", boom)
    assert mr.fetch_twse_short_balance() == {}


# === 類股資金輪動 (sector rotation) ===

def _rot_snapshot():
    return (
        [{"industry": "半導體業", "pct_5d": v} for v in (5, 6, 7, 8)] +
        [{"industry": "航運業", "pct_5d": v} for v in (3, 4, 5)] +
        [{"industry": "金融保險業", "pct_5d": v} for v in (0, 1, 2, 1)] +
        [{"industry": "生技醫療業", "pct_5d": v} for v in (-3, -4, -5)] +
        [{"industry": "玻璃陶瓷", "pct_5d": v} for v in (-6, -7, -8)] +
        [{"industry": "未分類", "pct_5d": 100}] +          # 應排除(無類股)
        [{"industry": "觀光業", "pct_5d": 2}]              # 檔數 <3 應排除
    )


def test_sector_rotation_ranks_and_filters():
    r = mr._sector_rotation(_rot_snapshot())
    # 大盤中位:18 筆合格 p5(含觀光1檔)中位數 = 1.5,排除「未分類」的 100
    assert r["market_median"] == 1.5
    # 強勢由高到低、相對 = 中位 − 大盤中位(1.5)
    strong = r["strong"]
    # 2026-11-04 使用者:只有真的強於大盤才算強勢,前 4 名裡相對 ≤0 的不列
    assert all(x[2] > 0 for x in strong) and [x[0] for x in strong] == ['半導體業', '航運業']
    assert strong[0] == ("半導體業", 6.5, 5.0, 4)
    # 轉弱:最弱類股(玻璃陶瓷),且不與強勢前 4 名重疊
    assert any(w[0] == "玻璃陶瓷" for w in r["weak"])
    assert all(w[0] not in [s[0] for s in strong] for w in r["weak"])


def test_sector_rotation_excludes_unclassified_and_small():
    r = mr._sector_rotation(_rot_snapshot())
    names = [x[0] for x in r["strong"]] + [x[0] for x in r["weak"]]
    assert "未分類" not in names      # 無 industry 標籤者不計
    assert "觀光業" not in names      # 成分股 <3 檔者不計


def test_sector_rotation_empty_or_too_few_returns_empty():
    assert mr._sector_rotation([]) == {}
    assert mr._sector_rotation([{"pct_5d": 1}, {"pct_5d": 2}]) == {}    # 無 industry
    # 只有 2 個合格類股(<3)→ 不具輪動意義
    snap = ([{"industry": "A", "pct_5d": v} for v in (1, 2, 3)] +
            [{"industry": "B", "pct_5d": v} for v in (4, 5, 6)])
    assert mr._sector_rotation(snap) == {}


def test_short_cover_ratio_feature_registered():
    assert "short_cover_ratio" in mr.MODEL_FEATURES
    snap = mr._snapshot_for_model([{
        "code": "2330", "close": 1000.0, "short_cover_ratio": 12.5,
        "short_balance": 6_400_000, "short_balance_chg": -2_100_000}])
    assert snap["2330"].get("short_cover_ratio") == 12.5
