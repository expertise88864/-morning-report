"""2026-12-26(六,美股耶誕休市)實信:費半與 VIX 被改成 0%、期交所官網擋程式、補來源與重複的媒體名。"""
from __future__ import annotations

import re

import pytest

import brief_blocks as bb
import deep_read
import evidence_autocite
import legacy_evidence as le
import morning_report as mr
import second_source as ss
import taifex_open as tx
import weather_card


class _R:
    def __init__(self, payload=None, status=200, text=""):
        self.payload, self.status_code, self.text, self.content = payload, status, text, text.encode("big5", "replace")

    def raise_for_status(self):
        if self.status_code >= 400:
            raise mr.requests.HTTPError(str(self.status_code))

    def json(self):
        return self.payload


# ── 第二來源:休市日前收等於收盤 ───────────────────────────
def _row(close, prev, pct):
    return {"close": close, "prev_close": prev, "change_pct": pct, "date": "2026-12-24"}


def test_a_rolled_previous_close_does_not_erase_the_real_move():
    sox, vix = _row(9743.253, 9831.265, -0.9), _row(14.82, 15.68, -5.48)
    assert ss._compare("SOX", sox, ("2026-12-24", 9743.253, 9743.253)) == "unchecked"
    assert ss._compare("VIX", vix, ("2026-12-24", 14.82, 14.82)) == "unchecked"
    assert (sox["change_pct"], vix["change_pct"]) == (-0.9, -5.48) and "prev_source" not in sox


def test_a_truly_flat_day_still_agrees_and_a_wrong_previous_close_is_still_fixed():
    assert ss._compare("SPY", _row(100.0, 100.0, 0.0), ("2026-12-24", 100.0, 100.0)) == "agreed"
    wrong = _row(9831.265, 10125.62, -2.91)
    assert ss._compare("SOX", wrong, ("2026-12-24", 9831.265, 9662.635)) == "fixed" and wrong["change_pct"] == 1.75


def test_a_rolled_previous_close_does_not_invent_a_flat_day_when_ours_is_missing():
    row = _row(9743.253, None, None)
    assert ss._compare("SOX", row, ("2026-12-24", 9743.253, 9743.253)) == "unchecked"
    assert row["change_pct"] is None and row["prev_close"] is None


# ── 期交所開放資料 ────────────────────────────────────
SPOTS = {"1151223": 37271.13, "1151224": 38040.02}


def _oi(item, net, day="20261224", code="臺股期貨"):
    return {"Date": day, "ContractCode": code, "Item": item, "TradingVolume(Net)": "-1467", "OpenInterest(Net)": net,
            "ContractValueofOpenInterest(Net)(Thousands)": "-761827153"}


def _fut(month, settle, session="一般", day="20261224", contract="TX"):
    return {"Date": day, "Contract": contract, "ContractMonth(Week)": month, "SettlementPrice": settle, "TradingSession": session}


OI = [_oi("自營商", "-2671"), _oi("投信", "98617"), _oi("外資及陸資", "-99,484"), _oi("外資及陸資", "1", code="小型臺指期貨")]
FUT = [_fut("202702", "38434"), _fut("202701", "NULL", "盤後"), _fut("202701", "38287"), _fut("202701W1", "1111"),
       _fut("202701/202702", "-"), _fut("202612", "5", contract="MTX")]


def _open(url, **_):
    return _R(OI if "Institutional" in url else FUT)


def test_open_data_gives_the_same_position_and_basis_as_the_site():
    assert tx.foreign_oi(_open, SPOTS) == {"date": "2026/12/24", "foreign_oi_net": -99484, "invest_oi_net": 98617, "dealer_oi_net": -2671}
    assert tx.basis(_open, SPOTS) == {"date": "2026/12/24", "fut_month": "202701", "fut_settle": 38287.0, "spot": 38040.02,
                                      "diff": 247, "div_season": False}


@pytest.mark.parametrize("spots", [{}, None, {"1151228": 38100.0}])
def test_stale_or_undated_open_data_is_not_used(spots):
    assert tx.foreign_oi(_open, spots) == {} and tx.basis(_open, spots) == {}


@pytest.mark.parametrize("reply", [_R(status=503), _R({"error": "x"}), _R([]), _R(["x"]), _R([_oi("外資及陸資", "-")])])
def test_broken_open_data_leaves_the_block_out(reply):
    assert tx.foreign_oi(lambda *a, **k: reply, SPOTS) == {} and tx.basis(lambda *a, **k: reply, SPOTS) == {}


def test_a_blocked_site_is_asked_once_and_the_open_data_takes_over(monkeypatch, capsys):
    posts = []
    monkeypatch.setattr(mr.requests, "post", lambda url, **k: posts.append(url) or _R(status=403, text="Just a moment..." * 40))
    monkeypatch.setattr(mr, "_http_get", _open)
    monkeypatch.setattr(mr, "_fmtqik_taiex_by_roc_date", lambda: SPOTS)
    assert mr.fetch_taifex_foreign_futures()["foreign_oi_net"] == -99484
    assert mr.fetch_taifex_night_session() == {}
    assert len(posts) == 2 and capsys.readouterr().out.count("taifex_site_blocked") == 2


