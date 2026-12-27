# -*- coding: utf-8 -*-
"""拿掉沒有依據的總經固定因果,改由程式核對(2026-12-27 使用者核可)。"""
import pandas as pd

import co_move
import morning_report as mr
import run_recording
import writing_rules


def _closes(a, b, one="10Y", two="SOX"):
    days = pd.bdate_range("2026-08-03", periods=len(a))
    return {one: pd.Series(a, index=days), two: pd.Series(b, index=days)}


def _path(start, moves):
    out = [start]
    for m in moves:
        out.append(out[-1] + m)
    return out


STEPS = [0.03, -0.02, 0.05, -0.04, 0.01, -0.03] * 11


def test_rates_and_chips_moving_together_cannot_be_called_a_cause():
    """12/17–12/25 八封信都寫「折現率高壓低科技股」,當時兩者近 60 日是同漲同跌。"""
    rows = co_move.check(_closes(_path(4.8, STEPS), _path(8000, [s * 2000 for s in STEPS])))
    assert len(rows) == 1 and rows[0]["corr"] > 0.9 and rows[0]["holds"] is False
    note = co_move.prompt_note({"CO_MOVE": {"rows": rows}})
    assert "今天不成立" in note and "不可以寫成當天漲跌的原因" in note and "10 年期殖利率 -3bp" in note


def test_the_usual_story_is_allowed_only_on_days_it_fits():
    opposite = co_move.check(_closes(_path(4.8, STEPS), _path(8000, [-s * 2000 for s in STEPS])))[0]
    assert opposite["holds"] is True and "可以寫成同時發生" in co_move.prompt_note({"CO_MOVE": {"rows": [opposite]}})
    today_differs = co_move.check(_closes(_path(4.8, STEPS), _path(8000, [-s * 2000 for s in STEPS[:-1]] + [-60])))[0]
    assert today_differs["holds"] is False and today_differs["corr"] < -0.3
    dollar = co_move.check(_closes(_path(100, STEPS), _path(32, STEPS), "DXY", "USDTWD"))[0]
    assert dollar["holds"] is True


def test_short_or_missing_history_says_nothing():
    assert co_move.check({}) == [] == co_move.check(_closes([4.8] * 20, [8000.0] * 20)) == co_move.check(_closes([4.8] * 70, [8000.0] * 70))
    assert co_move.prompt_note(None) == "" == co_move.prompt_note({"CO_MOVE": {"rows": []}})


def test_the_unsupported_causes_are_gone_from_the_prompt():
    from tests.test_data_validation import _empty_quotes
    prompt = mr._build_prompt(_empty_quotes(), {"error": "x"}, {"error": "x"}, [], [], "")
    for phrase in ("成長股估值壓力（折現率↑）", "偏空成長股;<", "系統性避險升溫", "三殺成長股", "新興市場資金流出"):
        assert phrase not in prompt and phrase not in open(writing_rules.__file__, encoding="utf-8").read(), phrase
    assert "不是單日漲跌的原因" in prompt and "不套固定因果" in prompt
    alerts = mr.detect_market_alerts({"MACRO": {"10Y": {"change_pct": 2.5}, "DXY": {"change_pct": 0.9}}}, {}, {}, {})
    assert {"10Y 殖利率急升", "美元指數急升"} <= {a["title"] for a in alerts} and not any("將承壓" in a["detail"] or "外流壓力大" in a["detail"] for a in alerts)


def test_the_check_survives_the_recording():
    rows = co_move.check(_closes(_path(4.8, STEPS), _path(8000, STEPS)))
    assert run_recording.unpack(run_recording.pack({"rows": rows})) == {"rows": rows}
