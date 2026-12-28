"""使用者 2026-11-04 看實信後要修的內容問題:每條都釘實信裡的情況。"""
import datetime as dtm
import gzip

import report_polish as rp
import sector_rotation as sr


def _write_mail(tmp_path, date, body):
    with gzip.open(tmp_path / f"{date}.html.gz", "wt", encoding="utf-8") as fh:
        fh.write(body)


def test_reported_earnings_leave_the_calendar_previews_do_not():
    today = dtm.date(2026, 11, 4)
    amd = {"date": today, "time": "盤後(美東)", "title": "AMD 財報"}
    qcom = {"date": dtm.date(2026, 11, 5), "time": "盤後(美東)", "title": "QCOM 財報"}
    nfp = {"date": dtm.date(2026, 11, 6), "time": "21:30", "title": "[USD] 失業率"}
    news = [{"title": "AMD 財報超預期 資料中心營收近翻倍 盤後大漲 8%"}, {"title": "高通本週公布財報 市場關注手機復甦"}]
    assert rp.drop_reported_earnings([amd, qcom, nfp], news, today) == [qcom, nfp]
    far = {"date": dtm.date(2026, 11, 9), "time": "盤後(美東)", "title": "AMD 財報"}
    assert rp.drop_reported_earnings([far], news, today) == [far]      # 下一季的日期不是這一筆
    for preview in ("AMD 今晚盤後公布財報", "AMD 財報前瞻:市場預期營收年增 40%", "AMD earnings preview: revenue tops"):
        assert rp.drop_reported_earnings([amd], [{"title": preview}], today) == [amd], preview   # 外審 PR #41


def test_rotation_arrows_follow_the_sign_of_relative_strength():
    """實信:電機機械相對大盤 -0.8 卻標「▲ 強勢」。"""
    snap = []
    for ind, p5 in (("A", 2.0), ("B", 1.0), ("C", -1.0), ("D", -2.0), ("E", -3.0), ("F", -4.0)):
        snap += [{"industry": ind, "pct_5d": p5} for _ in range(3)]
    rot = sr.sector_rotation(snap)
    assert all(r[2] > 0 for r in rot["strong"]) and {r[0] for r in rot["strong"]} == {"A", "B", "C"}
    assert all(r[2] < 0 for r in rot["weak"]) and {r[0] for r in rot["weak"]} == {"F", "E"}


def test_section_order_and_terms_are_fixed_by_python():
    md = ("## 七、昨夜三大重點\na\n\n## 七之二、世界大事速覽\n荷莫茲海峽\n\n## 八、科技板塊脈動\nb\n\n"
          "## 十、台灣本地動態\nc\n\n## 七之四、敘事變化\nd\n")
    out = rp.order_sections(rp.normalize_terms(md))
    assert "荷莫茲" not in out and "荷姆茲海峽" in out
    assert out.index("七之二") < out.index("七之四") < out.index("八、科技") < out.index("十、台灣")
    assert out.count("七之四") == 1 and out.endswith("c\n\n") or out.endswith("c\n")
    plain = "## 七、昨夜三大重點\na\n"
    assert rp.order_sections(plain) == plain


def test_display_pass_renumbers_scrubs_and_adds_the_grade_note():
    html = ('<h2>二、總經指標</h2><h2>五、行情與開盤展望</h2>'
            '<h2 style="x">七、昨夜三大重點</h2><p>新聞清單無對應事件</p><h2>七之二、世界大事速覽</h2>'
            '<h2>七之四、敘事變化(昨日觀點)</h2><h2 style="y">八、科技板塊脈動</h2><p>x</p><h2>十、台灣本地動態</h2>')
    out = rp.display_pass(html)
    # 2026-12-22 新版:標題不編號,段落缺席時也就沒有跳號問題
    for want in (">深度解讀<", ">世界大事<", ">敘事變化(昨日觀點)<", ">科技<", ">台灣<"):
        assert want in out
    assert "新聞清單" not in out and out.count("把握＝") == 1
    assert out.index(">科技<") < out.index("把握＝") < out.index("<p>x</p>")


class _Twse:
    def __init__(self, rows):
        self.rows = rows

    def raise_for_status(self):
        return None

    def json(self):
        return self.rows


