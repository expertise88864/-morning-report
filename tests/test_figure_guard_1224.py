"""寄出前核對(使用者 2026-12-24):只改答案唯一的矛盾;158 封存檔重播時誤改的寫法都釘在這裡。"""
import pytest

import figure_guard as fg

KNOWN = {"day": {"SOX": -2.91, "TSM": -2.29, "TAIEX": -3.61, "NIGHT": 2.14, "VIX": -7.76},
         "level": {"TAIEX": (37600.0, 37271.13), "2330": (2042.0, 2065.0)}, "stance": "中性"}


@pytest.mark.parametrize("before, after", [
    # 12-24 實信的兩處
    ("- 判斷｜2330 今日參考 2,042 元，開盤小高後震盪｜理由", "- 判斷｜2330 今日參考 2,042 元，開盤小低後震盪｜理由"),
    ("若 2330 站上 2,076 元並收盤守穩，偏空判斷推翻", "若 2330 站上 2,076 元並收盤守穩，上述判斷推翻"),
    # 數字相同、方向寫反
    ("費半單日漲 2.91%，壓力仍在。", "費半單日跌 2.91%，壓力仍在。"),
    ("費半 +2.91% 與台積電 ADR 漲 2.29% 同向", "費半 -2.91% 與台積電 ADR 跌 2.29% 同向"),
    ("加權今天開低機會大", "加權今天開高機會大"),
    ("模型估計加權開盤", "模型估計加權開盤"),
    ("加權模型估計開盤 38,900 點", "加權模型估計開盤 37,600 點"),
    ("2330 今日合理價 2,107 元", "2330 今日合理價 2,042 元"),
])
def test_contradictions_are_corrected(before, after):
    fixed, log = fg.correct(before, KNOWN)
    assert fixed == after and bool(log) == (before != after)


@pytest.mark.parametrize("text", [
    "費半單日大漲5.2%，台積電ADR漲5.55%",                        # 07-23:別天的新聞
    "SK 海力士：ADR 昨夜跌 7.47%，創上市後新低",                  # 07-28:別家公司
    "中性，開高不追，2330 近 2,116 元先看量能",                   # 12-21:條件句
    "2330 開高後能否維持", "若 2330 開高則減碼", "2330 開高走低", "美股開高帶動 2330",
    "加權指數的下緣支撐會比模型估計的 39,451.96 點更早受到測試",   # 11-19:區間下緣
    "加權開盤站回 38,900 點上方", "2330 合理價低於 1,900 元才考慮",
    "若費半單日漲逾 2.91%，轉向修正", "費半前一日漲 2.91%", "費半五日來漲 2.91%",
    "[費半單日漲 2.91%](https://example.com/a)", "費半單日跌 2.91%", "公開高層談話", "台指期 +2.14%",
    "中性立場不變，偏空訊號仍在", "召開高峰會",
])
def test_everything_else_is_left_alone(text):
    assert fg.correct(text, KNOWN) == (text, [])


def test_a_flat_forecast_or_missing_facts_never_rewrite():
    flat = {"day": {"SOX": None}, "level": {"TAIEX": (37280.0, 37271.13), "2330": (None, None)}, "stance": ""}
    for text in ("加權開盤小高", "2330 開盤小高", "費半單日漲 2.91%", "偏空判斷推翻", "2330 今日合理價 2,107 元"):
        assert fg.correct(text, flat) == (text, [])


def test_facts_come_from_the_same_table_the_reader_sees():
    quotes = {"TAIEX_PRED": {"pred_open": 37600.0, "last_close": 37271.13}, "TAIEX_SESSION_PCT": -3.61,
              "MACRO": {"SOX": {"close": 9831.0, "prev_close": 9662.6, "change_pct": 1.74}}, "NIGHT_TXF": {"night_pct": 2.14},
              "STANCE_PY": {"label": "中性"}}
    known = fg.facts(quotes, {"mid": 2042.0, "last_2330": 2065.0})
    assert known["day"]["SOX"] == 1.74 and known["day"]["TAIEX"] == -3.61 and known["day"]["NIGHT"] == 2.14
    assert known["level"]["2330"] == (2042.0, 2065.0) and known["stance"] == "中性"


def test_failure_keeps_the_original_text(monkeypatch):
    monkeypatch.setattr(fg, "facts", lambda *_: 1 / 0)
    assert fg.safe("費半單日漲 2.91%", {}) == "費半單日漲 2.91%"


def test_the_mail_uses_the_corrected_text():
    import inspect

    import morning_report as mr
    source = inspect.getsource(mr.render_html)
    assert source.index("_figures.safe(") < source.index("_extract_summary(analysis_for_render)")
