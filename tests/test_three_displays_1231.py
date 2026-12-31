"""今天要等的、影響路徑、財測上次對這次(2026-12-31 使用者看過樣張後同意)。"""
import datetime as dt
import json

import pytest

import ahead
import big_day
import deep_read
import guidance as g
import impact_path
import state_store

TPE = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime(2027, 1, 8, 6, 30, tzinfo=TPE)
DAY = NOW.date()


def _row(day, clock, title, impact="high"):
    return {"date": day, "time": clock, "title": title, "impact": impact}


# ── 今天要等的 ──
def test_only_timed_big_events_until_tomorrow_morning():
    rows = [_row(DAY, "05:00", "已經公布的"), _row(DAY, "13:30", "台積電 12 月營收"), _row(DAY, "16:00", "台灣消費者物價指數（CPI）"),
            _row(DAY, "16:00", "台灣進出口統計"), _row(DAY, "20:00", "小事", "medium"), {"date": DAY, "title": "台股休市"},
            _row(DAY + dt.timedelta(days=1), "05:00", "NVDA 財報"), _row(DAY + dt.timedelta(days=1), "07:00", "太晚的")]
    html = ahead.waiting(rows, NOW)
    assert "台灣消費者物價指數（CPI）、台灣進出口統計" in html and "明天 05:00" in html and "輝達 財報" in html.replace("輝達財報", "輝達 財報")
    assert not any(x in html for x in ("已經公布的", "小事", "休市", "太晚的"))
    assert ahead.waiting([_row(DAY, "20:00", "小事", "medium")], NOW) == "" and "<script>" not in ahead.waiting([_row(DAY, "20:00", "<script>")], NOW)


def test_the_confirmed_tsmc_call_has_a_time():
    today = dt.date(2027, 1, 14)
    rows = ahead.rows(today, [], [], {}, lambda d: "", ["2027-01-14"])
    assert "14:00" in ahead.waiting(rows, dt.datetime(2027, 1, 14, 6, 30, tzinfo=TPE))


# ── 影響路徑 ──
@pytest.mark.parametrize("title, first", [
    ("聯準會說還要再升，市場押注沒加碼", "利率"), ("晶片管制法案待生效，總統先點名台海風險", "晶片管制"), ("Gemini 程式碼被竊", "美國大型科技股"),
    ("稀土反制僅止警告", "稀土供應"), ("博通 AI 晶片營收增 245%", "博通的客製化晶片"), ("日本央行升息", "日圓與日本利率"),
    ("新碼頭對毛利率的貢獻還看不出來", ""), ("國巨（2327）漲價", ""), ("伊朗通膨飆破 80%", ""), ("加拿大央行連兩次升息", ""),
    ("玉山金評估央行年底升息半碼", ""), ("歐盟擬收緊電池廢料出口管制", ""), ("川普簽署無煙煤關稅", ""), ("美軍空襲古巴並斷交", ""), ("AI 債務保險創高", "")])
def test_paths_come_from_the_title_only(title, first):
    assert (impact_path.of(title) or ("",))[0] == first


def test_the_path_sits_under_the_title():
    html = deep_read.render([{"title": "聯準會說還要再升", "line": "", "rows": [("發生什麼", "內容")], "links": {}, "grade": "", "card": "<i>表</i>"}], lambda u: "")
    assert html.index("聯準會說還要再升") < html.index("影響路徑") < html.index("<i>表</i>") < html.index("發生什麼")


# ── 財測上次對這次 ──
AFTER = dt.datetime(2027, 2, 18, 6, 20, tzinfo=TPE)
NEWS = {"N1": {"title": "輝達財報", "fulltext": "輝達預計第一季營收為 1,450 億美元，上下 2%。毛利率預估由前季的 71% 至 72% 上調至 73% 到 74%。市場預期 1,400 億美元。"},
        "N2": {"title": "Nvidia outlook", "fulltext": "NVIDIA expects revenue of $145.0 billion, plus or minus 2%. Analysts expected $140 billion in revenue guidance."}}


def _quotes(tmp_path, due="2027-02-18T05:00+08:00", said=()):
    path = tmp_path / "guidance_ledger.json"
    path.write_text(json.dumps({"due": {"NVDA": due}, "said": list(said)}), encoding="utf-8")
    return path, {"GUIDANCE": g.load(path, {}, AFTER)}


def test_the_prompt_asks_only_right_after_a_report(tmp_path):
    _, quotes = _quotes(tmp_path)
    said = g.rule(quotes["GUIDANCE"])
    assert "輝達（下一季營收、下一季毛利率）" in said and "1,300" not in said and "1300" not in said
    _, later = _quotes(tmp_path, "2027-02-10T05:00+08:00")
    _, soon = _quotes(tmp_path, "2027-02-19T05:00+08:00")
    assert g.rule(later["GUIDANCE"]) == g.rule(soon["GUIDANCE"]) == g.rule(None) == ""


@pytest.mark.parametrize("line, kept", [
    ("- 財測｜輝達｜下一季營收｜1,450 億美元（±2%）｜[鉅亨網][N1]", True), ("- 財測｜輝達｜下一季營收｜1,450 億美元｜[CNBC][N2]", True),
    ("- 財測｜輝達｜下一季毛利率｜73～74%｜[鉅亨網][N1]", True),
    ("- 財測｜輝達｜下一季毛利率｜71～72%｜[鉅亨網][N1]", False),      # 上次的
    ("- 財測｜輝達｜下一季營收｜1,400 億美元｜[鉅亨網][N1]", False),   # 市場預期
    ("- 財測｜輝達｜下一季營收｜1,400 億美元｜[CNBC][N2]", False),
    ("- 財測｜輝達｜下一季營收｜145 億美元｜[CNBC][N2]", False),       # 單位錯
    ("- 財測｜輝達｜資本支出｜1,450 億美元｜[鉅亨網][N1]", False),     # 沒有這個項目
    ("- 財測｜超微｜下一季營收｜1,450 億美元｜[鉅亨網][N1]", False),   # 別家公司
    ("- 財測｜輝達｜下一季營收｜1,450 億美元", False)])
def test_numbers_must_be_the_companys_own_and_new(line, kept):
    assert (g.verify(f"前\n{line}\n後", NEWS.get) == f"前\n{line}\n後") is kept