def test_session_change_comes_from_twse_not_from_yahoo_rows():
    """11-05 實信:跌 358.63 點(-0.83%)被寫成 -4.39%,因為 Yahoo 少了 11/03 那一筆。"""
    rows = [{"TAIEX": "43307.54", "Change": "-1612.60"}, {"TAIEX": "42948.91", "Change": "-358.63"}]
    get = lambda *a, **k: _Twse(rows)   # noqa: E731
    assert rp.twse_session_pct(get) == -0.83
    assert rp.twse_session_pct(get, 42948.91) == -0.83
    assert rp.twse_session_pct(get, 43307.54) is None           # 收盤對不上:寧可不顯示
    assert rp.twse_session_pct(lambda *a, **k: _Twse([])) is None
    assert rp.twse_session_pct(lambda *a, **k: 1 / 0) is None
    up = [{"TAIEX": "43,000.00", "Change": "+430.00"}]
    assert rp.twse_session_pct(lambda *a, **k: _Twse(up)) == 1.01


def test_big_move_is_on_the_card_and_in_the_prompt_only_when_big():
    pred = {"last_close": 43307.54}
    assert "-3.59%" in rp.taiex_card_text(pred, -3.59) and rp.taiex_card_text({}, -3.59) == ""
    assert rp.taiex_card_text(pred, None) == ""
    rule = rp.big_move_rule(-3.59, {"advance_ratio": 5.5})
    assert "加權 -3.59%" in rule and "上漲佔比 5.5%" in rule and "不是全面崩潰" in rule
    assert rp.big_move_rule(-0.83, {"advance_ratio": 39.9}) == ""     # 11-05 那天不該觸發
    assert "上漲佔比 15.0%" in rp.big_move_rule(None, {"advance_ratio": 15})
    assert "加權 +2.10%" in rp.big_move_rule(2.1, {})


def test_previous_mail_filters_repeated_news_but_not_new_developments(tmp_path):
    """實信:創意 EPS 上修、BDI 2,648 點、同一筆 OpenRouter 定價連兩天都寫。"""
    mail = ('<a href="https://news/old">鉅亨</a><h2>七、昨夜三大重點</h2>'
            "<p>創意:FactSet 最新調查將 2026 年 EPS 中位數由 54.87 元上修至 56.51 元,預估目標價 8,000 元,鉅亨報導,市場持續關注。</p>"
            "<p>波羅的海乾散貨指數下跌 2.43% 至 2,648 點,各船型運價普跌,散裝船東偏空,對貨櫃航商沒有直接傳導。</p>"
            "<p>AI 模型競賽:OpenRouter 目錄新上架 z-ai/glm-5.3-flashx-legal,輸入每百萬 tokens 0.37 美元,低價模型持續壓低成本。</p>"
            "<h2>台股波段觀察名單</h2><p>PER 14.4 殖利率 3.1 PBR 0.7 大戶持股 66 外資持股 29,這些每天都會再出現的數字不算寫過。</p>")
    _write_mail(tmp_path, "2026-11-03", mail)
    prev = rp.load_previous(tmp_path, dtm.date(2026, 11, 4))
    assert rp.load_previous(tmp_path, dtm.date(2026, 11, 3)) == {}      # 同日重跑不比自己
    news = [{"title": "同一則", "link": "https://news/old"},
            {"title": "FactSet:創意 EPS 由54.87元上修至56.51元", "link": "https://a"},
            {"title": "BDI 跌2.43%至2648點", "link": "https://b"},
            {"title": "創意法說:第四季營收季增 12.5%", "link": "https://c"},
            {"title": "聯發科(2454)與台積電(2330)合作", "link": "https://d"},
            {"title": "某股 PER 14.4、殖利率 3.1", "link": "https://e"}]
    assert [n["link"] for n in rp.fresh_news(news, prev)] == ["https://c", "https://d", "https://e"]
    assert rp.fresh_news(news, {}) == news
    assert not any("PER" in x for x in prev["paragraphs"])
    rows = ["11-02 上架 z-ai/glm-5.3-flashx-legal:輸入 $0.37/M", "11-03 上架 x/new-model:輸入 $1/M"]
    assert rp.fresh_model_rows(rows, prev) == rows[1:]


