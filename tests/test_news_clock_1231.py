"""消息時鐘與存檔檢索(2026-12-31 使用者同意):時間先後由程式寫,查不準就不寫。"""
import datetime as dt

import pytest

import deep_read
import market_table
import news_clock as nc
import news_memory
import prior_chapters as pc
import reaction_table

TPE = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime(2026, 12, 31, 6, 30, tzinfo=TPE)


def _at(day: int, hour: int, minute: int = 0) -> dt.datetime:
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=TPE)


def _series(last: dict, shut=()) -> list:
    """60 多個平日、每天 ±1%,最後幾天用指定的漲跌。"""
    day, value, out = dt.date(2026, 9, 1), 100.0, []
    while day <= dt.date(2026, 12, 30):
        if day.weekday() < 5 and day.isoformat() not in shut:
            value *= 1 + last.get(day.isoformat(), 1 if len(out) % 2 else -1) / 100
            out.append((day.isoformat(), value))
        day += dt.timedelta(days=1)
    return out


HISTORY = {"TAIEX": _series({"2026-12-30": 0.5}, ("2026-12-25",)), "SOX": _series({"2026-12-29": -2, "2026-12-30": -3}, ("2026-12-25",)),
           "NVDA": _series({"2026-12-29": 0.2, "2026-12-30": 0.1}, ("2026-12-25",))}


def test_sessions_after_the_news_are_counted_per_market():
    # 12/29 20:00(台北)見報:台股 12/30 開過盤,美股 12/29、12/30 兩晚都在之後
    said = nc.line(_at(29, 20), NOW, HISTORY, "2026-12-30", "輝達改租不賣")
    assert "12/29 20:00" in said and "台股交易過 1 天，加權 +0.5%，在平常起伏之內" in said
    assert "美股交易過 2 天，費半累計 -4.9%，明顯超出平常" in said
    assert "同一段時間輝達 +0.3%，在平常起伏之內。" in said


def test_a_close_before_the_news_is_not_evidence():
    assert nc.line(_at(31, 5, 30), NOW, HISTORY, "2026-12-30").endswith("台股和美股都還沒交易過。")
    # 12/31 02:30 是美股交易途中,那一天不算完整反映
    assert "美股在交易途中見報，還沒有完整交易過一天" in nc.line(_at(31, 2, 30), NOW, HISTORY, "2026-12-30")


def test_a_late_price_never_becomes_not_traded_yet():
    late = {**HISTORY, "SOX": HISTORY["SOX"][:-1]}
    assert "美股" not in nc.line(_at(29, 20), NOW, late, "2026-12-30")
    assert nc.line(_at(29, 20), NOW, {**HISTORY, "TAIEX": HISTORY["TAIEX"][:-1]}, "2026-12-30") == ""
    assert nc.line(_at(29, 20), NOW, HISTORY, "") == ""


def test_summer_and_winter_new_york_hours():
    summer = [(d, 1.0) for d in ("2027-07-01",)]
    after, _ = nc._sessions([summer[0][0]], dt.datetime(2027, 7, 1, 21, 40, tzinfo=TPE), dt.datetime(2027, 7, 2, 6, tzinfo=TPE), True)
    assert after == []                      # 夏令 21:30 開盤,21:40 已經在交易途中
    after, _ = nc._sessions(["2026-12-30"], _at(30, 21, 40), NOW, True)
    assert after == ["2026-12-30"]          # 冬令 22:30 才開盤


def _row(when: dt.datetime, title: str, excerpt: str) -> dict:
    return {"title": title, "excerpt": excerpt, "published_at": when.isoformat(), "url": f"https://example.com/{when:%d%H%M}"}


ROWS = [_row(_at(20, 4), "台積電純晶圓代工市占衝近七成", "市占統計"),
        _row(_at(28, 1), "聯準會會議紀要週三揭曉 市場押注再升息", "預告"),
        _row(_at(29, 5, 20), "債市先喊怕！甲骨文首破420基點 輝達違約保障創新高", "甲骨文五年期信用違約交換突破 420 基點，創公司紀錄"),
        _row(_at(29, 9), "甲骨文信用違約交換創高 債市憂 AI 借貸", "甲骨文五年期信用違約交換升破 420 基點"),
        *[_row(_at(10 + i, 9), f"第 {i} 家銀行公布房貸利率", "房貸利率調整與新青安") for i in range(15)]]
ITEM = {"title": "AI 債務保險創高，股價尚未定價", "links": {}, "rows": [
    ("發生什麼", "甲骨文 5 年期信用違約交換本月首度突破 420 個基點，創公司紀錄。"), (nc.LABEL, "沒有")]}