def test_a_yearly_item_needs_its_year():
    news = {"N1": {"title": "Meta 財報", "fulltext": "Meta 預計 2027 年資本支出介於 1,700 億至 1,900 億美元。"}}
    line = "- 財測｜Meta｜{}資本支出｜1,700～1,900 億美元｜[鉅亨網][N1]"
    assert g.verify(line.format("2027 年"), news.get) and not g.verify(line.format(""), news.get) and not g.verify(line.format("2028 年"), news.get)


def test_the_card_compares_and_is_saved_once(tmp_path):
    path, quotes = _quotes(tmp_path)
    text = "段落\n- 財測｜輝達｜下一季營收｜1,450 億美元｜[鉅亨網](https://a.b)\n- 財測｜輝達｜下一季毛利率｜71～72%｜[鉅亨網](https://a.b)"
    assert g.take(text, quotes) == "段落" and len(quotes["GUIDANCE"]["new"]) == 2
    items = [{"title": "別的事", "line": "", "rows": [], "links": {}, "grade": ""}, {"title": "輝達財報優於預期", "card": "<i>原本的表</i>"}]
    out = g.attach(items, quotes["GUIDANCE"])
    card = out[1]["card"]
    assert card.startswith("<i>原本的表</i>") and "比上次高" in card and "1,300 億" in card and "沒變的：下一季毛利率（71～72%）" in card and "card" not in items[0]
    assert g.attach(items[:1], quotes["GUIDANCE"])[-1]["title"].startswith("輝達：")
    written = {}
    entry = {"guidance": json.loads(json.dumps(g.note(quotes)["guidance"]))}
    g.save(path, entry, lambda p, t: written.update(json.loads(t)))
    assert len(written["said"]) == 2 and written["said"][0]["date"] == "2027-02-18"
    path.write_text(json.dumps(written), encoding="utf-8")
    again = {"GUIDANCE": g.load(path, {}, AFTER + dt.timedelta(days=1))}
    g.take(text, again)
    assert again["GUIDANCE"]["new"] == [] and g.attach(items, again["GUIDANCE"]) is items            # 隔天不重複出現
    g.save(path, entry, lambda p, t: pytest.fail("沒有新東西不該寫檔"))


def test_verdicts():
    def row(item, low, high, **more):
        return {"company": "META", "item": item, "low": low, "high": high} | more
    old = row("資本支出", 1300, 1450)
    assert g.verdict(old, row("資本支出", 1350, 1450)) == "下限提高" and g.verdict(old, row("資本支出", 1300, 1400)) == "上限降低"
    assert g.verdict(old, row("資本支出", 1400, 1500)) == "調高" and g.verdict(old, old) == "沒變" and g.verdict(old, row("資本支出", 1350, 1400)) == "區間縮小"
    assert g.verdict(old, row("資本支出", 1700, 1900), 2026) == "比 2026 年高" and g.verdict(old, row("資本支出", 900, 1000, basis=True)) == "口徑改了，不能直接比"
    assert g.verdict(row("下一季營收", 700, 720), row("下一季營收", 650, 680)) == "比上次低"
    assert g.verdict(row("下一季海外廠稀釋毛利率", 2, 3), row("下一季海外廠稀釋毛利率", 2, 2)) == "減輕"


def test_wrong_units_and_unreadable_state_do_no_harm(tmp_path):
    path, quotes = _quotes(tmp_path)
    assert g.take("- 財測｜輝達｜下一季營收｜145 億美元｜x", quotes) == "" and quotes["GUIDANCE"]["new"] == []
    path.write_text("{壞掉", encoding="utf-8")
    assert g.load(path, {}, AFTER)["today"] == {}
    with pytest.raises(state_store.StateCorrupt):
        g.save(path, {"guidance": {"due": {}, "new": []}}, lambda p, t: pytest.fail("壞檔不可覆寫"))
    assert g.take("- 財測｜輝達｜下一季營收｜145 億美元｜x\n留下", {}) == "留下" and g.rule({}) == ""


def test_report_times_come_from_the_calendar_and_survive_the_next_one(tmp_path):
    calendar = [{"date": dt.date(2027, 5, 20), "time": "05:00", "title": "NVDA 財報"}, {"date": dt.date(2027, 2, 24), "time": "盤後(美東)", "title": "AMD 財報"},
                {"date": dt.date(2027, 2, 24), "time": "05:00", "title": "QCOM 財報"}, {"title": "壞的"}, None]
    path, _ = _quotes(tmp_path)
    known = g.load(path, {"EVENT_CALENDAR": calendar}, AFTER, {"2027-04-15", "2027-01-14"})
    assert known["due"] == {"NVDA": "2027-02-18T05:00+08:00", "AMD": "2027-02-25T06:00+08:00", "TSM": "2027-04-15T14:00+08:00"}
    assert g.load(path, {"EVENT_CALENDAR": calendar}, AFTER + dt.timedelta(days=5))["due"]["NVDA"] == "2027-05-20T05:00+08:00"


def test_the_seed_is_well_formed():
    assert all(item in g.COMPANIES[c][2] and low <= high and bool(year) != item.startswith("下一季") for c, item, year, low, high, _ in g.SEED)
    assert len({row[:3] for row in g.SEED}) == len(g.SEED)
    assert big_day.take("- 財測｜輝達｜下一季營收｜1,450 億美元｜x")[1] == []       # 和「法說」那一行互不混淆


def test_several_companies_share_one_table_with_company_rows():
    def new(company, item, year, low, high):
        return {"company": company, "item": item, "year": year, "low": low, "high": high, "date": "2027-01-28"}
    said = [dict(zip(g._KEYS, row)) for row in g.SEED]
    title, html = g.card({"said": said, "new": [new("MSFT", "資本支出", 2026, 1700, 1700), new("META", "資本支出", 2027, 1800, 2000), new("META", "下一季營收", 0, 640, 670)]})
    assert title == "Meta、微軟：這次和上次的說法差在哪" and html.count("<td colspan=3") == 1 and html.count("<table") == 1
    assert "比 2026 年高" in html and ">2026 年</div>" in html and "沒變的：微軟 2026 年資本支出（1,700 億）" in html