def test_prompt_rules_for_labels_airlines_and_grades_are_there():
    import morning_report as mr
    import prompt_profiles
    import writing_rules
    src = open(mr.__file__, encoding="utf-8").read()
    assert "標籤要和內容一致" in src and "是航空股" in src and "這則新聞說不出量級" not in src
    rules = open(writing_rules.__file__, encoding="utf-8").read()
    assert "聚合或轉貼網站" in rules and "不用段落編號指路" in rules
    assert "是航空股" in open(prompt_profiles.__file__, encoding="utf-8").read()


def test_build_prompt_skips_news_written_yesterday():
    import morning_report as mr
    from test_deepseek_legacy_golden import legacy_prompt_inputs
    args = list(legacy_prompt_inputs())
    args[3] = [{"title": "昨天寫過的舊聞甲", "link": "https://news/old", "source": "鉅亨", "summary": "", "importance": "high"},
               {"title": "今天才有的新聞乙", "link": "https://news/new", "source": "鉅亨", "summary": "", "importance": "high"}]
    args[0] = {**args[0], "NEWS_REPORTED": {"links": ["https://news/old"], "paragraphs": []}}
    prompt = mr._build_prompt(*args)
    assert "昨天寫過的舊聞甲" not in prompt and "今天才有的新聞乙" in prompt


def test_local_build_section_needs_a_real_project():
    """實信:毒駕爭議、政治人物參香都進了「建設」。"""
    import news_display_quality as q
    assert not q.relevant("建設", "賴清德南投4廟參香力挺溫世政 喊話中央挹注逾300億助地方建設")
    assert not q.relevant("建設", "彰化毒駕事件遭點名 陳素月「零容忍」:勿將不幸當政治消費工具")
    assert q.relevant("建設", "台中捷運藍線動工 預計 2032 年通車")
    assert q.relevant("建設", "斗六長照大樓爭取9億經費")      # 真的地方建設不能被擋


def test_low_tier_wta_finals_and_minor_tournaments_stay_out():
    import html as htmllib
    import render_utils as ru
    final = {"round": "Final", "date": "11/02", "winner": "A", "loser": "B", "score": ""}
    sports = {"tennis": {
        "results": [{**final, "event": "Queretaro Open", "tour": "WTA", "tier": ""},
                    {**final, "event": "Erste Bank Open", "tour": "ATP", "tier": ""},
                    {**final, "event": "Wuhan Open", "tour": "WTA", "tier": ""},
                    {"round": "2nd Round", "date": "11/05", "winner": "C", "loser": "D", "score": "6-1",
                     "event": "Reto Win Tennis Cali Open", "tour": "WTA", "tier": ""}],
        "tournaments": [{"name": "Rolex Paris Masters", "status": "進行中", "tier": "1000 級"},
                        {"name": "Reto Win Tennis Cali Open", "status": "進行中", "tier": ""}]},
        "nba_fixtures": [{"when": "11/05 08:00", "text": "A @ B"}]}
    out = ru._render_sports_html(sports, htmllib)
    assert "Queretaro" not in out and "Cali" not in out and "Paris" in out
    assert "Erste Bank" in out and "Wuhan" in out


def test_previous_mail_stops_at_every_ranking_title_and_needs_an_end(tmp_path):
    """外審 PR #41:高分時標題是「台股客觀關注排名」;排名缺席時也不可讀到體育。"""
    para = "<p>這一段是分析內容,裡面有 12.5 與 33.75 兩個數字,要留下來比對隔天的新聞是否重複。</p>"
    tail = "<p>美聯 坦帕灣光芒 98-64 勝率 0.605,洋基 0.578,這是體育戰績,不應該被當成分析段落拿來比對。</p>"
    for marker in ("台股客觀關注排名 Top 3", "Podcast 重點", "體育快訊"):
        _write_mail(tmp_path, "2026-11-03", f"<h2>七、昨夜三大重點</h2>{para}<h2>{marker}</h2>{tail}")
        got = rp.load_previous(tmp_path, dtm.date(2026, 11, 4))["paragraphs"]
        assert any("12.5" in p for p in got) and not any("0.605" in p for p in got), marker
    _write_mail(tmp_path, "2026-11-03", f"<h2>七、昨夜三大重點</h2>{para}{tail}")     # 沒有終點:不比
    assert rp.load_previous(tmp_path, dtm.date(2026, 11, 4))["paragraphs"] == []


