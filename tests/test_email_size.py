"""信件超過約 100KB 也不刪體育,只留紀錄(2026-12-28 使用者;取代 11-17 的精簡)。"""
import re

import email_size
import morning_report as mr


def _sports():
    games = [{"when": f"11/{18 + i} 08:00", "text": f"GAME{i}"} for i in range(8)]
    games.insert(1, {"when": "11/18", "text": "HIDDEN", "phase": 1})
    news = {"NBA": [{"title": f"NBANEWS{i}", "link": f"https://x/{i}"} for i in range(3)],
            "MLB": [{"title": f"MLBNEWS{i}", "link": f"https://y/{i}"} for i in range(3)]}
    return {"nba_fixtures": games, "news": news}


def _quotes():
    def base(t):
        return {"ticker": t, "date": "2026-11-16", "close": 100.0, "prev_close": 99.0, "change_pct": 1.01}
    return {"QQQ": base("QQQ"), "TSM": base("TSM"), "SPY": base("SPY"),
            "USDTWD": 31.0, "USDTWD_prev": 31.1, "MACRO": {}, "SEC_FILINGS": [], "TAIFEX_OI": {},
            "MARGIN": {}, "WEEKLY": {}, "EARNINGS_PROXIMITY": {}, "HISTORY": [], "NIGHT_TXF": {},
            "TAIEX_PRED": {}, "BACKTEST": "", "ALERTS": [], "DATA_QUALITY": [], "SPORTS": _sports()}


def _render():
    page = mr.render_html(_quotes(), {"error": "x"}, {"error": "x"}, "x", "2026-11-17", "每日報")
    return re.sub(r"產出 \d\d:\d\d", "產出", page)          # 兩次渲染剛好跨分鐘時,只有這裡會不同


def test_an_oversized_mail_keeps_every_game_and_headline(monkeypatch, capsys):
    whole = _render()
    assert "email_over_100kb" not in capsys.readouterr().out
    monkeypatch.setattr(email_size, "LIMIT_KB", 1.0)
    html = _render()
    assert html == whole and all(x in html for x in ("GAME7", "NBANEWS2", "MLBNEWS2"))
    assert "email_over_100kb" in capsys.readouterr().out