def test_the_call_page_does_not_repeat_the_table():
    said = [dict(zip(g._KEYS, row)) for row in g.SEED]
    new = [{"company": "TSM", "item": "資本支出", "year": 2027, "low": 700, "high": 740, "date": "2027-01-14"}]
    lines = [("全年資本支出", "700～740 億美元"), ("全年美元營收成長", "約 30%"), ("海外擴廠", "亞利桑那第三座")]
    assert g.others(lines, {"said": said, "new": new}) == lines[1:]
    assert g.others(lines, {"said": said, "new": new + [new[0] | {"item": "美元營收成長", "low": 30, "high": 30}]}) == lines[2:]
    assert g.others(lines, {}) == lines and g.others(None, None) == []


@pytest.mark.parametrize("article, year, kept", [
    ("Meta 預計明年資本支出 1,700 億美元。", 2027, True), ("Meta 預計明年資本支出 1,700 億美元。", 2028, False), ("Meta 預計今年資本支出 1,700 億美元。", 2027, False),
    ("Meta 2026 年資本支出預計 1,700 億美元。2027 年還沒說。", 2027, False), ("Meta 公布財報，微軟預計 2027 年資本支出 1,700 億美元。", 2027, False),
    ("微軟之後，Meta 預計 2027 年資本支出 1,700 億美元。", 2027, True)])
def test_the_year_and_the_company_must_match(article, year, kept):
    line = f"- 財測｜Meta｜{year} 年資本支出｜1,700 億美元｜[鉅亨網][N1]"
    assert bool(g.verify(line, {"N1": {"title": "科技股財報", "fulltext": article}}.get, 2026)) is kept
    assert not g.verify(line, {"N1": {"title": "微軟財報", "fulltext": article}}.get, 2026)


def test_a_broken_row_never_reaches_the_mail():
    assert g.verify("前\n- 財測｜輝達｜1,450 億\n後", NEWS.get) == "前\n後" and g.take("前\n財測｜輝達\n後", {}) == "前\n後"


def test_another_company_reporting_on_the_same_day_stays():
    day = dt.date(2027, 1, 14)
    dated = [{"date": day, "title": "台積電（2330）法說會公布展望"}, {"date": day, "title": "大立光法說會"}]
    assert [r["title"] for r in ahead.rows(day, [], dated, {}, lambda d: "", ["2027-01-14"]) if r["date"] == day] == ["大立光法說會", "台積電法說會"]


@pytest.mark.parametrize("state", [{"due": {"NVDA": "不是時間"}}, {"due": []}, {"said": [{"company": "NVDA"}]}, {"said": ["壞的"]}, {"said": [{"company": "NVDA", "item": "下一季營收", "year": 0, "low": "1", "high": 2, "date": "2027-02-18"}]}])
def test_odd_state_costs_only_the_table(tmp_path, capsys, state):
    path = tmp_path / "guidance_ledger.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    quotes = {"GUIDANCE": g.load(path, {}, AFTER)}
    if quotes["GUIDANCE"]:
        assert quotes["GUIDANCE"]["today"] == {}                       # 空清單等於還沒有紀錄
        return
    assert "guidance_load_failed" in capsys.readouterr().out
    assert g.rule(quotes["GUIDANCE"]) == "" and g.take("- 財測｜輝達｜下一季營收｜1,450 億美元｜x\n留下", quotes) == "留下"
    assert g.note(quotes) == {} and g.save(path, g.note(quotes), lambda p, t: pytest.fail("不可覆寫")) == "沒有要記的"


@pytest.mark.parametrize("item, article, kept", [
    # 誰說的
    ("下一季營收｜1,450 億美元", "市場預期輝達 2027 年第一季營收達 1,450 億美元。", False),
    ("下一季營收｜1,450 億美元", "分析師表示，輝達 2027 年第一季營收預計將達 1,450 億美元。", False),      # 分不出是誰說的就不收
    ("下一季營收｜1,450 億美元", "分析師表示，輝達 2027 年第一季營收將達 1,450 億美元。", False),
    ("下一季營收｜1,450 億美元", "分析師表示，輝達第一季營收預計達 1,450 億美元。", False),
    ("下一季營收｜1,450 億美元", "根據 LSEG，輝達預計第一季營收 1,450 億美元。", False),
    ("下一季營收｜1,450 億美元", "市場預期 1,400 億美元，輝達第一季營收預計達 1,450 億美元。", False),
    ("下一季營收｜1,450 億美元", "輝達上季營收優於市場預期，預計第一季營收 1,450 億美元。", True),
    ("下一季營收｜1,450 億美元", "高盛預估輝達第一季營收 1,450 億美元。", False),
    ("下一季營收｜1,450 億美元", "Analysts surveyed by LSEG expect Nvidia fiscal 2028 first-quarter revenue of $145 billion.", False),
    ("下一季營收｜1,450 億美元", "市場原本預期 1,400 億美元，輝達預計 2027 年第一季營收達 1,450 億美元。", True),
    ("下一季營收｜1,450 億美元", "輝達預計第一季營收 1,450 億美元，優於市場預期的 1,400 億美元。", True),
    ("下一季營收｜1,400 億美元", "輝達預計第一季營收 1,450 億美元，優於市場預期的 1,400 億美元。", False),
    ("下一季營收｜1,300 億美元", "輝達第四季營收為 1,300 億美元，預計第一季營收 1,450 億美元。", False),    # 已經做到的
    ("下一季毛利率｜71～72%", "| 項目 | 輝達 | 美光 | 下季毛利率財測 | 71-72% | 約87% |", False), ("下一季毛利率｜87%", "| 項目 | 輝達 | 美光 | 下季毛利率財測 | 71-72% | 約87% |", False),
    ("下一季營收｜1,400 億美元", "輝達營收勝過市場預期的 1,400 億美元。", False), ("下一季營收｜1,400 億美元", "輝達營收勝過市場預期，達 1,400 億美元。", False),
    ("下一季營收｜1,158 億美元", "輝達營收 1,158 億美元優於市場預期。", False), ("下一季營收｜1,158 億美元", "輝達第三季營收 1,158 億美元優於預期，下季財測 1,300 億美元。", False),
    ("下一季營收｜1,158 億美元", "Nvidia revenue of $115.8 billion beat analysts' expectations.", False),
    ("下一季營收｜1,158 億美元", "Nvidia posted revenue of $115.8 billion, topping Wall Street estimates.", False),
    ("下一季營收｜1,300 億美元", "輝達第四季營收估1300億美元優於預期。", True),
    ("下一季營收｜1,158 億美元", "輝達財報出爐！營收 1,158 億美元年增 103%、Q4 財測上看 1,300 億美元。", False),
    ("下一季營收｜1,450 億美元", "法人看好輝達成長，獲利創高；初步指引上看營收 1,450 億美元。", False),
    ("下一季營收｜1,450 億美元", "Revenue of $145 billion is expected by Nvidia next quarter.", True),
    # 哪個指標、什麼單位
    ("下一季毛利率｜73%", "Nvidia expects a gross margin of 71%, with 73% revenue growth.", False), ("下一季毛利率｜71%", "Nvidia expects a gross margin of 71%, with 73% revenue growth.", True),
    ("下一季毛利率｜73%", "Nvidia expects a gross margin of 71% and 73% year-over-year revenue growth.", False),
    ("下一季毛利率｜73%", "輝達預計毛利率 71%，年增 73%。", False), ("下一季毛利率｜73%", "輝達預計毛利率 71% 年增 73%。", False), ("下一季毛利率｜73%", "毛利率方面，輝達預計下一季約 73%。", True),
    ("下一季毛利率｜73%", "輝達預計下一季營收成長 73%，毛利率為 71%。", False), ("下一季毛利率｜71%", "輝達預計下一季營收成長 73%，毛利率為 71%。", True),
    ("下一季毛利率｜73%", "輝達預計下一季毛利率提高 73 個百分點。", False), ("下一季毛利率｜73%", "輝達預計下一季毛利率約 73 億美元。", False),
    ("下一季毛利率｜71～73%", "輝達預計下一季毛利率由 71% 升至 73%。", False), ("下一季毛利率｜71～73%", "輝達預計下一季毛利率介於 71% 至 73%。", True),
    ("下一季營收｜1,450 億美元", "輝達預計下一季資料中心營收 1,450 億美元。", False), ("下一季營收｜1,450 億美元", "輝達預計 AI 需求帶動營收達 1,450 億美元。", True),
    ("下一季營收｜1,450 億美元", "Nvidia expects $145 billion in revenue and a gross margin of 73%.", True),
    ("下一季毛利率｜73%", "Nvidia expects $145 billion in revenue and a gross margin of 73%.", True)])