def test_sent_mail_is_renumbered_but_archive_and_recap_keep_internal_names(monkeypatch):
    """外審 PR #41:寄後擷取只認「八、科技板塊脈動」,改標題要限於寄出去的那份。"""
    import inspect
    import morning_report as mr
    src = inspect.getsource(mr.deliver_report)
    assert "_fallback_recap.delivered(html," in src and "archive_report_html(html," in src
    assert "html = _polish.display_pass(html)" in inspect.getsource(mr.send_email)   # 函式內的區域變數,不影響呼叫端
    assert rp.display_pass(None) in ("", None)


def test_notable_list_keeps_major_wta_without_touching_tier_labels():
    """外審 PR #41:武漢、年終賽級別是空白,不可被當低級別;但同城市 ATP 的級別標籤不能動。"""
    import morning_report as mr
    for name in ("Wuhan Open", "WTA Finals", "Nitto ATP Finals", "Ningbo Open"):
        assert rp.notable_tennis(name), name
    assert not rp.notable_tennis("Queretaro Open") and not rp.notable_tennis("Reto Win Tennis Cali Open")
    assert mr._tennis_tier("Stuttgart Open") == (2, "") and mr._tennis_tier("Wuhan Open") == (2, "")


def test_results_that_beat_expectations_are_not_previews():
    """外審 PR #41:「優於市場預期」是結果,不是預告。"""
    today = dtm.date(2026, 11, 4)
    amd = {"date": today, "time": "盤後(美東)", "title": "AMD 財報"}
    for done in ("AMD 財報營收年增40%,優於市場預期", "AMD 財報超出分析師預期", "超微財報不如市場預期 年增僅 5%",
                 "AMD 財報營收年增40%,超越市場預期", "AMD 財報優於市場預估", "AMD earnings beat estimates",
                 "AMD 第三季財報營收年增 45%", "AMD 財報營收符合市場預期,EPS優於預期",
                 "AMD 財報符合預期", "AMD 財報 市場預期偏低,實際營收優於預期"):
        assert rp.drop_reported_earnings([amd], [{"title": done}], today) == [], done
    for pending in ("AMD 財報 市場預期營收年增 40%", "AMD 財報 分析師預估年增 40%", "AMD 今晚財報 能否優於市場預期",
                    "分析師預估 AMD 財報將優於市場預期", "AMD 財報有望優於市場預期", "analysts expect AMD earnings to beat",
                    "分析師預估 AMD 財報營收符合預期,EPS優於市場預期", "分析師預估:AMD 財報優於市場預期"):
        assert rp.drop_reported_earnings([amd], [{"title": pending}], today) == [amd], pending


def test_daily_journals_are_back_and_compact_weekend_stays_full():
    """11-05 使用者:加回皮膚科/眼科期刊。平日每本 2 篇、只留中文,放得下才看得到;週日信維持完整。"""
    import html
    import inspect
    import morning_report as mr
    assert mr.DAILY_MEDICAL_JOURNALS is True
    arts = [{"journal": "JAAD", "pmid": "1", "title": "Ruxolitinib cream in children", "zh": "兒童使用 ruxolitinib 乳膏"},
            {"journal": "AJO", "pmid": "2", "title": "Myopia control", "zh": "近視控制"}]
    compact = mr._render_journals_html(arts, html, True)
    full = mr._render_journals_html(arts, html)
    assert "兒童使用" in compact and "近視控制" in compact and "Ruxolitinib" not in compact
    assert "Ruxolitinib" in full and "pubmed.ncbi.nlm.nih.gov/1/" in compact
    src = inspect.getsource(mr)
    assert "fetch_medical_journal_articles(per_journal=2)" in src
    assert "journals = translate_journal_titles(fetch_medical_journal_articles())" in src   # 週日信照舊
    assert 'quotes.get("MEDICAL_JOURNALS") or [], _htmllib, True)' in src