def test_index_finds_the_same_story_and_nothing_else():
    index = pc.Index(ROWS, [{"title": ITEM["title"], "excerpt": ITEM["rows"][0][1]}, {"title": "颱風登陸菲律賓", "excerpt": "強風豪雨"}])
    assert [hit[2]["title"][:4] for hit in index.nearest(0)] == ["債市先喊", "甲骨文信"]
    assert index.nearest(1) == []


def test_attach_puts_the_program_sentence_first(monkeypatch):
    monkeypatch.setattr(news_memory, "load", lambda *a, **k: ROWS)
    quotes = {"NEWS_ARCHIVE": "x", "MARKET_HISTORY": HISTORY, "LAST_TRADING_SESSION": "2026-12-30"}
    rows = dict(nc.attach([ITEM], quotes, NOW)[0]["rows"])
    assert rows[nc.LABEL].startswith("相關報導最早 12/29 05:20 見報。之後台股交易過 2 天") and "沒有" not in rows[nc.LABEL]
    said = {**ITEM, "rows": [ITEM["rows"][0], (nc.LABEL, "五年期違約交換升 30 基點。")]}
    assert dict(nc.attach([said], quotes, NOW)[0]["rows"])[nc.LABEL].endswith("五年期違約交換升 30 基點。")
    assert dict(ITEM["rows"])[nc.LABEL] == "沒有"          # 原本的清單不改動


def test_no_archive_or_a_broken_one_never_stops_the_letter(monkeypatch, capsys):
    assert dict(nc.attach([ITEM], {}, NOW)[0]["rows"])[nc.LABEL] == "無法判斷，沒有可靠的價格依據。"

    def broken(*a, **k):
        raise ValueError("bad partition")
    monkeypatch.setattr(news_memory, "load", broken)
    assert dict(nc.attach([ITEM], {"NEWS_ARCHIVE": "x"}, NOW)[0]["rows"])[nc.LABEL].startswith("無法判斷")
    assert "news-clock" in capsys.readouterr().err


def test_previews_are_not_the_news_itself():
    assert nc._PREVIEW.search(ROWS[1]["title"]) and not nc._PREVIEW.search(ROWS[2]["title"])


def test_company_prices_are_fetched_but_not_listed():
    shown = {key for _, rows in market_table.GROUPS for _, key, *_ in rows}
    assert set(nc.COMPANIES) <= set(market_table._SYMBOLS) and not set(nc.COMPANIES) & shown
    assert "輝達" in reaction_table.prompt_note({"MARKET_HISTORY": HISTORY})
    assert nc._named("台積電漲價，輝達改租") == "2330" and nc._named("美超微電腦財報") == "" and nc._named("颱風") == ""


def test_the_writer_no_longer_judges_timing():
    assert nc.RULE in deep_read.FORMAT and "四選一" not in deep_read.FORMAT


# ---------- 前一章 ----------

LONG = "聯準會公布 9 月會議紀要，多數官員認為 10 月可以維持利率不變，但 12 月再升息 1 碼可能適當，並指出服務類通膨仍在 3.4%。" * 2
PAST = [_row(_at(8, 3), "聯準會公布9月會議紀要 12月再升息", LONG), _row(_at(9, 3), "聯準會9月會議紀要 官員看法分歧", LONG),
        _row(_at(3, 9), "聯準會公布9月會議紀要", "太短"), _row(_at(30, 9), "聯準會會議紀要今晚公布", LONG),
        *[_row(_at(1 + i, 12), f"第 {i} 家銀行公布房貸利率", "房貸利率調整與新青安，" * 20) for i in range(15)]]
NEWS = {"title": "聯準會公布12月會議紀要 幾乎所有官員認為還要升息", "summary": "聯準會公布 12 月會議紀要，幾乎所有官員認為再升息適當。",
        "link": "https://example.com/minutes"}


def _numbers(text):
    import newsroom_checks
    return newsroom_checks._numbers(text)


def _found(monkeypatch):
    monkeypatch.setattr(news_memory, "load", lambda *a, **k: PAST)
    return pc.find("x", [("紀要偏鷹", NEWS)], NOW, lambda text, n: text[:n])


def test_candidates_are_older_spaced_and_long_enough(monkeypatch):
    found = _found(monkeypatch)
    assert [(k, v["day"].day, v["topic"]) for k, v in found.items()] in ([("H1", 8, 0)], [("H1", 9, 0)])
    asked = pc.ask(found)
    assert "<UNTRUSTED_SOURCE_DATA>" in asked and "給第 1 則" in asked and pc.ask({}) == ""