def test_a_figure_is_bound_to_speaker_metric_and_unit(item, article, kept):
    assert bool(g.verify(f"- 財測｜輝達｜{item}｜[鉅亨網][N1]", {"N1": {"title": "輝達財報", "fulltext": article}}.get, 2027)) is kept


@pytest.mark.parametrize("company, item, article, kept", [
    ("Alphabet", "2027 年資本支出｜2,050 億美元", "Alphabet 預計今年資本支出達 2,050 億美元。", True),      # 2050 不是年份
    ("Alphabet", "2027 年資本支出｜2,050 億美元", "Alphabet 預計 2026 年資本支出達 2,050 億美元。", False),
    ("Alphabet", "2027 年資本支出｜2,020～2,050 億美元", "Alphabet 預計今年資本支出 2,020 至 2,050 億美元。", True),
    ("Alphabet", "2027 年資本支出｜2,050 億美元", "Alphabet expects 2027 capital expenditures of $205 billion.", True),
    ("Alphabet", "2026 年資本支出｜2,200 億美元", "Alphabet 預計 2026 年資本支出 2,050 億美元，2027 年資本支出 2,200 億美元。", False),
    ("博通", "下一季 AI 營收｜387 億美元", "博通預計 AI 需求帶動下一季營收達 387 億美元。", False),
    ("博通", "下一季 AI 營收｜260 億美元", "博通預計下一季 AI 半導體營收 260 億美元。", True), ("博通", "下一季營收｜260 億美元", "博通預計下一季 AI 半導體營收 260 億美元。", False),
    ("微軟", "下一季 Azure 成長｜49～50%", "微軟預計下一季 Azure 營收成長 49% 至 50%。", True), ("微軟", "下一季 Azure 成長｜49%", "微軟預計 Azure 占比 49%。", False),
    ("台積電", "2027 年美元營收成長｜30%", "台積電預計 2027 年美元營收成長 30%。", True), ("台積電", "2027 年美元營收成長｜30%", "台積電預計 2027 年第二季營收季增 30%。", False),
    ("台積電", "下一季海外廠稀釋毛利率｜2 個百分點", "台積電預計海外廠下一季稀釋毛利率約 2%。", True)])
def test_years_segments_and_growth_are_told_apart(company, item, article, kept):
    assert bool(g.verify(f"- 財測｜{company}｜{item}｜[鉅亨網][N1]", {"N1": {"title": "財報", "fulltext": article}}.get, 2027)) is kept


@pytest.mark.parametrize("line", ["-財測｜輝達｜下一季營收｜1,450 億美元", "－ **財測**：｜輝達｜下一季營收", "1. 財測｜輝達", "｜財測｜輝達｜x｜y｜", "> - 財測 | 輝達"])
def test_any_malformed_row_is_removed(line):
    assert g.verify(f"前\n{line}\n後", NEWS.get) == "前\n後" == g.take(f"前\n{line}\n後", {})


def test_an_outside_forecast_article_needs_the_companys_own_words():
    line = "- 財測｜台積電｜2027 年資本支出｜800～850 億美元｜[TVBS][N1]"
    read = lambda title, text: bool(g.verify(line, {"N1": {"title": title, "fulltext": text}}.get, 2027))  # noqa: E731
    assert not read("台積電法說登場！外資：資本支出不變", "2027 年資本支出指引來到 800 至 850 億美元。")
    assert read("台積電法說登場！外資：資本支出不變", "台積電預計 2027 年資本支出 800 至 850 億美元。")
    assert read("台積電財測優於市場預期", "2027 年資本支出指引來到 800 至 850 億美元。")
    # 標題的「財測」不能替內文已經做到的數字背書
    got = {"title": "輝達下季財測 1,300 億美元", "summary": "輝達第三季營收 1,158 億美元，年增 103%"}
    assert not g.verify("- 財測｜輝達｜下一季營收｜1,158 億美元｜[x][N1]", {"N1": got}.get, 2027)


