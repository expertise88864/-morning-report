# -*- coding: utf-8 -*-
"""2026-12-24 使用者截圖:iPhone 的 Gmail 上版面像跑版。

Gmail 沒有套用 @media 規則,可用寬度約 350px;行情表七欄把整封信撐到 396px,於是整封被等比縮小。
"""
import datetime as dt

from bs4 import BeautifulSoup

import brief_blocks as bb
import email_mobile as em
import market_table as mt
import morning_report as mr


def _days(count):
    day, out = dt.date(2025, 10, 1), []
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day.isoformat())
        day += dt.timedelta(days=1)
    return out


def _history(count=60):
    return [(d, 30000.0 + 100 * i) for i, d in enumerate(_days(count))]


def test_market_table_keeps_all_seven_values_in_five_equal_columns():
    page = mt.render({"MACRO": {}, "MARKET_HISTORY": {"SOX": _history()}})
    soup = BeautifulSoup(page, "html.parser")
    table = soup.find("table")
    assert "table-layout:fixed" in table["style"] and "mail-wide" not in page
    assert [th.get_text("/") for th in table.find_all("th")] == ["市場/收盤", "1 日", "5 日", "1 個月", "今年/位置"]
    row = next(tr for tr in table.find_all("tr") if "費城半導體" in tr.get_text())
    cells = [td.get_text("/") for td in row.find_all("td")]
    assert len(cells) == 5 and cells[0].endswith("35,900") and cells[4].endswith("100")


def test_a_day_missing_from_the_price_history_does_not_shift_the_index_changes():
    """實信:Yahoo 漏了 12/22,加權 -3.61% 被寫成 -5.7%,5 日與 1 個月也各多算一天。"""
    full = _history()
    last, prev = full[-1], full[-2]
    quotes = {"TAIEX_PRED": {"last_close": last[1]}, "LAST_TRADING_SESSION": last[0],
              "TAIEX_SESSION_PCT": round((last[1] / prev[1] - 1) * 100, 2)}

    def row(history):
        return mt.rows({**quotes, "MARKET_HISTORY": {"TAIEX": history}})[0][1][0]
    good, gap = row(full), row(full[:-2])
    assert [gap[k] for k in ("d1", "d5", "m1")] == [good[k] for k in ("d1", "d5", "m1")]
    assert abs(good["d1"] - quotes["TAIEX_SESSION_PCT"]) < 0.02
    quotes["TAIEX_SESSION_PCT"] = None                # 沒有官方漲跌幅時照舊用歷史
    assert row(full)["d5"] == good["d5"]


def test_front_blocks_use_the_full_width_without_a_number_column():
    page = bb.calls([("2330 今日參考 2,042 元", "夜盤上漲。", "站上 2,076 元")] * 3)
    assert "<table" not in page and [f"判斷 {i}" in page for i in (1, 2, 3)] == [True] * 3
    lead = bb.lead("中性", "", [("市場立場", "中性", None), ("台積電開盤", "2,042", -1.1), ("加權開盤", "37,442", 0.5)])
    assert "table-layout:fixed" in lead and lead.count("<td") == 3 and "-1.1%" in lead


def test_mail_shell_has_no_second_frame_or_minimum_width():
    page = mr.render_html({"MACRO": {}}, {"error": "x"}, {"error": "x"}, "x", "2026-12-24", "每日報")
    shell = BeautifulSoup(page, "html.parser").select_one("table.mail-container")
    assert "table-layout:fixed" in shell["style"] and "min-width" not in shell["style"]
    assert "padding:12px 4px" not in page and "20px 16px 8px" not in page


def test_half_width_punctuation_between_chinese_becomes_full_width_only_in_text():
    page = ('<style>.a{color:red;}</style><a href="https://x.tw/中,文?a=1,2" title="甲,乙">早安!短袖為主,室內:備外套;走</a>'
            "2,042 元 21:30 加權:-3.61% <b>甲</b>,乙")
    out = em.full_width(page)
    assert "早安！短袖為主，室內：備外套；走" in out
    assert 'href="https://x.tw/中,文?a=1,2" title="甲,乙"' in out and ".a{color:red;}" in out
    assert "2,042 元 21:30 加權:-3.61%" in out and em.full_width(out) == out


def test_internal_control_review_filings_are_routine_but_penalties_and_press_news_stay():
    """使用者 2026-12-24:國泰投信的內控專案審查報告「這則新聞比較小應該不用顯示」。"""
    import announcement_filter as af
    import news_display_quality as nq
    title = "代子公司國泰投信公告取得非簽證會計師出具\r\n內部控制制度專案審查報告"
    caps = {"2882": 9e11}
    assert af.routine({"code": "2882", "title": title}, caps)
    assert af.routine({"code": "2882", "title": "公告本公司內部控制制度聲明書"}, caps)
    assert not af.routine({"code": "2882", "title": "代子公司公告因內部控制制度審查缺失遭金管會裁罰600萬元"}, caps)
    assert not af.routine({"code": "2882", "title": "公告本公司內部控制重大缺失致延遲申報"}, caps)
    press = {"title": "輝達內部控制制度審查報告出爐 將重查台灣出貨", "source": "中央社"}
    news, quotes = nq.current_inputs([press], {"TW_MOPS": [{"code": "2882", "title": title}]}, dt.date(2026, 12, 24), [])
    assert [n["title"] for n in news] == [press["title"]] and quotes["TW_MOPS"] == []