# ── 補來源 ────────────────────────────────────────
CITED = {"title": "俄媒：俄羅斯下個月啟動對大陸「遠東」管道天然氣供氣 - 經濟日報", "link": "https://news.example/cited", "excerpt": "年輸氣能力 100 億立方公尺。"}
RIGHT = {"title": "俄媒：俄羅斯下月啟動遠東天然氣管線　擴大對中供氣", "link": "https://news.example/right",
         "excerpt": "年輸氣能力將由 100 億立方公尺提高到 120 億立方公尺。"}
UNRELATED = {"title": "台灣天然氣接收站擴建", "link": "https://news.example/other", "excerpt": "年處理量 120 億立方公尺。"}
GAS = "- **俄羅斯下月啟動遠東管線對中國供氣**：年輸氣能力由 100 億立方公尺提高到 120 億。[B 級・信心:中]"
JENTECH = {"title": "【即時新聞】健策(3653)營收年增103%飆漲停", "link": "https://news.example/3653", "excerpt": "11月合併營收達34.70億元，年成長103.93%。"}


def _audit(section, line, cited, others):
    le.reset()
    ids = "".join(le.tag(s).strip() for s in cited)
    for s in others:
        le.tag(s)
    manifest = {}
    out = le.audit(f"## {section}\n{line}{ids}\n", {}, manifest)
    le.reset()
    return out, manifest["llm"]["legacy_evidence"]


def test_a_world_event_gets_the_article_about_the_same_event():
    out, report = _audit("七之二、世界大事", GAS, [CITED], [UNRELATED, RIGHT])
    assert report["failed"] == 0 and report["autocited"] == 1
    assert "news.example/right" in out and "news.example/other" not in out


def test_a_shared_number_alone_is_not_the_same_event():
    out, report = _audit("七之二、世界大事", GAS, [CITED], [UNRELATED])
    assert report["autocited"] == 0 and "news.example/other" not in out
    assert not evidence_autocite.same_event("**中國供氣**：x", RIGHT["title"])      # 標題太短不判
    assert not evidence_autocite.same_event("沒有粗體標題", RIGHT["title"])


def test_a_company_item_without_any_source_needs_two_matching_numbers():
    line = "- **健策（3653，均熱片廠）**：11 月營收 34.70 億元、年增 103.9%。[C 級・信心:低-中]"
    out, report = _audit("八、科技板塊", line, [], [JENTECH])
    assert report["failed"] == 0 and "[C 級・信心:低-中][" in out and "[C 級・信心:低-中](" not in out and "](https://news.example/3653)" in out
    out, report = _audit("八、科技板塊", "- **健策（3653，均熱片廠）**：11 月營收 34.70 億元。", [], [JENTECH])
    assert report["failed"] == 1 and "news.example" not in out
    # 同一個數字在標題與內文各寫一次,仍然只算一個(外審 PR #116)
    twice = "- **健策（3653，均熱片廠）11 月營收 34.7 億元**：11 月合併營收達 34.70 億元，法人看好散熱需求。"
    assert "news.example" not in _audit("八、科技板塊", twice, [], [JENTECH])[0]


def test_an_added_source_never_turns_another_bracket_into_its_link():
    body = "- **健策（3653，均熱片廠）**：11 月營收 34.70 億元、年增 103.9%。"
    for tail in ("[C 級・信心:低-中] [經濟日報]", "[本報行情統計]", "[行情觀察・信心:低-中]", "[經濟日報] [C 級・信心:低-中]"):
        out, report = _audit("八、科技板塊", body + tail, [], [JENTECH])
        assert report["autocited"] == 1 and "](https://news.example/3653)" in out, tail
        for tag in re.findall(r"\[[^\]]+\]", tail):
            assert tag in out and tag + "(" not in out, (tag, out)


# ── 顯示 ─────────────────────────────────────────
def test_the_week_shows_one_number_per_day_so_columns_cannot_collide():
    def city(name, highs):
        week = [{"date": f"2026-12-{26 + i}", "wd": "六日一二三四"[i], "t_max": t, "t_min": 9, "rain_prob": 76} for i, t in enumerate(highs)]
        return {"name": name, "t_min": 10, "t_max": 14, "label": "毛毛雨", "rain_prob": 33, "week": week}
    page = weather_card.render([city("彰化市", [14, 17, 22, 25, 25, 26]), city("台中北區", [12, 17, 21, 25, 27, 27])], [], [], "", "", "", str)
    week = page[page.index("未來一週"):]
    cells = re.findall(r"<td[^>]*>([^<]*)</td>", week)
    assert cells[5:10] == ["17", "22", "25", "27", "27"] and "–" not in "".join(cells) and "兩地取較高的" in week


def test_repeated_outlets_are_numbered():
    links = " ".join(f'<a href="https://x/{i}">{name}</a>' for i, name in enumerate(("自由財經", "自由財經", "UDN", "自由財經")))
    assert re.sub("<[^>]+>", "", bb.number_repeats(links)) == "自由財經 自由財經 2 UDN 自由財經 3"
    item = {"title": "題", "line": "", "rows": [("發生什麼", "事")], "grade": "", "links": {"https://x/1": "鉅亨", "https://x/2": "鉅亨"}}
    assert "鉅亨 2</a>" in deep_read.render([item], lambda u: u)