_NEXT, _PAST = "輝達預計下一季營收達 1,450 億美元", "第三季營收為 1,158 億美元"
_MIXED = [a + sep + b + "。" for sep in ("；", "，", "、", " ", "，而", "，並公布", "。", "；公司") for a, b in ((_NEXT, _PAST), ("輝達" + _PAST, _NEXT))]
_MIXED += [_NEXT + "，" + past + "。" for past in ("本季營收 1,158 億美元", "營收 1,158 億美元創新高", "Q3 營收 1,158 億美元，年增 103%", "高於第三季的 1,158 億美元")]
_MIXED += [a + sep + b + "." for sep in ("; ", ", ", ", while ", " and ", ". ", " after ")
           for a, b in (("Nvidia expects revenue of $145 billion", "third-quarter revenue was $115.8 billion"),
                        ("Nvidia said third-quarter revenue was $115.8 billion", "it expects first-quarter revenue of $145 billion"))]


@pytest.mark.parametrize("article", _MIXED)
def test_reported_results_beside_an_outlook_are_never_taken_as_the_outlook(article):
    read = lambda figure: bool(g.verify(f"- 財測｜輝達｜下一季營收｜{figure} 億美元｜[x][N1]", {"N1": {"title": "輝達財報", "fulltext": article}}.get, 2027))  # noqa: E731
    assert not read("1,158") and read("1,450")


@pytest.mark.parametrize("source", ["市場預期", "分析師預估", "高盛預期", "LSEG 彙整的市場共識預估", "法人看好", "華爾街預期"])
@pytest.mark.parametrize("article", ["輝達預計下一季營收 1,450 億美元，{0}為 1,400 億美元。", "輝達預計下一季營收 1,450 億美元；{0} 1,400 億美元。", "{0}輝達下一季營收 1,400 億美元，輝達預計營收 1,450 億美元。",
                                     "{0}下一季營收 1,400 億美元；輝達預計下一季營收 1,450 億美元。", "輝達預計下一季營收 1,450 億美元，優於{0}的 1,400 億美元。"])
def test_outside_estimates_beside_the_outlook_are_never_taken(source, article):
    read = lambda figure: bool(g.verify(f"- 財測｜輝達｜下一季營收｜{figure} 億美元｜[x][N1]", {"N1": {"title": "輝達財報", "fulltext": article.format(source)}}.get, 2027))  # noqa: E731
    assert not read("1,400") and read("1,450")


_PRAISE = ["財測亮眼", "Q4 財測亮眼", "下季財測優於預期", "展望樂觀", "第四季展望強勁", "公司預計成長強勁", "指引上修", "給出強勁財測", "公布財測", "發布下一季指引"]


@pytest.mark.parametrize("praise", _PRAISE)
@pytest.mark.parametrize("sep", [" ", "，", "、", "；", "！", "，而"])
def test_a_figure_beside_a_bare_mention_of_guidance_is_not_the_guidance(praise, sep):
    for past in ("Q3 營收 1,158 億美元", "營收 1,158 億美元", "第三季營收達 1,158 億美元"):
        for article in (f"輝達 {past}{sep}{praise}", f"輝達{praise}{sep}{past}"):
            assert not g.verify("- 財測｜輝達｜下一季營收｜1,158 億美元｜[x][N1]", {"N1": {"title": article, "fulltext": article + "。"}}.get, 2027), article


@pytest.mark.parametrize("article", [
    "Nvidia posts $115.8 billion in revenue and strong Q4 outlook.", "Nvidia outlook impresses as third-quarter revenue hits $115.8 billion.",
    "Nvidia's strong guidance lifts shares, revenue $115.8 billion.", "Nvidia revenue of $115.8 billion, fourth-quarter forecast tops estimates."])
def test_english_mentions_of_guidance_do_not_vouch_for_results(article):
    assert not g.verify("- 財測｜輝達｜下一季營收｜1,158 億美元｜[x][N1]", {"N1": {"title": "Nvidia", "fulltext": article}}.get, 2027)


@pytest.mark.parametrize("article", [
    "輝達公布財測，下一季營收為 1,450 億美元。", "輝達給出強勁財測，下季營收 1,450 億美元。", "Nvidia issued guidance, next quarter revenue of $145 billion.",
    "輝達預計毛利率 73%，下一季營收 1,450 億美元。", "輝達財測下一季營收 1,450 億美元。",
    "輝達預估，下一季營收 1,450 億美元。", "輝達展望第一季，營收約 1,450 億美元。", "輝達第一季財測：營收 1,450 億美元。", "輝達給出 1,450 億美元的營收財測。",
    "輝達第三季營收 1,158 億美元，下季營收財測 1,450 億美元。", "輝達預計第一季毛利率 73%，營收 1,450 億美元。", "輝達下一季營收估 1,450 億美元。",
    "Nvidia forecast first-quarter revenue of $145 billion.", "Nvidia said $145 billion in revenue is expected next quarter."])
def test_common_ways_of_giving_guidance_are_recognised(article):
    assert g.verify("- 財測｜輝達｜下一季營收｜1,450 億美元｜[x][N1]", {"N1": {"title": "輝達財報", "fulltext": article}}.get, 2027)


@pytest.mark.parametrize("denied", ["未提供財測", "沒有公布財測", "不再發布財測", "拒絕給出財測", "撤回先前發布的財測", "尚未公布下一季指引", "並未預估", "暫停提供展望", "曾預計"])
@pytest.mark.parametrize("rest", ["，下季營收可望達 1,450 億美元", "，下一季營收為 1,450 億美元", "下一季營收 1,450 億美元", "：下季營收將達 1,450 億美元"])
def test_guidance_the_company_did_not_give_is_never_recorded(denied, rest):
    assert not g.verify("- 財測｜輝達｜下一季營收｜1,450 億美元｜[x][N1]", {"N1": {"title": "輝達財報", "fulltext": f"輝達{denied}{rest}。"}}.get, 2027)


@pytest.mark.parametrize("article", ["Nvidia did not provide guidance, next quarter revenue will be $145 billion.", "Nvidia declined to forecast revenue of $145 billion.",
                                     "Nvidia withdrew its guidance, next quarter revenue may be $145 billion."])
def test_english_denials_are_never_recorded(article):
    assert not g.verify("- 財測｜輝達｜下一季營收｜1,450 億美元｜[x][N1]", {"N1": {"title": "Nvidia", "fulltext": article}}.get, 2027)


@pytest.mark.parametrize("article", ["不過輝達預計下一季營收 1,450 億美元。", "未來展望方面，輝達預計下一季營收 1,450 億美元。", "輝達未受影響，預計下一季營收 1,450 億美元。"])
def test_harmless_negatives_do_not_hide_the_guidance(article):
    assert g.verify("- 財測｜輝達｜下一季營收｜1,450 億美元｜[x][N1]", {"N1": {"title": "輝達財報", "fulltext": article}}.get, 2027)