def test_a_checked_chapter_reaches_the_letter_and_a_made_up_one_does_not(monkeypatch):
    found = _found(monkeypatch)
    good = "多數官員認為 12 月再升息 1 碼可能適當，服務類通膨仍在 3.4%"
    section = "## 七、昨夜三大重點\n- 重點｜紀要偏鷹｜一句\n  發生什麼｜公布紀要。\n  前一章｜H1｜{}"
    text, facts = pc.settle(section.format(good), found, _numbers)
    assert "前一章" not in text and facts["used"] == 1
    item = {"title": "紀要偏鷹", "links": {"https://example.com/minutes": "聯準會"}, "rows": [("發生什麼", "公布紀要"), (nc.LABEL, "沒有")]}
    rows = dict(nc.attach([item], {}, NOW)[0]["rows"])
    assert rows["發生什麼"].startswith("公布紀要。前情：12/") and rows["發生什麼"].endswith("3.4%。")
    assert dict(pc.attach([{**item, "links": {"https://example.com/other": "x"}}])[0]["rows"])["發生什麼"] == "公布紀要"
    for bad in ("多數官員認為 12 月再升息 2 碼可能適當，服務類通膨仍在 3.4%", "歷史上多數官員認為 12 月再升息 1 碼可能適當", "台積電法說會上調全年資本支出展望",
                "短"):
        text, facts = pc.settle(section.format(bad), found, _numbers)
        assert "前一章" not in text and facts["used"] == 0 and not pc.CHOSEN
    assert pc.settle(section.replace("H1｜{}", "都不是"), found, _numbers)[1]["used"] == 0


# ---------- 外審 PR #159 第一輪 ----------

def _clock(monkeypatch, rows, title, happened, now=NOW, **load):
    monkeypatch.setattr(news_memory, "load", load.get("load") or (lambda *a, **k: rows))
    item = {"title": title, "links": {}, "rows": [("發生什麼", happened), (nc.LABEL, "沒有")]}
    return dict(nc.attach([item], {"NEWS_ARCHIVE": "x", "MARKET_HISTORY": HISTORY, "LAST_TRADING_SESSION": "2026-12-30"}, now)[0]["rows"])[nc.LABEL]


FILLER = [_row(_at(10 + i, 9), f"第 {i} 家銀行公布房貸利率", "房貸利率調整與新青安") for i in range(15)]


def test_last_weeks_release_is_not_this_weeks_news(monkeypatch):
    rows = [_row(_at(23, 21, 31), "美國初領失業金人數降至 21 萬人", "勞動市場仍穩"), _row(_at(30, 21, 31), "美國初領失業金人數降至 19 萬人", "勞動市場仍穩"), *FILLER]
    assert "12/30 21:31" in _clock(monkeypatch, rows, "美國初領失業金人數降至 19 萬人", "勞動市場仍穩")
    assert "12/2" not in _clock(monkeypatch, rows[:1] + FILLER, "美國初領失業金人數降至 19 萬人", "勞動市場仍穩")
    # 五天內也可能有人回顧上一期:沒寫到這次的數字就不算
    look_back = _row(_at(28, 9), "美國初領失業金人數降至 21 萬人", "勞動市場仍穩")
    assert "12/30 21:31" in _clock(monkeypatch, [look_back, *rows], "美國初領失業金人數降至 19 萬人", "前一週是 21 萬人")
    assert _clock(monkeypatch, [look_back, *FILLER], "美國初領失業金人數降至 19 萬人", "勞動市場仍穩").startswith("無法判斷")
    # 上一期報導的前值剛好等於這次結果,也不算同一期
    same = _row(_at(28, 9), "美國初領失業金人數升至 21 萬人", "勞動市場仍穩，前值為 19 萬人")
    assert "12/30 21:31" in _clock(monkeypatch, [same, *rows], "美國初領失業金人數降至 19 萬人", "勞動市場仍穩")
    assert _clock(monkeypatch, [same, *FILLER], "美國初領失業金人數降至 19 萬人", "勞動市場仍穩").startswith("無法判斷")
    # 「上週」是統計期間,不是前值;續領人數相同也不能拿來代替
    old, new = (_row(when, f"美國上週初領失業金 {n} 萬人", "續領失業金 180 萬人") for when, n in ((_at(28, 9), 21), (_at(30, 21, 31), 19)))
    assert "12/30 21:31" in _clock(monkeypatch, [old, new, *FILLER], "美國上週初領失業金 19 萬人", "續領失業金 180 萬人")
    assert _clock(monkeypatch, [old, *FILLER], "美國上週初領失業金 19 萬人", "續領失業金 180 萬人").startswith("無法判斷")
    # 標題後半順帶提到的數字不是結果
    aside = _row(_at(28, 9), "美國初領失業金 21 萬人，前一週則為 19 萬人", "勞動市場仍穩")
    assert _clock(monkeypatch, [aside, *FILLER], "美國初領失業金 19 萬人", "勞動市場仍穩").startswith("無法判斷")
    # 只在內文提到、又有更早的報導:分不清是哪一期,不寫
    assert _clock(monkeypatch, rows, "勞動市場還撐得住", "美國初領失業金人數降至 19 萬人").startswith("無法判斷")