def test_nba_results_and_fixtures_are_capped_at_eight():
    """11-05 使用者:賽果留最新 8 場、賽程留最近 8 場。"""
    import html as htmllib
    import render_utils as ru
    sports = {"nba": [{"date": f"11/03 {i:02d}:00", "text": f"R{i:02d}A 1:2 R{i:02d}B", "note": "例行賽"} for i in range(15)],
              "nba_fixtures": [{"when": f"11/05 {i:02d}:00", "text": f"F{i:02d}A @ F{i:02d}B"} for i in range(10)]}
    out = ru._render_sports_html(sports, htmllib)
    assert "R14A" in out and "R07A" in out and "R06A" not in out
    assert "F00A" in out and "F07A" in out and "F08A" not in out


def test_minor_only_tennis_week_does_not_fall_back_to_listing_them():
    """外審 PR #42:只有小型賽事時,不可由 fallback 放回「進行中」。"""
    import html as htmllib
    import render_utils as ru
    out = ru._render_sports_html({"tennis": {"results": [], "tournaments": [
        {"name": "Reto Win Tennis Cali Open", "status": "進行中", "tier": ""}]},
        "nba_offseason": "休賽季"}, htmllib)
    assert "Cali" not in out and "進行中/即將" not in out
    assert "網球" not in out      # 不留空標題


def test_dome_news_needs_a_real_milestone():
    """11-06 使用者:超巨蛋沒有其他大消息不用寫。"""
    news = [{"title": "600億台灣超巨蛋完成簽約 成中台灣房市風向球"},
            {"title": "台中超巨蛋 BOT 案簽約 打造全台最大室內棒球場"},
            {"title": "台灣超巨蛋今動工 預計 2030 年完工"},
            {"title": "台灣超巨蛋預算從600億上修至1200億"},     # 外審 PR #44
            {"title": "超巨蛋工期延後兩年"},
            {"title": "台積電法說"}]
    want = [news[2]["title"], news[3]["title"], news[4]["title"], "台積電法說"]
    assert [n["title"] for n in rp.fresh_news(news, None)] == want
    assert [n["title"] for n in rp.fresh_news(news, {"links": [], "paragraphs": []})] == want


def test_prompt_limits_local_project_news():
    import morning_report as mr
    import prompt_profiles
    assert "簽約、規劃、炒周邊房市不寫" in open(mr.__file__, encoding="utf-8").read()
    assert "地方建設題材(超巨蛋" in open(prompt_profiles.__file__, encoding="utf-8").read()


def test_monday_is_compared_with_saturday_not_only_the_sunday_digest(tmp_path):
    """週日綜合信沒有分析段落;週一只讀到它的話,週六寫過的新聞會整批再來一次(2026-12-27 查出)。"""
    import datetime as dt
    import gzip

    import report_polish
    long = "聯發科調升全年營收展望，手機與車用晶片訂單都比上一季增加，法人認為庫存調整已經結束，明年第一季淡季不淡。"
    for day, html in (("2026-12-26", f'<h2>昨夜三大重點</h2><p>{long}</p><a href="https://a.example/1">x</a><h2>台股波段觀察</h2><p>完</p>'),
                      ("2026-12-27", '<h2>本週回顧</h2><a href="https://a.example/2">y</a>')):
        with gzip.open(tmp_path / f"{day}.html.gz", "wt", encoding="utf-8") as handle:
            handle.write(html)
    seen = report_polish.load_previous(tmp_path, dt.date(2026, 12, 28))
    assert seen["paragraphs"] == [long] and set(seen["links"]) == {"https://a.example/1", "https://a.example/2"}
    assert report_polish.load_previous(tmp_path / "none", dt.date(2026, 12, 28)) == {}


def test_the_index_is_written_once_when_the_table_has_it():
    line = rp.taiex_card_text({"last_close": 38040.0}, 2.06)
    card = f"<div>{line}成交金額 5,883 億</div>"
    assert rp.once(card, line, "<tr><td>加權指數</td><td>38,040</td></tr>") == "<div>成交金額 5,883 億</div>"
    assert rp.once(card, line, "<p>加權指數上漲</p>") == card and rp.once(card, "", "<td>加權指數</td>") == card


def test_the_ready_notice_shows_only_on_the_first_day():
    import run_manifest
    assert run_manifest.newly_ready(True, {"d1_ready": False})
    assert not any(run_manifest.newly_ready(*x) for x in ((True, {"d1_ready": True}), (True, {"d1_ready": None}), (True, {}), (True, None), (False, {"d1_ready": False})))