@pytest.mark.parametrize("when", ["Q4 ", "4Q ", "第4季", "第 4 季", "2027 年", "2027 年第1季", "FY2028 ", "FY28 ", "1 月 14 日說明的", ""])
@pytest.mark.parametrize("form", ["輝達撤回 {0}營收 1,450 億美元的財測。", "輝達否認 {0}營收預計達 1,450 億美元。", "輝達優於市場對 {0}營收預期的 1,450 億美元。", "市場對輝達 {0}營收預期為 1,450 億美元。",
                                  "分析師對 {0}營收的預估是 1,450 億美元，輝達股價上漲。", "輝達先前對 {0}營收預估 1,450 億美元。"])
def test_period_codes_never_hide_who_said_it(form, when):
    article = form.format(when)
    assert not g.verify("- 財測｜輝達｜下一季營收｜1,450 億美元｜[x][N1]", {"N1": {"title": "輝達財報", "fulltext": article}}.get, 2027), article


@pytest.mark.parametrize("when", ["Q1 ", "1Q ", "第1季", "第 1 季", "第 1 季 ", "第 一 季", "2027 年第一季", "2027 年第 1 季", "2027 年 第 1 季", "2027 會計年度 第 1 季", "FY2028 第一季", "FY2028 第 1 季", "FY2028 Q1 ", "下一季"])
def test_period_codes_do_not_hide_the_guidance(when):
    for form in ("輝達預計 {0}營收 1,450 億美元。", "輝達 {0}營收財測 1,450 億美元。", "輝達展望{0}，營收約 1,450 億美元。", "輝達給出 {0}營收 1,450 億美元的財測。"):
        assert g.verify("- 財測｜輝達｜下一季營收｜1,450 億美元｜[x][N1]", {"N1": {"title": "輝達財報", "fulltext": form.format(when)}}.get, 2027), form.format(when)


@pytest.mark.parametrize("title", ["輝達展望第四季", "輝達財測", "輝達預計", "輝達預估 2027 年", "輝達展望第 4 季", "輝達給出下一季指引", "輝達展望 2027 會計年度"])
@pytest.mark.parametrize("told", ["第三季營收為 1,158 億美元", "第 3 季營收 1,158 億美元", "營收 1,158 億美元，年增 103%", "年度營收 1,158 億美元", "2026 年營收 1,158 億美元"])
def test_the_title_never_vouches_for_a_figure_in_the_body(title, told):
    for field in ("summary", "excerpt", "fulltext"):
        assert not g.verify("- 財測｜輝達｜下一季營收｜1,158 億美元｜[x][N1]", {"N1": {"title": title, field: told + "。"}}.get, 2027)
    assert not g.verify("- 財測｜輝達｜下一季營收｜1,158 億美元｜[x][N1]", {"N1": {"title": "輝達展望第四季 第三季營收 1,158 億美元"}}.get, 2027)


@pytest.mark.parametrize("article", ["輝達預計第一季（Q1）營收為 1,450 億美元。", "輝達預計 Q1（第 1 季）營收為 1,450 億美元。", "輝達預計本季（第一季）營收為 1,450 億美元。",
                                     "輝達預計第一季(FY2028 Q1)營收為 1,450 億美元。", "Nvidia expects first-quarter (Q1) revenue of $145 billion."])
def test_one_quarter_written_twice_is_still_one_quarter(article):
    assert g.verify("- 財測｜輝達｜下一季營收｜1,450 億美元｜[x][N1]", {"N1": {"title": "輝達財報", "fulltext": article}}.get, 2027)
    assert not g.verify("- 財測｜輝達｜下一季營收｜1,158 億美元｜[x][N1]", {"N1": {"title": "輝達展望第四季（Q4） Q3 營收 1,158 億美元"}}.get, 2027)


_NAMES = ["第四季", "Q4 ", "4Q ", "下一季", "2027 年第一季", "第四季（Q4）", "明年"]
_DONE = ["本季", "當季", "該季", "第三季", "Q3 ", "3Q ", "本季（第三季）", "第三季（Q3）", "第 3 季"]


@pytest.mark.parametrize("ahead", _NAMES)
@pytest.mark.parametrize("done", _DONE)
def test_a_result_after_a_named_outlook_period_is_not_the_outlook(ahead, done):
    for lead in ("輝達展望", "輝達預估", "輝達看好並預計"):
        for sep in ("，", "、", "；", "：", " ", "")[:4 if ahead == "明年" else 6]:      # 「預計明年第三季」是同一期
            article = f"{lead}{ahead}{sep}{done}營收為 1,158 億美元。"
            assert not g.verify("- 財測｜輝達｜下一季營收｜1,158 億美元｜[x][N1]", {"N1": {"title": "輝達財報", "fulltext": article}}.get, 2027), article


def _kept(company, item, article, title="財報"):
    return bool(g.verify(f"- 財測｜{company}｜{item}｜[x][N1]", {"N1": {"title": title, "fulltext": article}}.get, 2027))


@pytest.mark.parametrize("period", ["2027 年第一季", "2027 年 Q1 ", "第 1 季", "下一季", "本季", "2027 年上半年", "1 月", "2027 年下半年"])
def test_part_of_a_year_is_not_the_whole_year(period):
    assert not _kept("台積電", "2027 年美元營收成長｜30%", f"台積電預計 {period}美元營收年增 30%。")
    assert not _kept("台積電", "2027 年資本支出｜700 億美元", f"台積電預計 2027 年資本支出，{period}為 700 億美元。")
    assert not _kept("台積電", "2027 年資本支出｜700 億美元", f"台積電預計 {period}資本支出 700 億美元。")


@pytest.mark.parametrize("article", ["台積電預計 2027 年美元營收成長 30%。", "台積電在第四季法說會預計 2027 年美元營收成長 30%。", "台積電預計第一季毛利率 60%，全年美元營收成長 30%。",
                                     "台積電 1 月 14 日法說會預計 2027 年全年美元營收年增 30%。", "TSMC expects 2027 revenue to grow 30% in US dollar terms."])
def test_the_whole_year_is_still_recognised(article):
    assert _kept("台積電", "2027 年美元營收成長｜30%", article)