def test_a_company_without_the_base_day_is_left_out():
    gap = {**HISTORY, "NVDA": [r for r in HISTORY["NVDA"] if r[0] != "2026-12-29"]}
    said = nc.line(_at(30, 8), NOW, gap, "2026-12-30", "輝達改租不賣")
    assert "費半 -3.0%" in said and "輝達" not in said
    assert "輝達" in nc.line(_at(30, 8), NOW, HISTORY, "2026-12-30", "輝達改租不賣")
    hole = {**HISTORY, "SOX": [r for r in HISTORY["SOX"] if r[0] != "2026-12-29"]}
    assert "美股" not in nc.line(_at(30, 8), NOW, hole, "2026-12-30")          # 指數自己缺了前一天也不寫


def test_a_half_day_session_closes_at_one():
    noon = dt.datetime(2026, 11, 28, 3, 0, tzinfo=TPE)                       # 美東 11/27 14:00
    after, during = nc._sessions(["2026-11-27"], noon, noon + dt.timedelta(hours=4), True)
    assert (after, during) == ([], False)
    assert nc._sessions(["2026-11-25"], dt.datetime(2026, 11, 26, 3, 0, tzinfo=TPE), noon, True)[1] is True
    assert nc._fresh(["2026-11-27"], noon, True, "") and not nc._fresh(["2026-11-25"], noon, True, "")


def test_an_unreadable_older_day_is_reported_and_blocks_the_earliest_claim(monkeypatch, capsys):
    def load(bad):
        def _load(folder, as_of, days, on_unreadable=None):
            on_unreadable(folder / f"{bad}.json.gz", ValueError("壞掉"))
            return ROWS
        return _load
    happened = ITEM["rows"][0][1]
    assert _clock(monkeypatch, None, ITEM["title"], happened, load=load("2026-12-27")).startswith("無法判斷")
    assert "news-archive::消息時鐘讀不到 2026-12-27" in capsys.readouterr().err
    assert "12/29 05:20" in _clock(monkeypatch, None, ITEM["title"], happened, load=load("2026-12-30"))      # 後來的一天壞掉不影響「最早」
    pc.find("x", [("紀要偏鷹", NEWS)], NOW, lambda text, n: text[:n])
    assert "news-archive::前情讀不到" in capsys.readouterr().err


def test_signs_units_and_negations_must_match_the_source():
    source = "公司公布本季營收年增率為 -3.4%，毛利率 45%，資本支出 600 億美元，董事會未通過併購案，並調升全年展望 2 個百分點。"
    ok = lambda text: pc.true_to(text, source, _numbers)   # noqa: E731
    assert ok("公司公布本季營收年增率為 -3.4%，毛利率 45%") and ok("董事會未通過併購案，資本支出 600 億美元") and ok("公司調升全年展望 2 個百分點")
    for bad in ("公司公布本季營收年增率為 3.4%，毛利率 45%", "公司公布本季營收 3.4%，毛利率 45%", "公司公布本季資本支出 600 億元", "公司公布本季資本支出 600 萬美元",
                "董事會通過併購案，資本支出 600 億美元", "公司調降全年展望 2 個百分點", "公司調升全年展望 2%，毛利率 45%"):
        assert not ok(bad), bad


@pytest.mark.parametrize("unit", ["日圓", "日元", "美元", "億美元", "億元", "人民幣", "萬人", "%", "個百分點", "碼", "倍", "桶"])
def test_a_direction_is_checked_whatever_the_unit(unit):
    source = f"公司宣布每股股利調升 20 {unit}，董事會同意。"
    assert pc.true_to(f"公司宣布每股股利調升 20 {unit}", source, _numbers)
    assert not pc.true_to(f"公司宣布每股股利調降 20 {unit}", source, _numbers)


def test_the_main_result_skips_dates_previous_and_expected_values():
    for title in ("美國上週初領失業金 19 萬人，低於前一週的 21 萬人", "初領失業金由 21 萬人降至 19 萬人", "前一週則為 21 萬人，本週初領失業金 19 萬人",
                  "初領失業金 19 萬人，前一週則是 21 萬人，續領 180 萬人"):
        assert pc.result(title, "續領 180 萬人") == ("19", "萬"), title
    assert pc.result("美國 11 月 CPI 年增 3.7%，高於預期的 3.5%") == ("3.7", "%")
    assert pc.result("初領失業金公布", "前值 21 萬人，市場預期 20 萬人，本次 19 萬人，續領 180 萬人") == ("19", "萬")
    assert pc.result("初領失業金公布，前值 21 萬人", "續領 180 萬人") is None
    assert pc.result("12 月會議紀要公布", "2026 年最後一次會議") is None and pc.result(None, None) is None