def test_english_quarters_are_not_the_whole_year():
    for article in ("TSMC expects first quarter of 2027 revenue to grow 30%.", "TSMC expects first-quarter 2027 revenue to grow 30%.", "TSMC expects 2027 revenue to grow 30% in the first quarter."):
        assert not _kept("台積電", "2027 年美元營收成長｜30%", article), article


@pytest.mark.parametrize("article", [
    "Nvidia is expected to report revenue of $145 billion according to analysts.", "Nvidia revenue is forecast at $145 billion, according to LSEG data.",
    "Nvidia forecast revenue of $145 billion, based on analyst estimates.", "輝達下一季營收預估為 1,450 億美元，為市場共識。", "輝達下一季營收預估 1,450 億美元（據 LSEG）。",
    "輝達下一季營收預估 1,450 億美元，根據高盛報告。", "輝達預計下一季營收 1,450 億美元，分析師指出。"])
def test_a_source_named_after_the_figure_counts(article):
    assert not _kept("輝達", "下一季營收｜1,450 億美元", article)


@pytest.mark.parametrize("article", ["輝達預計下一季營收 1,450 億美元，優於市場預期。", "輝達預計下一季營收 1,450 億美元，市場預期 1,400 億美元。", "輝達預計下一季營收 1,450 億美元，高於 LSEG 彙整的分析師平均預估 1,400 億美元。",
                                     "Nvidia expects revenue of $145 billion, above analysts' estimates.", "Nvidia expects revenue of $145 billion, versus the $140 billion analysts expected."])
def test_a_comparison_after_the_figure_is_fine(article):
    assert _kept("輝達", "下一季營收｜1,450 億美元", article)


@pytest.mark.parametrize("article", ["輝達預計下一季毛利率介於 71% 至 73%。", "輝達預計下一季毛利率 71～73%。", "輝達預計下一季毛利率 71%-73%。", "輝達預計下一季毛利率 71 到 73%。",
                                     "Nvidia expects gross margin between 71% and 73%.", "Nvidia expects gross margin of 71% to 73%."])
def test_one_end_of_a_range_is_not_a_point(article):
    assert not _kept("輝達", "下一季毛利率｜71%", article) and not _kept("輝達", "下一季毛利率｜73%", article) and _kept("輝達", "下一季毛利率｜71～73%", article)


def test_one_end_of_a_money_range_is_not_a_point():
    for article in ("Meta 預計 2027 年資本支出介於 1,700 億至 1,900 億美元。", "Meta expects 2027 capital expenditures of $170 billion to $190 billion.", "Meta expects 2027 capital expenditures of $170-190 billion."):
        assert not _kept("Meta", "2027 年資本支出｜1,700 億美元", article) and not _kept("Meta", "2027 年資本支出｜1,900 億美元", article), article
        assert _kept("Meta", "2027 年資本支出｜1,700～1,900 億美元", article), article


@pytest.mark.parametrize("article", ["台積電預計 2027 年新台幣營收成長 30%。", "台積電預計 2027 年營收以新台幣計價成長 30%。", "台積電預計 2027 年營收成長 30%（新台幣）。", "台積電預計 2027 年美元營收成長 35%，新台幣營收成長 30%。",
                                     "TSMC expects 2027 revenue to grow 30% in NT$ terms."])
def test_growth_in_local_currency_is_not_dollar_growth(article):
    assert not _kept("台積電", "2027 年美元營收成長｜30%", article)


def test_other_currencies_are_not_dollars():
    for money in ("700 億元", "700 億新台幣", "700 億人民幣", "700 億日圓"):
        assert not _kept("台積電", "2027 年資本支出｜700 億美元", f"台積電預計 2027 年資本支出 {money}。"), money
    assert not _kept("台積電", "2027 年資本支出｜700 億美元", "TSMC expects 2027 capital spending of NT$70 billion.")
    assert _kept("台積電", "2027 年資本支出｜700 億美元", "台積電預計 2027 年資本支出 700 億。")


@pytest.mark.parametrize("unit", ["億", "億美元", "億美金", " 億美元"])
@pytest.mark.parametrize("to", ["至", "到", "～", "-", " 至 ", "–"])
@pytest.mark.parametrize("last", ["億美元", "億美金", "億"])
def test_no_end_of_any_money_range_is_a_point(unit, to, last):
    article = f"Meta 預計 2027 年資本支出介於 1,700 {unit}{to}1,900 {last}。"
    assert not _kept("Meta", "2027 年資本支出｜1,700 億美元", article) and not _kept("Meta", "2027 年資本支出｜1,900 億美元", article)
    assert _kept("Meta", "2027 年資本支出｜1,700～1,900 億美元", article)


@pytest.mark.parametrize("period", ["2027 年第一季", "Q1 ", "上半年", "下一季"])
@pytest.mark.parametrize("sep", ["，", "、", "，另外", "，且"])
def test_the_period_carries_over_to_the_next_metric(period, sep):
    assert not _kept("台積電", "2027 年美元營收成長｜30%", f"台積電預計 {period}毛利率 60%{sep}美元營收年增 30%。")
    assert not _kept("台積電", "2027 年資本支出｜700 億美元", f"台積電預計 {period}毛利率 60%{sep}資本支出 700 億美元。")
    assert _kept("台積電", "2027 年美元營收成長｜30%", f"台積電預計 {period}毛利率 60%{sep}2027 年美元營收年增 30%。")


@pytest.mark.parametrize("item, article", [
    ("下一季毛利率｜73%", "輝達預計 2027 年毛利率 73%。"), ("下一季毛利率｜73%", "輝達預計明年毛利率約 73%。"), ("下一季毛利率｜73%", "Nvidia expects 2027 gross margin of 73%."),
    ("下一季營收｜1,450 億美元", "輝達預計下一季營收增加 1,450 億美元。"), ("下一季營收｜1,450 億美元", "Nvidia expects revenue to rise by $145 billion."),
    ("下一季毛利率｜73%", "輝達預計下一季毛利率提高 73%。"), ("下一季營收｜1,450 億美元", "輝達預計下一季營收至少 1,450 億美元。"), ("下一季營收｜1,450 億美元", "輝達預計下一季營收 1,450 億美元以上。"),
    ("下一季營收｜1,450 億美元", "若出口解禁，輝達預計下一季營收，若順利達 1,450 億美元。"), ("下一季營收｜1,450 億美元", "知情人士透露，輝達預計下一季營收 1,450 億美元。"),
    ("下一季營收｜1,450 億美元", "輝達客戶甲骨文預計下一季營收 1,450 億美元。"), ("下一季營收｜1,450 億美元", "美光預計下一季營收 1,450 億美元。"),
    ("下一季營收｜1,450 億美元", "輝達供應商預計下一季營收 1,450 億美元。"), ("下一季營收｜1,450 億美元", "輝達股價上漲，鴻海預計下一季營收 1,450 億美元。")])
def test_other_things_that_look_like_the_figure(item, article):
    assert not _kept("輝達", item, article, "輝達財報")


def test_the_next_quarter_inside_a_year_is_fine():
    assert _kept("輝達", "下一季毛利率｜73%", "輝達預計 2027 年第一季毛利率 73%。") and _kept("輝達", "下一季毛利率｜73%", "輝達 2027 會計年度下一季毛利率預計 73%。")
    assert _kept("輝達", "下一季毛利率｜73%", "輝達預計下一季毛利率上調至 73%。") and _kept("輝達", "下一季毛利率｜73%", "美光之後，輝達預計下一季毛利率 73%。")


def test_a_sentence_without_a_name_belongs_to_the_last_company_named():
    say = "預計下一季營收 1,450 億美元。"
    assert _kept("輝達", "下一季營收｜1,450 億美元", f"輝達公布財報。{say}", "輝達財報")
    assert _kept("輝達", "下一季營收｜1,450 億美元", f"公司{say}", "輝達財報")
    assert not _kept("輝達", "下一季營收｜1,450 億美元", f"輝達公布財報。美光也公布了財報。{say}", "輝達財報")
    assert not _kept("輝達", "下一季營收｜1,450 億美元", f"Micron also reported results.\n公司{say}", "科技股財報")


@pytest.mark.parametrize("article", [
    "若出口解禁，輝達預計下一季營收達 1,450 億美元。", "一旦出口解禁，輝達預計下一季營收達 1,450 億美元。", "輝達預計下一季營收達 1,450 億美元，前提是出口解禁。",
    "只要供貨順利，公司預計下一季營收 1,450 億美元。", "If export curbs are lifted, Nvidia expects revenue of $145 billion.", "Nvidia expects revenue of $145 billion if export curbs are lifted.",
    "Nvidia expects revenue of $145 billion, assuming no new tariffs.", "Nvidia expects revenue of $145 billion, assuming tariff rates remain unchanged.",
    "Nvidia expects revenue of $145 billion, assuming exchange rates and tariff rates remain unchanged.",
    "Nvidia expects revenue of $145 billion, assuming an exchange rate of 31.7 and no new tariffs.", "在匯率假設與關稅不變下，輝達預計下一季營收 1,450 億美元。",
    "輝達假設匯率為 31.7 元且關稅不變，預計下一季營收 1,450 億美元。", "在匯率假設下，若關稅不變，輝達預計下一季營收 1,450 億美元。",
    "Nvidia expects revenue of $145 billion, assuming interest rates fall.", "Nvidia expects revenue of $145 billion, assuming export rules and exchange rates hold.",
    "Nvidia expects revenue of $145 billion on the assumption that tariffs ease.", "輝達假設關稅稅率不變，預計下一季營收 1,450 億美元。"])
def test_conditional_figures_are_not_formal_guidance(article):
    assert not _kept("輝達", "下一季營收｜1,450 億美元", article, "輝達財報")


def test_exchange_rate_assumptions_are_not_conditions():
    for article in ("在 1 美元兌 31.7 元的匯率假設下，台積電預計 2027 年資本支出 700 億美元。", "台積電假設匯率為 31.7 元，預計 2027 年資本支出 700 億美元。",
                    "TSMC expects 2027 capital expenditures of $70 billion, assuming an exchange rate of 31.7.",
                    "Based on the exchange rate assumption of 1 US dollar to 31.7 NT dollars, TSMC expects 2027 capital expenditures of $70 billion."):
        assert _kept("台積電", "2027 年資本支出｜700 億美元", article), article


@pytest.mark.parametrize("table", [
    "| 項目 | 美光 | 輝達 | 下季毛利率財測 | 87% | 約71% |", "| 項目 | 輝達 | 美光 | 下季毛利率財測 | 87% | 約71% |", "| 項目 | 美光 | 輝達 |\n| 下季毛利率財測 | 87% | 約71% |",
    "| 輝達 | 本季 | 下季財測 |\n| 毛利率財測 | 87% | 71% |", "項目\t美光\t輝達\n下季毛利率財測\t87%\t71%", "項目｜美光｜輝達｜下季毛利率財測｜87%｜71%"])
def test_tables_are_never_read(table):
    assert not _kept("輝達", "下一季毛利率｜87%", table, "輝達財報") and not _kept("輝達", "下一季毛利率｜71%", table, "輝達財報")


@pytest.mark.parametrize("more", ["stable demand and no new tariffs", "no new tariffs", "stable demand", "and stable demand", "steady supply, and stable demand"])
@pytest.mark.parametrize("rate", ["an exchange rate of 31.7", "an average exchange rate of 31.7 NT dollars to one US dollar"])
def test_conditions_listed_after_the_exchange_rate_still_count(rate, more):
    for article in (f"Nvidia expects revenue of $145 billion, assuming {rate}, {more}.", f"Assuming {rate}, {more}, Nvidia expects revenue of $145 billion.", f"Nvidia expects, assuming {rate}, {more}, revenue of $145 billion."):
        assert not _kept("輝達", "下一季營收｜1,450 億美元", article), article
    assert _kept("輝達", "下一季營收｜1,450 億美元", f"Nvidia expects revenue of $145 billion, assuming {rate}.")
    assert _kept("輝達", "下一季營收｜1,450 億美元", f"Assuming {rate}, Nvidia expects revenue of $145 billion.")


@pytest.mark.parametrize("article", ["輝達假設匯率為 31.7 元，需求穩定，預計下一季營收 1,450 億美元。", "在匯率假設下，需求穩定，輝達預計下一季營收 1,450 億美元。", "在匯率假設下，輝達在關稅不變的情況下預計下一季營收 1,450 億美元。",
                                     "輝達預計下一季營收 1,450 億美元，假設匯率為 31.7 元，關稅不變。", "在關稅不變下，輝達預計下一季營收 1,450 億美元。"])
def test_chinese_conditions_beside_the_exchange_rate_still_count(article):
    assert not _kept("輝達", "下一季營收｜1,450 億美元", article)
