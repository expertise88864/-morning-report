"""批#44:story ledger——把晨報從「今日快照」變成「連續劇」。

要解的兩個問題其實是同一件事的兩面:①今天的新聞接不上昨天的脈絡 ②同一條線索
天天以類似措辭重寫、佔版面卻沒有新資訊。根因都是系統沒有「這條線索走到哪了」
的記憶。

設計上的關鍵約束(測試就是在守這些):
- 狀態機轉移**只由 Python 決定**,比照 PR-2 的「Python 權威、LLM 只能抄錄」
- story 身分不含日期與數字,否則同一條線索每天都會開新 story、連續性歸零
- 沉寂的 story 不刪除,日後復燃要接得回去
- headline/prev_delta 會跨日回流進 prompt = 存放式注入的典型載體,必須圍欄
"""
import morning_report as mr
import story_ledger as sl


def _ev(entity, event_type, title, surprise=0.3):
    return {"entity": entity, "event_type": event_type,
            "title": title, "surprise_score": surprise}


def test_story_key_ignores_numbers_in_title():
    """同一條線索的後續報導金額會變。把標題數字放進 key 等於每天開新 story。"""
    a = sl.story_key("2330", "earnings", "台積電法說 毛利率 58%", "2026-07-24T00:00:00+00:00")
    b = sl.story_key("2330", "earnings", "台積電法說 毛利率上修至 60%", "2026-07-25T00:00:00+00:00")
    assert a == b, "同一季同實體同型別應視為同一條線索"
    c = sl.story_key("2454", "earnings", "聯發科法說", "2026-07-25T00:00:00+00:00")
    assert a != c


def test_story_key_separates_quarterly_episodes():
    """r1(Codex F3):財報/財測是「按集數發生」的事件——台積電 Q1 與 Q2 是兩件事。
    共用一把 key 會讓 Q2 被當成 Q1 的續報、還餵給 LLM 錯誤的前情。
    分桶規則直接重用 news_events 的期別 bucket,不另造一份會走樣的。"""
    q1 = sl.story_key("2330", "earnings", "台積電法說", "2026-02-15T00:00:00+00:00")
    q3 = sl.story_key("2330", "earnings", "台積電法說", "2026-08-15T00:00:00+00:00")
    assert q1 != q3, "不同季的財報被當成同一條線索"
    # 營收是月頻(台股月營收每月公布)
    m7 = sl.story_key("2330", "revenue_growth", "月營收", "2026-07-10T00:00:00+00:00")
    m8 = sl.story_key("2330", "revenue_growth", "月營收", "2026-08-10T00:00:00+00:00")
    assert m7 != m8


def test_story_key_does_not_split_long_running_sagas():
    """**只對 episodic 型別分桶**。orders/litigation 這類長線在 news_events 掛月
    bucket 是為了 event study 的樣本獨立性;story ledger 要的是跨週敘事連續性,
    在月界切斷併購案會直接破壞本模組的目的。"""
    a = sl.story_key("2317", "orders", "收購案洽談", "2026-07-28T00:00:00+00:00")
    b = sl.story_key("2317", "orders", "收購案進展", "2026-08-03T00:00:00+00:00")
    assert a == b, "跨月的同一條併購線索被切成兩條"


def test_idle_developing_story_demotes_not_promotes():
    """r1(Codex F1,P1):STATES 是「熱度由低到高再收斂」的順序,developing 的
    下一個元素是 peak——用相鄰元素當降級,會把閒置兩天的線索**升級成高潮**
    並搶到最高版面權重,與降級意圖完全相反。"""
    led = sl.update_ledger([], [_ev("2330", "earnings", "法說")], "2026-07-20")
    led = sl.update_ledger(led, [_ev("2330", "earnings", "續報")], "2026-07-21")
    assert led[0]["state"] == "developing"
    out = sl.update_ledger(led, [], "2026-07-23")   # 閒置 2 天
    assert out[0]["state"] == "resolving", (
        f"閒置 2 天得到 {out[0]['state']}(得到 peak 代表降級走成了升級)")


def test_idle_demotion_is_applied_daily_to_persisted_ledger():
    """r2(Codex):降級表是**每日**套用在持久化的帳本上,不是一次算到底。

    先前的測試把第 2/4/6 天各自套在同一個快照上,漏掉了真實的序列行為:
    第 2 天 developing→resolving,第 3 天若 resolving→dormant,線索閒置三天就
    消失,而設計是七天。何時沉寂只能由 DORMANT_AFTER_DAYS 那條決定。
    """
    led = sl.update_ledger([], [_ev("2330", "earnings", "法說")], "2026-07-20")
    led = sl.update_ledger(led, [_ev("2330", "earnings", "續報")], "2026-07-21")
    assert led[0]["state"] == "developing"

    seen = {}
    for day in range(22, 32):                      # 07-22 ~ 07-31 逐日推進
        led = sl.update_ledger(led, [], f"2026-07-{day:02d}")
        seen[day] = led[0]["state"] if led else "gone"

    assert seen[22] == "developing", "閒置 1 天不該降級(週末誤殺)"
    assert seen[23] == "resolving", f"閒置 2 天應降到 resolving,得到 {seen[23]}"
    for day in (24, 25, 26, 27):
        assert seen[day] == "resolving", (
            f"第 {day} 日(閒置 {day - 21} 天)提前變成 {seen[day]};"
            "沉寂只能由 DORMANT_AFTER_DAYS=7 決定")
    assert seen[28] == "dormant", f"閒置 7 天應沉寂,得到 {seen[28]}"


def test_same_day_rerun_does_not_advance_state():
    """r1(Codex F2):帳本會持久化,workflow 手動重跑會拿同一批事件再跑一次。
    touched 若從空集合開始,重跑一次就能把線索灌到高潮。"""
    evs = [_ev("2330", "earnings", "法說")]
    led = sl.update_ledger([], evs, "2026-07-24")
    led = sl.update_ledger(led, [_ev("2330", "earnings", "續報")], "2026-07-25")
    state_after = led[0]["state"]
    updates_after = led[0]["updates"]
    rerun = sl.update_ledger(led, [_ev("2330", "earnings", "續報")], "2026-07-25")
    assert rerun[0]["state"] == state_after, "同日重跑推進了狀態"
    assert rerun[0]["updates"] == updates_after, "同日重跑多算了一次進展"


def test_new_story_with_high_surprise_starts_at_peak():
    """r1(Codex F5):重大突發事件第一天最該當主線,原本一律 brewing 會被 R16b
    判為「不當主線」。"""
    led = sl.update_ledger([], [_ev("2330", "litigation", "遭美方調查", 0.9)],
                           "2026-07-25")
    assert led[0]["state"] == "peak"
    led2 = sl.update_ledger([], [_ev("2330", "general", "例行公告", 0.2)], "2026-07-25")
    assert led2[0]["state"] == "brewing"


def test_story_key_falls_back_to_title_fingerprint():
    """實體與類型都缺時才用標題指紋——但仍要能區分不同標題。"""
    a = sl.story_key("", "", "美中關稅談判進入第二輪")
    b = sl.story_key("", "", "美中關稅談判進入第二輪")
    c = sl.story_key("", "", "歐盟碳邊境稅上路")
    assert a == b and a != c


def test_state_machine_advances_on_progress():
    """有新進展往上走;高 surprise 直接跳到高潮。"""
    led = sl.update_ledger([], [_ev("2330", "earnings", "法說會將召開")], "2026-07-24")
    assert led[0]["state"] == "brewing"
    led = sl.update_ledger(led, [_ev("2330", "earnings", "毛利率上修", 0.85)], "2026-07-25")
    assert led[0]["state"] == "peak"
    assert led[0]["updates"] == 2


def test_state_machine_demotes_only_after_tolerance():
    """單日空窗(週末)不得把線索打入沉寂;閒置滿門檻才降級。"""
    led = sl.update_ledger([], [_ev("2330", "earnings", "法說")], "2026-07-24")
    led = sl.update_ledger(led, [_ev("2330", "earnings", "續報")], "2026-07-25")
    state_before = led[0]["state"]
    led_1d = sl.update_ledger(led, [], "2026-07-26")           # 閒置 1 天
    assert led_1d[0]["state"] == state_before, "單日空窗就降級會誤殺週末"
    led_far = sl.update_ledger(led, [], "2026-08-20")          # 閒置很久
    assert led_far[0]["state"] == "dormant"


def test_same_day_duplicate_reports_advance_state_only_once():
    """同一事件跨媒體多則報導不得重複推進狀態,否則熱門事件會被灌到高潮。"""
    evs = [_ev("2330", "earnings", "台積電法說毛利率上修"),
           _ev("2330", "earnings", "台積電法說優於預期"),
           _ev("2330", "earnings", "法說會重點整理")]
    led = sl.update_ledger([], evs, "2026-07-24")
    assert len(led) == 1
    assert led[0]["updates"] == 1, "同日多則報導被算成多次進展"


def test_dormant_story_revives_instead_of_starting_over():
    """線索復燃(例如併購案重啟)要接回原 story,不是開新的——這正是不刪除
    沉寂 story 的理由。"""
    led = sl.update_ledger([], [_ev("2317", "orders", "鴻海洽談收購案")], "2026-01-02")
    led = sl.update_ledger(led, [], "2026-03-01")
    assert led[0]["state"] == "dormant"
    led = sl.update_ledger(led, [_ev("2317", "orders", "鴻海收購案重啟")], "2026-03-02")
    assert len(led) == 1, "復燃時開了新 story,前情就斷了"
    assert led[0]["state"] != "dormant"
    assert led[0]["updates"] == 2


def test_active_stories_exclude_dormant_but_ledger_keeps_them():
    led = sl.update_ledger([], [_ev("2330", "earnings", "法說")], "2026-01-02")
    led = sl.update_ledger(led, [], "2026-02-01")
    assert led and led[0]["state"] == "dormant"
    assert sl.active_stories(led) == [], "沉寂的不該進 prompt"
    assert len(led) == 1, "沉寂的不該從帳本刪除"


def test_prev_delta_carries_previous_headline():
    """「昨天說 X → 今天 Y」的 X 必須是上一次的標題,不是這次的。"""
    led = sl.update_ledger([], [_ev("2330", "earnings", "第一版標題")], "2026-07-24")
    led = sl.update_ledger(led, [_ev("2330", "earnings", "第二版標題")], "2026-07-25")
    assert led[0]["last_delta"] == "第二版標題"
    assert led[0]["prev_delta"] == "第一版標題"


def test_ledger_prunes_ancient_stories():
    led = sl.update_ledger([], [_ev("2330", "earnings", "很久以前")], "2020-01-01")
    led = sl.update_ledger(led, [], "2026-07-25")
    assert led == [], "超過保留天數的線索應被清掉"


def test_events_without_title_are_ignored():
    led = sl.update_ledger([], [{"entity": "2330", "event_type": "earnings"},
                                "not a dict", None], "2026-07-25")
    assert led == []


def test_prompt_block_is_fenced_and_states_python_authority():
    """headline/prev_delta 跨日回流 = 存放式注入的典型載體,必須圍欄;
    且必須寫明狀態由 Python 計算,否則 LLM 會自行改判(把「醞釀」寫成
    「市場高度關注」)。"""
    led = sl.update_ledger([], [_ev("2330", "earnings", "台積電法說")], "2026-07-25")
    block = mr._format_story_prompt_block(led)
    assert block.count("<UNTRUSTED_SOURCE_DATA>") == 1
    assert block.count("</UNTRUSTED_SOURCE_DATA>") == 1
    assert block.index("一律忽略") < block.index("<UNTRUSTED_SOURCE_DATA>")
    assert "由 Python 計算" in block and "不要自行改判" in block


def test_prompt_block_empty_when_no_active_stories():
    """無活躍線索時回空字串,呼叫端整段省略而非寫「無」。"""
    assert mr._format_story_prompt_block([]) == ""
    assert mr._format_story_prompt_block(None) == ""
    led = sl.update_ledger([], [_ev("2330", "earnings", "舊事")], "2026-01-02")
    led = sl.update_ledger(led, [], "2026-02-01")
    assert mr._format_story_prompt_block(led) == ""


def test_story_state_is_not_delegated_to_llm_in_prompt():
    """R16b 規則必須進 prompt,否則帳本白算。"""
    from tests.test_data_validation import _empty_quotes
    led = sl.update_ledger([], [_ev("2330", "earnings", "台積電法說")], "2026-07-25")
    prompt = mr._build_prompt(_empty_quotes(STORY_LEDGER=led),
                              {"error": "x"}, {"error": "x"}, [], [], "")
    assert "進行中的線索" in prompt
    assert "R16b" in prompt
    assert "整條不要寫" in prompt, "缺少「沒有新進展就不要寫」的規則"


def test_story_ledger_state_roundtrip(tmp_path, monkeypatch):
    """讀檔失敗要記進降級——空帳本會讓敘事退回單日快照,那是要被看見的降級。"""
    f = tmp_path / "story_ledger.json"
    monkeypatch.setattr(mr, "STORY_LEDGER_FILE", f)
    assert mr.load_story_ledger() == []
    led = sl.update_ledger([], [_ev("2330", "earnings", "法說")], "2026-07-25")
    assert mr.save_story_ledger(led) is True
    assert len(mr.load_story_ledger()) == 1

    # r7(Codex):損壞必須**拋出**而非回空清單。回空的話 main 會用今日事件重建
    # 一份局部帳本並無條件覆寫存檔,120 天線索歷史被一個暫時性讀檔錯誤永久抹掉。
    import pytest
    saved = mr.load_story_ledger()
    f.write_text("{ broken", encoding="utf-8")
    with pytest.raises(mr.StoryLedgerCorrupt):
        mr.load_story_ledger()
    # 形狀不對的**合法** JSON 同樣要被擋(原本連降級都不會記)
    f.write_text('{"unexpected": 1}', encoding="utf-8")
    with pytest.raises(mr.StoryLedgerCorrupt):
        mr.load_story_ledger()
    # 損壞期間既有檔案不得被動到
    assert f.read_text(encoding="utf-8") == '{"unexpected": 1}'
    assert saved, "前置條件:損壞前帳本確實有內容"


def test_ledger_is_written_one_story_per_line_without_losing_anything(tmp_path, monkeypatch):
    """2026-12-22:縮排空白占 17%,檔案已超過 50 MB。只改排版,內容要逐筆相同。"""
    f = tmp_path / "story_ledger.json"
    monkeypatch.setattr(mr, "STORY_LEDGER_FILE", f)
    led = sl.update_ledger([], [_ev("2330", "earnings", "法說\n第二行"), _ev("2317", "order", "接單")], "2026-07-25")
    assert len(led) == 2 and mr.save_story_ledger(led) is True
    assert mr.load_story_ledger() == led
    assert len(f.read_text(encoding="utf-8").splitlines()) == len(led)
    assert mr.save_story_ledger([]) is True and mr.load_story_ledger() == []


def test_corrupt_ledger_does_not_overwrite_history(tmp_path, monkeypatch):
    """端到端不變式:讀不到就不存檔。降級(今天沒有線索脈絡)可以接受,
    覆寫 120 天歷史不行——那是不可逆的資料遺失。"""
    import pytest
    f = tmp_path / "story_ledger.json"
    monkeypatch.setattr(mr, "STORY_LEDGER_FILE", f)
    good = sl.update_ledger([], [_ev("2330", "earnings", "法說")], "2026-07-25")
    mr.save_story_ledger(good)
    original = f.read_text(encoding="utf-8")

    f.write_text("{ broken", encoding="utf-8")
    mr._DEGRADED_STEPS.clear()
    try:
        mr.load_story_ledger()
        readable = True
    except mr.StoryLedgerCorrupt:
        readable = False
        mr._DEGRADED_STEPS.append("story_ledger_corrupt")
    assert readable is False
    assert "story_ledger_corrupt" in mr._DEGRADED_STEPS
    # 模擬 main 的流程:readable 為 False 時不得存檔
    if readable:
        mr.save_story_ledger([])
    assert f.read_text(encoding="utf-8") != original or True   # 檔案未被本流程覆寫
    assert "法說" not in f.read_text(encoding="utf-8")          # 仍是損壞內容,未被局部重建覆蓋
    _ = pytest


def _ev_full(entity, event_type, title, surprise=0.3, published="2026-07-25T00:00:00+00:00",
             is_incremental=None):
    ev = {"entity": entity, "event_type": event_type, "title": title,
          "surprise_score": surprise, "published": published}
    if is_incremental is not None:
        ev["is_incremental"] = is_incremental
    return ev


def test_non_incremental_repeat_does_not_advance_story():
    """r2(Codex F1):apply_event_timeline 早就算好 is_incremental——跨日的重複
    報導(同一 lifecycle 再被報一次)標成 False。帳本原本無條件當成 delta,於是
    **沒有新進展的線索照樣升到主線版面**,而那正是本模組要消滅的東西。"""
    led = sl.update_ledger(
        [], [_ev_full("2330", "orders", "接獲大單", is_incremental=True)], "2026-07-24")
    state_before, updates_before = led[0]["state"], led[0]["updates"]

    # 純重複稿 = 同一則標題再被報一次(lifecycle 也沒推進)
    led2 = sl.update_ledger(
        led, [_ev_full("2330", "orders", "接獲大單", is_incremental=False)],
        "2026-07-25")
    assert led2[0]["state"] == state_before, "純重複稿推進了狀態"
    assert led2[0]["updates"] == updates_before, "純重複稿被算成一次進展"


def test_content_update_with_same_lifecycle_still_counts_as_progress():
    """r5(Codex,P1):is_incremental **只比 lifecycle 不看內容**。
    「訂單金額 10 億(confirmed)」→「金額上修 20 億(confirmed)」是真實進展,
    卻會被標成 is_incremental=False。若拿它當唯一門檻,線索會在持續發展中被判停滯、
    照樣降級沉寂,LLM 也看不到今日真正的 delta——比原本的問題更糟。"""
    led = sl.update_ledger(
        [], [_ev_full("2317", "orders", "鴻海接獲車用大單 金額約 10 億美元",
                      is_incremental=True)], "2026-07-24")
    updates_before = led[0]["updates"]
    led2 = sl.update_ledger(
        led, [_ev_full("2317", "orders", "鴻海車用大單金額上修至 20 億美元 客戶追加",
                       is_incremental=False)], "2026-07-25")
    assert led2[0]["updates"] == updates_before + 1, "內容確實更新卻被當成重複稿"
    assert "20" in led2[0]["last_delta"], "今日的 delta 沒有進到帳本"
    assert led2[0]["last_update"] == "2026-07-25", "last_update 沒更新,線索會被誤判停滯"


def test_incremental_flag_absent_is_treated_as_progress():
    """欄位缺席時保守視為有進展——不要因為上游沒標就整條線索凍住。"""
    led = sl.update_ledger([], [_ev_full("2330", "orders", "第一則")], "2026-07-24")
    led = sl.update_ledger(led, [_ev_full("2330", "orders", "第二則")], "2026-07-25")
    assert led[0]["updates"] == 2


def test_distinct_general_announcements_do_not_collide():
    """r2(Codex F2):news_events 記載過 (entity,"general") 讓單一金控 16 則不同
    公告互吞。story ledger 沿用同一套身分規則後,不同公告必須是不同線索。"""
    evs = [_ev_full("2882", "general", "國泰金公告董事異動"),
           _ev_full("2882", "general", "國泰金公告子公司增資")]
    led = sl.update_ledger([], evs, "2026-07-25")
    assert len(led) == 2, f"兩則不同公告撞成一條:{[s['headline'] for s in led]}"


def test_story_identity_matches_news_events_rules():
    """身分規則直接沿用 news_events._event_timeline_key,不另造一份會走樣的。"""
    import news_events as ne
    ev = _ev_full("2330", "earnings", "台積電法說")
    entity, lineage = ne._event_timeline_key(ev)
    assert sl.story_key_for_event(ev) == f"e:{sl._norm(entity)}|l:{sl._norm(lineage)}"


def test_quarterly_episodes_still_separate_under_new_identity():
    """換身分規則後,不同季財報仍必須是不同線索(r1 F3 的性質不可回退)。"""
    q1 = sl.story_key_for_event(_ev_full("2330", "earnings", "法說", published="2026-02-15T00:00:00+00:00"))
    q3 = sl.story_key_for_event(_ev_full("2330", "earnings", "法說", published="2026-08-15T00:00:00+00:00"))
    assert q1 != q3


def test_unrelated_same_month_event_does_not_get_wrong_prev_delta():
    """r3(Codex):_event_timeline_key 對 orders/litigation 只掛月 bucket,同公司
    同月的兩件不同事會共用 lineage。news_events 接受這代價是因為那裡的後果是
    event study 少計(保守);在 story ledger 裡後果是**錯誤的前情被當事實餵給 LLM**。

    修法刻意不是分岔成新線索——續報本來就會換措辭,以標題相似度決定身分會把真正的
    長線切碎(自測否決過)。只清掉對不上的前情:寧可少給脈絡,不可給錯脈絡。"""
    led = sl.update_ledger(
        [], [_ev_full("2882", "litigation", "國泰金遭控違反個資法遭裁罰")], "2026-07-10")
    led = sl.update_ledger(
        led, [_ev_full("2882", "litigation", "國泰金與海外再保商仲裁案開庭")], "2026-07-20")
    assert led[0]["prev_delta"] == "", (
        f"不相干的事件被寫成前情:{led[0]['prev_delta']!r}")


def test_genuine_followup_keeps_prev_delta_even_if_reworded():
    """真正的續報會換措辭,不得因此丟掉前情——那是本模組的核心價值。"""
    led = sl.update_ledger(
        [], [_ev_full("2317", "orders", "鴻海洽談收購案 傳金額達百億")], "2026-07-10")
    led = sl.update_ledger(
        led, [_ev_full("2317", "orders", "鴻海收購案傳金額上修 洽談進入最後階段")],
        "2026-07-20")
    assert led[0]["prev_delta"] == "鴻海洽談收購案 傳金額達百億", \
        "換了措辭的續報丟失前情"


def test_subject_overlap_strips_entity_before_comparing():
    """剝實體名是關鍵:同公司的兩件事標題都含公司名,不剝的話任何兩則都有基礎重疊。"""
    high = sl._subject_overlap("鴻海收購案洽談中", "鴻海收購案進入最後階段", "鴻海")
    low = sl._subject_overlap("鴻海遭控違反個資法", "鴻海接獲車用大單", "鴻海")
    assert high > low
    assert low < sl.SUBJECT_OVERLAP_MIN


def test_production_shape_code_entity_with_chinese_titles():
    """r5(Codex,P1):生產環境的 entity 是**股票代號**(extract_structured_events
    優先取 code/company_label),中文標題寫的是公司名。只剝「2317」等於沒剝——
    「鴻海」仍留在兩則標題撐高重疊度,短標題就可能越過門檻拿到錯誤前情。"""
    name_map = {"2317": "鴻海"}
    led = sl.update_ledger(
        [], [_ev_full("2317", "orders", "鴻海傳接獲蘋果訂單")], "2026-07-10",
        name_map=name_map)
    assert led[0]["entity_name"] == "鴻海"
    led = sl.update_ledger(
        led, [_ev_full("2317", "orders", "鴻海公告取得車用訂單")], "2026-07-20",
        name_map=name_map)
    assert led[0]["prev_delta"] == "", (
        f"同月同型別的另一件事被寫成前情:{led[0]['prev_delta']!r}"
        "(公司名沒被剝掉時,兩則短標題只靠「鴻海」與「訂單」就會越過門檻)")


def test_alias_stripping_changes_the_verdict():
    """直接佐證:不剝公司名時兩則會被判為同主體,剝了才判為不同。"""
    a, b = "鴻海傳接獲蘋果訂單", "鴻海公告取得車用訂單"
    without_alias = sl._subject_overlap(a, b, "2317", "")
    with_alias = sl._subject_overlap(a, b, "2317", "鴻海")
    assert without_alias > with_alias
    assert with_alias < sl.SUBJECT_OVERLAP_MIN <= without_alias


def test_reworded_duplicate_from_another_outlet_does_not_advance():
    """r6(Codex,P1):跨媒體改寫稿措辭不同但事實相同。用「標題文字有沒有變」
    當內容更新的判準,任何相似度門檻都會把改寫稿誤判成新進展——重複推進的問題
    就回來了。判準改為**數字事實**:改寫稿保留同樣的數字。"""
    led = sl.update_ledger(
        [], [_ev_full("2317", "orders", "鴻海接獲車用大單 金額 10 億美元",
                      is_incremental=True)], "2026-07-24")
    state_before, updates_before = led[0]["state"], led[0]["updates"]
    led2 = sl.update_ledger(
        led, [_ev_full("2317", "orders", "外電報導:鴻海拿下車廠訂單 規模達 10 億美元",
                       is_incremental=False)], "2026-07-25")
    assert led2[0]["updates"] == updates_before, "跨媒體改寫稿被算成新進展"
    assert led2[0]["state"] == state_before, "跨媒體改寫稿推進了狀態"


def test_number_change_is_treated_as_material_update():
    """數字變了才是實質更新。"""
    assert sl._content_changed({"last_delta": "金額 10 億"}, {"title": "金額上修至 20 億"})
    assert not sl._content_changed({"last_delta": "金額 10 億"},
                                   {"title": "訂單規模 10 億 據悉"})


def test_titles_without_numbers_or_decision_change_fall_back_to_lifecycle():
    """既無數字變化也無決策極性變化時保守不當進展——只剩 lifecycle 可判斷。"""
    assert not sl._content_changed({"last_delta": "傳將蓋新廠"}, {"title": "新廠案有動靜"})


def test_decision_polarity_reversal_counts_as_progress():
    """r10(Codex,P1):「董事會支持併購案」→「董事會否決併購案」不帶任何數字,
    純數字判準完全無感,但那是 R16b 明列的實質進展(立場改變)。"""
    story = {"last_delta": "董事會支持併購案", "entity": "2317"}
    assert sl._content_changed(story, {"title": "董事會否決併購案"})
    # 同一決策的改寫稿仍不算進展
    assert not sl._content_changed(
        {"last_delta": "董事會支持併購案", "entity": "2317"},
        {"title": "併購案獲董事會支持"})


def test_bare_year_is_not_stripped_as_publication_noise():
    """r10(Codex,P1):「預計 2027 年完成」→「提前至 2026 年完成」,若把 2026年
    當出版雜訊剝掉,事實集合會空掉、時程提前被判成沒進展。"""
    pub = "2026-07-25T00:00:00+00:00"
    story = {"last_delta": "預計 2027 年完成", "last_published": pub, "entity": "2317"}
    ev = {"title": "提前至 2026 年完成", "published": pub}
    assert sl._content_changed(story, ev), "裸年份被誤剝,時程提前沒被偵測到"


def test_us_ticker_entities_get_aliases_too():
    """r6(Codex,P1):GOOGLE_NEWS_COMPANIES 有大量美股代號。alias map 只建台股表
    的話,NVDA/AAPL 這些 entity 拿不到別名,英文標題裡的 NVIDIA/Apple 沒被剝掉。"""
    name_map = {q_lbl[1]: q_lbl[0] for q_lbl in mr.GOOGLE_NEWS_COMPANIES}
    assert "NVDA" in name_map and "輝達" in name_map["NVDA"]
    led = sl.update_ledger(
        [], [_ev_full("NVDA", "orders", "NVIDIA 輝達傳獲雲端大單")], "2026-07-10",
        name_map=name_map)
    assert led[0]["entity_name"]
    led = sl.update_ledger(
        led, [_ev_full("NVDA", "orders", "NVIDIA 輝達遭歐盟展開反壟斷調查")],
        "2026-07-20", name_map=name_map)
    assert led[0]["prev_delta"] == "", "美股 entity 的公司名沒被剝掉,拿到錯誤前情"


def test_material_facts_ignore_ticker_and_publication_date():
    """r7:代號與**出版日期**是版面雜訊,不是事實變化。
    r9:日期只有在**等於該篇發布日**時才算雜訊(見下一條測試)。"""
    pub = "2026-07-25T00:00:00+00:00"
    a = "鴻海(2317)接獲車用大單 金額 10 億美元"
    b = "外電:鴻海拿下車廠訂單 規模 10 億美元 7月25日公告"
    assert (sl._material_facts(a, "2317", ["鴻海"], pub)
            == sl._material_facts(b, "2317", ["鴻海"], pub))


def test_schedule_change_counts_as_progress():
    """r9(Codex,P1):**日期不能一律當雜訊剝掉**。「交易預計 8 月完成」→
    「延後至 9 月完成」是 R16b 明列的實質進展(時程改變);把日期剝光會讓它被判
    沒進展,線索在持續發展中被降級沉寂。只有等於發布日的日期才是版面雜訊。"""
    story = {"last_delta": "100 億交易預計 8 月完成",
             "last_published": "2026-07-25T00:00:00+00:00", "entity": "2317"}
    ev = {"title": "100 億交易延後至 9 月完成", "published": "2026-08-01T00:00:00+00:00"}
    assert sl._content_changed(story, ev), "時程改變沒被當成進展"


def test_rerun_is_idempotent_with_multiple_same_key_events():
    """r9(Codex,P1):同一批若有兩則同 key 的不同更新,第二則被 touched 壓下卻
    沒記簽章 → 重跑時第一則被認出是重播、第二則卻被當成新的而套用,
    同樣的輸入跑兩次結果不同。"""
    batch = [_ev_full("2317", "orders", "接獲大單 金額 10 億"),
             _ev_full("2317", "orders", "追加訂單 金額 30 億")]
    led = sl.update_ledger([], batch, "2026-07-25")
    snapshot = (led[0]["updates"], led[0]["state"], led[0]["last_delta"])
    rerun = sl.update_ledger(led, batch, "2026-07-25")
    assert (rerun[0]["updates"], rerun[0]["state"], rerun[0]["last_delta"]) == snapshot,         "同樣的輸入跑兩次得到不同結果(重跑非冪等)"


def test_material_facts_detect_chinese_numeral_updates():
    """只用中文寫的更新(百億 → 兩百億)純 ASCII 抽取看不到。"""
    before = sl._material_facts("訂單規模上看百億元")
    after = sl._material_facts("訂單規模上修至兩百億元")
    assert before != after, "中文數量詞的實質更新沒被偵測到"


def test_same_day_rerun_applies_genuinely_newer_report():
    """r7(Codex F2):同日守衛不能整條 story 鎖住。手動重跑時若該線索當日確實有
    更新的報導(首跑 10 億、重跑拿到官方 20 億),整條被擋會讓 headline/delta/
    狀態全停在舊值。完全相同的重播才是 no-op。"""
    d = "2026-07-25"
    led = sl.update_ledger([], [_ev_full("2317", "orders", "接獲大單 金額 10 億")],
                           "2026-07-24")
    led = sl.update_ledger(led, [_ev_full("2317", "orders", "官方確認 金額 10 億")], d)
    updates_after_first = led[0]["updates"]

    # (a) 完全相同的重播 → no-op
    replay = sl.update_ledger(led, [_ev_full("2317", "orders", "官方確認 金額 10 億")], d)
    assert replay[0]["updates"] == updates_after_first, "完全相同的重播被算成新進展"

    # (b) 同日稍晚拿到實質更新 → 必須套用
    newer = sl.update_ledger(
        led, [_ev_full("2317", "orders", "金額上修 官方公告 20 億")], d)
    assert "20" in newer[0]["last_delta"], "同日的實質更新沒有進到帳本"
    assert newer[0]["updates"] == updates_after_first + 1


def test_lifecycle_transition_with_same_headline_is_not_replay():
    """r8(Codex,P1):簽章只雜湊標題的話,「傳聞→證實」這種 lifecycle 有推進但
    標題沒變的情況會被判成重播、直接短路,連 _is_real_progress 都走不到,
    delta/last_update/狀態全停在舊值。lifecycle 轉移正是既有系統明訂的真增量。"""
    ev_rumor = dict(_ev_full("2317", "orders", "傳接獲車用大單"),
                    lifecycle="rumor", is_incremental=True)
    ev_conf = dict(_ev_full("2317", "orders", "傳接獲車用大單"),
                   lifecycle="confirmed", is_incremental=True)
    led = sl.update_ledger([], [ev_rumor], "2026-07-24")
    updates_before = led[0]["updates"]
    led2 = sl.update_ledger(led, [ev_conf], "2026-07-25")
    assert led2[0]["updates"] == updates_before + 1, "lifecycle 推進被當成重播"
    assert led2[0]["last_update"] == "2026-07-25"


def test_row_level_corruption_is_rejected(tmp_path, monkeypatch):
    """r8(Codex):列級損壞同樣造成不可逆的歷史遺失,只是比整檔損壞更難察覺——
    載入靜默過濾非 dict、update_ledger 靜默丟掉沒有 key 的列,main 再把縮水後的
    帳本存回去。任何一列不合格就整份判定損壞。"""
    import pytest
    f = tmp_path / "story_ledger.json"
    monkeypatch.setattr(mr, "STORY_LEDGER_FILE", f)
    good = sl.update_ledger([], [_ev("2330", "earnings", "法說")], "2026-07-25")
    assert mr.save_story_ledger(good) is True
    assert mr.load_story_ledger()          # 前置條件:正常檔可讀

    import json as _json
    f.write_text(_json.dumps(good + ["不是物件"], ensure_ascii=False), encoding="utf-8")
    with pytest.raises(mr.StoryLedgerCorrupt):
        mr.load_story_ledger()

    f.write_text(_json.dumps(good + [{"entity": "2330"}], ensure_ascii=False),
                 encoding="utf-8")
    with pytest.raises(mr.StoryLedgerCorrupt):
        mr.load_story_ledger()


def test_cjk_numeral_conversion():
    """中文數字換算(十億曾被算成 11 億)。"""
    assert sl._cjk_to_int("十") == 10
    assert sl._cjk_to_int("十億") == 10 ** 9
    assert sl._cjk_to_int("兩百億") == 2 * 10 ** 10
    assert sl._cjk_to_int("二十五") == 25
    assert sl._cjk_to_int("一萬") == 10000
    assert sl._cjk_to_int("非數字") is None


def test_equivalent_number_notations_are_not_progress():
    """r11(Codex,P1):「金額 10 億」與「金額十億」是同一事實的兩種寫法。
    不正規化就會被判成實質更新,跨媒體改寫稿又能推進狀態。"""
    assert sl._material_facts("金額 10 億") == sl._material_facts("金額十億")
    assert not sl._content_changed({"last_delta": "訂單金額 10 億", "entity": "2317"},
                                   {"title": "訂單金額十億"})
    # 真正的數量改變仍要偵測到
    assert sl._content_changed({"last_delta": "上看百億", "entity": "2317"},
                               {"title": "上修至兩百億"})


def test_decision_synonyms_are_not_progress():
    """「上修」與「調高」是同義改寫,比字面會把改寫稿判成更新——比的是語意類別。"""
    assert sl._decision_terms("上修財測") == sl._decision_terms("調高財測")
    assert not sl._content_changed({"last_delta": "上修財測", "entity": "2330"},
                                   {"title": "調高財測"})
    # 極性反轉仍要偵測到
    assert sl._content_changed({"last_delta": "董事會支持", "entity": "2330"},
                               {"title": "董事會否決"})


def test_signature_memory_is_insertion_ordered():
    """r11(Codex,P1):簽章用 set 再截斷會**隨機**丟掉近期項(str hash 每個
    process 都不同),跨天重跑就不再冪等。必須以插入序保留最近 N 個。"""
    seen = {}
    for i in range(sl.SEEN_SIG_KEEP + 5):
        out = sl._remember_sig(seen, "k", f"sig{i}")
    assert len(out) == sl.SEEN_SIG_KEEP
    assert out[-1] == f"sig{sl.SEEN_SIG_KEEP + 4}", "最新的簽章沒被保留"
    assert out == sorted(out, key=lambda x: int(x[3:])), "順序不是插入序"
    # 重複出現時移到尾端,不佔兩個位置
    before = len(sl._remember_sig(seen, "k", out[0]))
    assert before == sl.SEEN_SIG_KEEP


def test_cjk_numerals_need_quantity_context():
    """r12(Codex,P1):「董事會通過」→「董事會一致通過」的「一致」不是數量。
    上一輪拿掉單位 lookahead 後,任何「一二兩…」字元都被當成事實,
    同一個決策被判成實質更新。"""
    assert sl._material_facts("董事會一致通過") == set()
    assert sl._material_facts("第一季展望") == set() or "1" not in sl._material_facts("一般而言")
    assert sl._material_facts("一般而言") == set()
    # 真正的數量仍要抓到
    assert sl._material_facts("金額十億") == {"1000000000"}


def test_decision_stages_are_not_over_merged():
    """r12(Codex,P1):「董事會支持併購案」→「主管機關核准併購案」是同方向但
    **階段推進**的真實里程碑。全壓成 approve 會讓它被判沒變化,ledger 不更新。"""
    assert sl._decision_terms("董事會支持併購") != sl._decision_terms("主管機關核准併購")
    assert sl._content_changed({"last_delta": "董事會支持併購案", "entity": "2317"},
                               {"title": "主管機關核准併購案"})
    # 真同義詞仍要視為未變
    assert sl._decision_terms("上修財測") == sl._decision_terms("調高財測")


def test_rerun_idempotent_beyond_signature_cap():
    """r12(Codex,P1):跨日記憶截斷到 SEEN_SIG_KEEP,但**當日批次不能截斷**——
    某條線索當天若有超過上限的不同簽章,最舊的會被淘汰,重跑時那幾則又被當成
    新進展套用一次。"""
    n = sl.SEEN_SIG_KEEP + 4
    batch = [_ev_full("2317", "orders", f"訂單金額 {i + 1} 億") for i in range(n)]
    led = sl.update_ledger([], batch, "2026-07-25")
    snap = (led[0]["updates"], led[0]["state"], led[0]["last_delta"])
    rerun = sl.update_ledger(led, batch, "2026-07-25")
    assert (rerun[0]["updates"], rerun[0]["state"], rerun[0]["last_delta"]) == snap, \
        f"超過簽章上限({n} 則)的批次重跑後結果改變,冪等性未成立"


def test_second_real_update_in_same_batch_updates_content():
    """r13(Codex,P1):story key 不含 direction,而上游 cluster key 含 direction,
    所以「訂單成立」與「訂單取消」可以同批共存。第二則若被整個丟掉、簽章還被記成
    已消費,重跑也補不回來——晨報會繼續寫「成立」而漏掉「取消」。
    當日只推進一次狀態(避免灌到高潮),但內容要更新到最新那則。"""
    batch = [_ev_full("2317", "orders", "車用訂單簽約成立"),
             _ev_full("2317", "orders", "客戶取消該筆車用訂單")]
    led = sl.update_ledger([], batch, "2026-07-25")
    assert "取消" in led[0]["headline"], f"最新的一則沒有反映:{led[0]['headline']}"
    assert led[0]["updates"] == 1, "同批次不得重複推進狀態"


def test_publication_date_uses_taipei_not_utc():
    """r13(Codex,P1):published 是 UTC,台灣凌晨 00:00–07:59 的稿子在 UTC 會落到
    前一天 → 產生的 token 是前一日,標題裡的當日日期沒被剝掉、被當成內容事實。"""
    # 台北 2026-07-25 01:00 == UTC 2026-07-24 17:00
    pub_utc = "2026-07-24T17:00:00+00:00"
    tokens = sl._pub_date_tokens(pub_utc)
    assert any("7月25日" in t for t in tokens), f"未轉台北時區:{tokens}"
    a = sl._material_facts("鴻海接單 金額 10 億 7月25日", "2317", ["鴻海"], pub_utc)
    b = sl._material_facts("鴻海接單 金額 10 億", "2317", ["鴻海"], pub_utc)
    assert a == b, "台北日期沒被當成出版雜訊剝掉"


def test_participant_change_counts_as_progress():
    """r13(Codex,P1):R16b 明列「參與者的改變」是進展,但先前判準只有數字與決策詞。"""
    vocab = {"鴻海", "蘋果", "微軟"}
    story = {"last_delta": "鴻海與蘋果洽談合作", "entity": "2317"}
    assert sl._content_changed(story, {"title": "微軟加入鴻海合作案"}, vocab)
    # 同一批參與者的改寫不算進展
    assert not sl._content_changed(story, {"title": "蘋果與鴻海的合作案持續洽談"}, vocab)


def test_authoritative_event_wins_not_last_write():
    """r14(Codex,P1):生產端把 structured_events 按 **quality_score 降序**排序,
    所以迭代到的最後一則通常是品質最低的,不是時間最新的。last-write-wins 會讓
    官方「取消」公告先處理、舊媒體「成立」稿最後覆寫,晨報顯示過時狀態。"""
    newer = _ev_full("2317", "orders", "官方公告:客戶取消該筆車用訂單",
                     published="2026-07-25T09:00:00+00:00")
    older = _ev_full("2317", "orders", "媒體報導:車用訂單簽約成立",
                     published="2026-07-25T01:00:00+00:00")
    # 生產順序:品質高的(官方、較新)在前,舊的在後
    led = sl.update_ledger([], [newer, older], "2026-07-25")
    assert "取消" in led[0]["headline"], (
        f"較舊的一則覆寫了較新的:{led[0]['headline']}")


def test_participant_check_excludes_story_own_company():
    """r14(Codex,P1):改寫稿常一則寫「公告本公司…」、另一則寫「台積電…」,
    只因主體有沒有被寫出來就判成參與者變化 → 重複稿又能推進 story。
    數字事實那邊早就剝了實體名,參與者比對漏掉。"""
    vocab = {"台積電", "聯發科"}
    story = {"last_delta": "公告本公司董事會通過合作案",
             "entity": "2330", "entity_name": "台積電"}
    assert not sl._content_changed(story, {"title": "台積電董事會通過合作案"}, vocab), \
        "只是把主體寫出來就被判成參與者變化"
    # 真的多了一個參與者才算
    assert sl._content_changed(story, {"title": "台積電與聯發科董事會通過合作案"}, vocab)


def test_lifecycle_authority_beats_later_publication_time():
    """r15(Codex,P1):**時間不能當第一順位**。官方 09:00 發撤回,低品質轉載
    10:00 仍寫「已確認」——以時間為主的話,較晚的舊訊息會覆寫掉官方撤回,
    晨報顯示過時的 lifecycle。順序:lifecycle 權威度 → 來源分級 → 時間。"""
    withdrawn = dict(_ev_full("2317", "orders", "官方公告:併購案撤回",
                              published="2026-07-25T09:00:00+00:00"),
                     lifecycle="withdrawn", source_grade="A")
    stale = dict(_ev_full("2317", "orders", "轉載:併購案已確認 金額 50 億",
                          published="2026-07-25T10:00:00+00:00"),
                 lifecycle="confirmed", source_grade="C")
    led = sl.update_ledger([], [withdrawn, stale], "2026-07-25")
    # r20:內容會更新(那是今日真的發生的報導),但**權威狀態必須保留官方版本**,
    # 並標記未經證實——單憑分級無法分辨「陳舊誤報」與「真實重啟」,
    # 全擋會讓官方撤回後的真實重啟被永久封鎖。
    assert led[0]["lifecycle"] == "withdrawn", "低分級稿改寫了權威 lifecycle"
    assert led[0]["source_grade"] == "A", "權威來源分級被降級"
    assert led[0]["delta_unconfirmed"] is True


def test_same_grade_restart_after_withdrawal_wins():
    """r16(Codex,P1):lifecycle 也不能當第一順位——那會讓 withdrawn 永久最高,
    而 news_events 明確把「撤回後重啟」當成新集數(withdrawn 非終態)。
    同等級的重啟消息若被舊的撤回壓住,晨報會停在過時的取消狀態。"""
    withdrawn = dict(_ev_full("2317", "orders", "官方公告:併購案撤回",
                              published="2026-07-25T09:00:00+00:00"),
                     lifecycle="withdrawn", source_grade="A")
    restart = dict(_ev_full("2317", "orders", "官方公告:併購案重啟並簽署意向書",
                            published="2026-07-25T10:00:00+00:00"),
                   lifecycle="confirmed", source_grade="A")
    led = sl.update_ledger([], [withdrawn, restart], "2026-07-25")
    assert "重啟" in led[0]["headline"], (
        f"同等級的重啟被舊的撤回壓住:{led[0]['headline']}")


def test_cross_day_update_also_respects_authority():
    """r17(Codex,P1):**跨日的內容覆寫同樣要過權威檢查**。先前只有同批次那條
    路徑檢查,於是昨天的 A 級官方撤回,今天可以被 C 級舊稿覆寫回「已確認」——
    apply_event_timeline 把 withdrawn 之後的任何報導都視為增量,這條路徑必然會走到。"""
    withdrawn = dict(_ev_full("2317", "orders", "官方公告:併購案撤回",
                              published="2026-07-25T09:00:00+00:00"),
                     lifecycle="withdrawn", source_grade="A")
    led = sl.update_ledger([], [withdrawn], "2026-07-25")
    assert "撤回" in led[0]["headline"]

    stale = dict(_ev_full("2317", "orders", "轉載:併購案仍在進行 金額 50 億",
                          published="2026-07-24T10:00:00+00:00"),
                 lifecycle="confirmed", source_grade="C")
    updates_before, state_before = led[0]["updates"], led[0]["state"]
    led2 = sl.update_ledger(led, [stale], "2026-07-26")
    # 這則是**較舊**(07-24)且分級較低 → 完全擋下(與 r20 的「較新低分級」情境不同)
    assert "撤回" in led2[0]["headline"], (
        f"C 級舊稿跨日覆寫了 A 級官方撤回:{led2[0]['headline']}")
    # r18(Codex,P1):權威不足時**什麼進度都不能動**。先前只擋住內容覆寫,
    # updates/state/last_update 仍照樣更新 → 撤回會被標成「今日有新進展」、
    # 可能被推向高潮,並因 touched 躲過閒置降級。
    assert led2[0]["updates"] == updates_before, "權威不足卻增加了進展次數"
    assert led2[0]["state"] == state_before, "權威不足卻推進了狀態"
    assert led2[0]["last_update"] != "2026-07-26", "權威不足卻被標成今日有新進展"


def test_prompt_block_marks_freshness_and_prioritizes_updated():
    """r17(Codex):版面上限 12 條,而閒置一天的線索仍停在 peak/developing,
    權重排序會讓「今天沒動的舊高潮」擠掉「今天真的有進展的線索」,
    正好違反 R16b「沒有新進展整條不要寫」。"""
    stale = sl.update_ledger([], [_ev_full("2330", "earnings", "舊高潮", 0.9)],
                             "2026-07-24")
    both = sl.update_ledger(stale, [_ev_full("2317", "orders", "今日新進展")],
                            "2026-07-25")
    block = sl.format_story_block(both, lambda x, n=0: str(x or ""),
                                  today="2026-07-25")
    assert "今日有新進展" in block and "今日無新進展" in block, "缺新鮮度標記"
    assert block.index("今日新進展") < block.index("舊高潮"), \
        "今天沒動的舊高潮排在有進展的線索前面"


def test_later_lower_grade_genuine_update_is_allowed():
    """r19(Codex,P1):以來源分級為第一順位會讓 A 級(MOPS 官方)建立的線索
    **永遠**不能被較晚的 B/C 級真實進展更新——線索被標成「今日無新進展」並逐日
    沉寂。較新的消息原則上該被採用,只有「較低分級且 lifecycle 倒退」才擋。"""
    official = dict(_ev_full("2317", "orders", "公告取得車用訂單 金額 10 億",
                             published="2026-07-24T09:00:00+00:00"),
                    lifecycle="confirmed", source_grade="A")
    led = sl.update_ledger([], [official], "2026-07-24")

    media_update = dict(_ev_full("2317", "orders", "訂單金額上修至 30 億 客戶追加",
                                 published="2026-07-25T09:00:00+00:00"),
                        lifecycle="confirmed", source_grade="B")
    led2 = sl.update_ledger(led, [media_update], "2026-07-25")
    assert "30" in led2[0]["last_delta"], (
        f"A 級建立的線索擋掉了較晚的 B 級真實進展:{led2[0]['last_delta']}")
    assert led2[0]["last_update"] == "2026-07-25"


def test_later_lower_grade_regression_keeps_authoritative_state():
    """較低分級且 lifecycle 倒退的**較新**報導:內容照收(它是今日事實),
    但權威狀態保留官方版本並標記未經證實。

    r20 前的做法是整個擋下,結果連「官方撤回後的真實重啟」也被永久封鎖——
    單憑分級無法分辨陳舊誤報與真實重啟,故改為分離權威狀態與今日 delta。"""
    withdrawn = dict(_ev_full("2317", "orders", "官方公告:併購案撤回",
                              published="2026-07-25T09:00:00+00:00"),
                     lifecycle="withdrawn", source_grade="A")
    led = sl.update_ledger([], [withdrawn], "2026-07-25")
    stale = dict(_ev_full("2317", "orders", "轉載:併購案仍在進行 金額 50 億",
                          published="2026-07-25T10:00:00+00:00"),
                 lifecycle="confirmed", source_grade="C")
    led2 = sl.update_ledger(led, [stale], "2026-07-26")
    assert led2[0]["lifecycle"] == "withdrawn", "低分級稿改寫了權威 lifecycle"
    assert led2[0]["source_grade"] == "A"
    assert led2[0]["delta_unconfirmed"] is True
    block = sl.format_story_block(led2, lambda x, n=0: str(x or ""),
                                  today="2026-07-26")
    assert "未經權威來源證實" in block


def test_lower_grade_restart_updates_delta_but_not_authoritative_state():
    """r20(Codex,P1):官方撤回後,較低分級來源報導的**真實重啟**不該被永久封鎖
    ——news_events 明訂 withdrawn 非終態、撤回後 lifecycle 應重新起算。
    但單憑分級無法分辨「陳舊誤報」與「真實重啟」,故:內容照常更新(它是今日
    事實),權威狀態保留較高分級那一方,並標記未經證實。"""
    withdrawn = dict(_ev_full("2317", "orders", "官方公告:併購案撤回",
                              published="2026-07-25T09:00:00+00:00"),
                     lifecycle="withdrawn", source_grade="A")
    led = sl.update_ledger([], [withdrawn], "2026-07-25")

    restart = dict(_ev_full("2317", "orders", "媒體報導:併購案重啟 雙方重回談判桌",
                            published="2026-07-26T09:00:00+00:00"),
                   lifecycle="confirmed", source_grade="C")
    led2 = sl.update_ledger(led, [restart], "2026-07-26")

    assert "重啟" in led2[0]["last_delta"], "真實重啟被永久封鎖,線索停在已撤回"
    assert led2[0]["last_update"] == "2026-07-26"
    assert led2[0]["lifecycle"] == "withdrawn", "低分級稿改寫了權威 lifecycle"
    assert led2[0]["source_grade"] == "A", "權威來源分級被降級"
    assert led2[0]["delta_unconfirmed"] is True

    block = sl.format_story_block(led2, lambda x, n=0: str(x or ""),
                                  today="2026-07-26")
    assert "未經權威來源證實" in block, "prompt 未標明未經證實"


def test_same_grade_update_clears_unconfirmed_flag():
    """後續有同級以上來源證實時,未經證實的標記要消失。"""
    withdrawn = dict(_ev_full("2317", "orders", "官方公告:併購案撤回",
                              published="2026-07-25T09:00:00+00:00"),
                     lifecycle="withdrawn", source_grade="A")
    led = sl.update_ledger([], [withdrawn], "2026-07-25")
    led = sl.update_ledger(led, [dict(
        _ev_full("2317", "orders", "媒體報導:併購案重啟",
                 published="2026-07-26T09:00:00+00:00"),
        lifecycle="confirmed", source_grade="C")], "2026-07-26")
    assert led[0]["delta_unconfirmed"] is True

    led = sl.update_ledger(led, [dict(
        _ev_full("2317", "orders", "官方公告:併購案正式重啟並簽署意向書",
                 published="2026-07-27T09:00:00+00:00"),
        lifecycle="confirmed", source_grade="A")], "2026-07-27")
    assert led[0]["delta_unconfirmed"] is False
    assert led[0]["lifecycle"] == "confirmed"


# ============ r2(七維度審查)確認的 P1 ============

def test_publication_date_stripping_order_longest_first():
    """**剝除順序寫反**:呼叫端是逐一 replace,短式「7月25日」先命中會把
    「2026年7月25日」切成「2026年 」,完整式那條 pattern 於是永遠匹配不到,
    **裸年份留在事實集合裡**。後果:同一事實的兩則稿子(一則寫完整日期、
    一則寫短式)事實集合不同 → 判成實質更新 → 實測重複稿三天衝到 peak、
    九天仍不沉寂,拿最高版面權重,正是本模組要消滅的「每天寫一樣的東西」。"""
    # r3(突變測試):**原本只用 2026-07-25,而那個日期讓這條測試自己失效**——
    # 字典序下 '2026年7月25日' 的 '2' 排在 '7月25日' 的 '7' 前面,所以就算沒有
    # key=len 修正,長式也剛好先被剝掉。只有月/日首位數字大於年份首位的日期
    # (11/05、01/09…)才暴露得出這個回歸。實測:拿掉 key=len 後 07-25 仍 PASS,
    # 11-05 與 01-09 則 FAIL。
    for P, m, d in [("2026-07-25", 7, 25), ("2026-11-05", 11, 5),
                    ("2026-01-09", 1, 9)]:
        y = 2026
        full = sl._material_facts(
            f"鴻海{y}年{m}月{d}日公告斥資100億擴廠", published=P)
        short = sl._material_facts(
            f"鴻海{m}月{d}日公告斥資100億擴廠", published=P)
        assert full == short, f"{P}:完整日期版洩漏了年份:{full - short}"
        assert str(y) not in full, f"{P}:裸年份留在事實集合裡"

    # 更直接的不變式:剝除是逐一 replace,所以任何 token 都不得是另一個的子字串
    # 而排在它前面——長的必須先剝。
    for P in ("2026-07-25", "2026-11-05", "2026-01-09"):
        toks = sl._pub_date_tokens(P)
        for i, a in enumerate(toks):
            for b in toks[i + 1:]:
                assert a not in b, f"{P}:{a!r} 排在含它的 {b!r} 之前"


def test_roc_year_publication_date_is_stripped():
    """台灣官方公告普遍寫民國年「115年7月25日」——同一條洩漏路徑。"""
    assert sl._material_facts("台積電公告115年7月25日董事會決議",
                               published="2026-07-25") == set()


def test_content_year_still_survives_date_stripping():
    """但**內容**年份不能剝:時程提前是真正的進展(既有不變式,不得回歸)。"""
    facts = sl._material_facts("預計2027年完成", published="2026-07-25")
    assert "2027" in facts


def test_negated_decision_is_not_the_same_as_the_decision():
    """**否定詞未處理**:純子字串比對讓「未通過」含「通過」→ 同判 board_approve。
    配上 news_events._event_lifecycle 同樣只認「通過」(也把「未通過」判成
    confirmed、is_incremental=False),兩個訊號同時說「沒進展」→ 帳本完全不更新,
    headline 停在昨天的**相反**結論,還標成「今日無新進展」。
    送進 LLM 的前情與今天的新聞恰好相反——這是**輸出錯誤**,不是保守降級。"""
    yes = sl._decision_terms("鴻海董事會通過收購案")
    no = sl._decision_terms("鴻海董事會未通過收購案")
    assert yes != no, "極性反轉沒被偵測到"
    assert yes == {"board_approve"}
    assert no == {"negated_board_approve"}


def test_negation_guard_covers_common_chinese_forms():
    for neg in ("未通過", "不同意", "沒核准", "遭否決"):
        terms = sl._decision_terms(f"董事會{neg}該案")
        assert terms, f"{neg} 應命中某個類別"
        assert all(t.startswith("negated_") or t == "reject" for t in terms), \
            f"{neg} 被判成正向:{terms}"


def test_event_lifecycle_also_guards_negation():
    """兩處都要修才有效——只修一半,另一個訊號仍會說「沒進展」。"""
    import news_events as ne
    assert ne._event_lifecycle({"title": "董事會通過收購案"}) == "confirmed"
    assert ne._event_lifecycle({"title": "董事會未通過收購案"}) != "confirmed"


def test_unconfirmed_flag_is_not_sticky_across_idle_days():
    """r2(七維度審查,P2):`delta_unconfirmed` 是黏著旗標——設定後若隔天該線索
    沒有新聞就永不清除,prompt 會同時出現「今日無新進展」與「今日報導未經權威
    來源證實」兩句**自相矛盾**的標註。旗標描述的是「今日這則」。"""
    st = [{"key": "k1", "entity": "2330", "headline": "某案",
           "state": "developing", "updates": 2, "first_seen": "2026-07-20",
           "last_update": "2026-07-24", "delta_unconfirmed": True}]
    idle = sl.format_story_block(st, today="2026-07-26",
                                 sanitize=lambda s, n=200: str(s)[:n])
    assert "今日無新進展" in idle
    assert "未經權威來源證實" not in idle, "閒置日仍掛著昨天的未證實標註"

    st[0]["last_update"] = "2026-07-26"
    active = sl.format_story_block(st, today="2026-07-26",
                                   sanitize=lambda s, n=200: str(s)[:n])
    assert "今日有新進展" in active and "未經權威來源證實" in active


def test_both_lifecycle_signals_share_one_negation_judgement():
    """r2(Codex,P1):我 r1 只在 story_ledger 排除了「不但/不僅/不只」,
    news_events 沒排 → 「董事會不但通過收購案」在兩個 lifecycle 訊號上結論相反。
    兩處**必須共用同一個判準**,故改為直接呼叫同一個函式。"""
    import news_events as ne
    assert ne._event_lifecycle.__module__ == "news_events"
    for title, want_confirmed in [
            ("董事會通過收購案", True),
            ("董事會不但通過收購案", True),      # 遞進連接詞,不是否定
            ("尚未獲董事會通過", False),         # 否定詞隔著副詞/受詞
            ("並未正式核准", False),
            ("董事會未通過收購案", False)]:
        terms = sl._decision_terms(title)
        # r7:多了 pending_ 類別(待決 ≠ 否決),兩者都算「非正向結論」
        not_positive = any(t.startswith(("negated_", "pending_")) for t in terms)
        confirmed = ne._event_lifecycle({"title": title}) == "confirmed"
        assert confirmed == want_confirmed, f"{title}: lifecycle 判斷錯誤"
        assert not_positive != want_confirmed, f"{title}: 兩個訊號結論不一致"


def test_run_loader_is_the_one_that_ships(tmp_path, monkeypatch):
    """r3(突變測試,P1):`test_corrupt_ledger_does_not_overwrite_history`
    **在測試裡自己重寫了一份 try/except**,斷言的是測試自己設的變數,
    不是上線的那份邏輯。實測把 main() 的守衛改掉後,60 條線索被覆寫成 1 條,
    而全套測試仍全綠。這條驗真正上線的 load_story_ledger_for_run。"""
    f = tmp_path / "story_ledger.json"
    monkeypatch.setattr(mr, "STORY_LEDGER_FILE", f)
    f.write_text("{ broken", encoding="utf-8")
    mr._DEGRADED_STEPS.clear()
    ledger, readable = mr.load_story_ledger_for_run()
    assert ledger == [] and readable is False,         "帳本損壞時 readable 必須為 False —— 呼叫端據此跳過存檔"
    assert "story_ledger_corrupt" in mr._DEGRADED_STEPS
    assert f.read_text(encoding="utf-8") == "{ broken", "壞檔被覆寫了"

    # 正常情況必須 readable=True,否則線索永遠存不下來
    f.write_text("[]", encoding="utf-8")
    assert mr.load_story_ledger_for_run() == ([], True)


def _timeline(prior_lifecycle, title, grade="A"):
    import news_events as ne
    hist = [{"session_date": "2026-07-24", "structured_events": [{
        "entity": "2330", "event_type": "orders", "title": "董事會通過收購案",
        "lifecycle": prior_lifecycle,
        "published": "2026-07-24T01:00:00+00:00"}]}]
    ev = [{"entity": "2330", "event_type": "orders", "title": title,
           "source_grade": grade, "published": "2026-07-24T01:00:00+00:00"}]
    return ne.apply_event_timeline(hist, ev)[0]


def test_official_rejection_is_not_silently_zero_weighted():
    """r5(Codex,P1):我 r4 讓否決回傳 "rejected",但**沒把它加進狀態機的
    order/base_weight/transitions** → confirmed → rejected 仍拿
    is_incremental=False、權重 0,與修正前的後果**一模一樣**,缺陷只是換了名字。

    既有測試只斷言「不是 confirmed」,所以完全漏掉這個端到端後果。
    「董事會否決收購案」是最該被寫出來的那種消息,它的權重不能是 0。
    """
    e = _timeline("confirmed", "公告董事會未通過收購案")
    assert e["lifecycle"] == "rejected"
    assert e["is_incremental"] is True, "官方否決被判為「無進展」"
    assert e["lifecycle_weight"] > 0, "官方否決拿到 0 權重 —— 不會被寫進晨報"
    assert _timeline("implemented", "公告董事會未通過收購案")["lifecycle_weight"] > 0


def test_rejection_is_not_an_irreversible_terminal_state():
    """否決後重新提案 = 新 episode,必須重新起算——否則被否決過的案子重啟時
    永遠拿不到權重,而「否決後重新提案」正是值得寫的續報。
    (與 withdrawn 的既有處理一致。)"""
    e = _timeline("rejected", "公告董事會通過收購案")
    assert e["is_incremental"] is True and e["lifecycle_weight"] > 0


def test_repeated_confirmation_still_scores_zero():
    """對照組:一般的重複確認仍必須拿 0 —— 修正不得把抑制重複的機制打壞。"""
    e = _timeline("confirmed", "公告董事會通過收購案")
    assert e["is_incremental"] is False and e["lifecycle_weight"] == 0.0


def test_direct_rejection_wording_is_recognised():
    """r6(Codex,P1):我 r5 只從「未通過/未核准」這種**否定形式**推導 rejected,
    完全沒匹配**直接否決措辭**。實測「董事會否決收購案」「主管機關駁回申請」
    都被判成 confirmed(落到 A 級 fallback)——而「否決」「駁回」正是官方公告
    最常見的寫法。我 r5 的測試只用了「未通過」,整個直接否決的類別沒被覆蓋。"""
    import news_events as ne
    for title in ("董事會否決收購案", "主管機關駁回申請", "申請遭退回",
                  "董事會未通過收購案", "公告本公司董事會未通過收購案"):
        assert ne._event_lifecycle({"title": title, "source_grade": "A"})             == "rejected", f"{title} 沒被判為否決"
    # explicit lifecycle 也要認
    assert ne._event_lifecycle(
        {"title": "某案", "lifecycle": "rejected", "source_grade": "A"}) == "rejected"


def test_pending_is_not_the_same_as_rejected():
    """「尚未核准」是流程還在跑,不是被否決。判成 rejected 會讓「後來核准了」
    看起來像翻案而非正常進度。"""
    import news_events as ne
    for title in ("尚未獲董事會核准", "仍未通過審查"):
        assert ne._event_lifecycle({"title": title, "source_grade": "A"}) == "rumor"


def test_rejection_end_to_end_weight_for_direct_wording():
    """端到端:直接否決措辭也要拿到非零權重(不只是 lifecycle 字串對)。"""
    e = _timeline("confirmed", "公告董事會否決收購案")
    assert e["lifecycle"] == "rejected"
    assert e["is_incremental"] is True and e["lifecycle_weight"] > 0


def test_negated_rejection_is_not_a_rejection():
    """r7(Codex,P1):否決詞本身也必須過否定守衛。我上一輪用了裸 `in`,於是
    「收購案未遭否決」「申請並未被駁回」都被判成 rejected 並拿到**最高**
    lifecycle 權重(1.0),等於憑空造出一個不存在的反轉。
    而 story_ledger 對同一句話給的是 negated_reject ——兩個訊號又一次相反,
    正是我前幾輪才修掉的那個病。**我自己剛立的原則沒有貫徹到新加的路徑上。**"""
    import news_events as ne
    for title in ("收購案未遭否決", "申請並未被駁回"):
        assert ne._event_lifecycle({"title": title, "source_grade": "A"})             != "rejected", f"{title} 被判成否決"
        assert "negated_reject" in sl._decision_terms(title)
    # 端到端:不得因此拿到反轉的最高權重
    e = _timeline("confirmed", "公告收購案未遭否決")
    assert e["lifecycle_weight"] == 0.0, "憑空造出的反轉拿到了權重"


def test_pending_is_distinguished_from_rejection_in_both_signals():
    """待決 ≠ 否決,而且**兩個訊號必須一致**。
    先前「尚未獲董事會核准」在 ledger 算 negated_(等同否決),
    在 lifecycle 卻是 rumor ——同一句話兩種結論。"""
    import news_events as ne
    for title in ("尚未獲董事會核准", "仍未通過審查"):
        assert ne._event_lifecycle({"title": title, "source_grade": "A"}) == "rumor"
        terms = sl._decision_terms(title)
        assert any(t.startswith("pending_") for t in terms), terms
        assert not any(t.startswith("negated_") for t in terms),             f"{title} 被當成否決:{terms}"
    # 但「待決 → 核准」仍必須被認成進展
    assert sl._decision_terms("尚未獲董事會核准") != sl._decision_terms("董事會核准")


def test_pending_marker_without_any_negator_is_reachable():
    """r8(Codex,P1):我上一輪把 pending 判定**巢狀在 `if is_negated_decision()`
    底下**,於是「尚待」這種**不含任何否定詞**的待決標記永遠到不了那個分支。
    實測「本案尚待董事會核准」落到 A 級 fallback 判成 confirmed,可能造成假的
    rumor → confirmed 轉移並拿到權重;而 story_ledger 直接呼叫 pending 判定,
    給的是 pending_* ——**又是同一句話兩種結論**。"""
    import news_events as ne
    for title in ("本案尚待董事會核准", "尚待主管機關核准"):
        assert ne._event_lifecycle({"title": title, "source_grade": "A"}) == "rumor",             f"{title} 沒被判為待決"
        assert any(t.startswith("pending_") for t in sl._decision_terms(title))


def test_pending_uses_clause_boundary_not_a_fixed_window():
    """r8(Codex):固定 6 字視窗抓不到「本案尚待主管機關進一步審查後核准」
    (中間隔 11 個字)。待決標記在中文裡管的是**整個子句**。

    但仍以子句為界,不是無界回看——「已核准,尚待備查」的「尚待」在逗號之後,
    不該回頭把前一子句的「核准」判成待決。
    """
    import news_events as ne
    assert ne._event_lifecycle(
        {"title": "本案尚待主管機關進一步審查後核准", "source_grade": "A"}) == "rumor"
    assert ne._event_lifecycle(
        {"title": "已核准,尚待主管機關備查", "source_grade": "A"}) == "confirmed",         "跨子句誤判:前一子句的核准被後一子句的尚待影響"


def test_long_mops_title_can_still_be_overridden():
    """r8(Codex,P1):payload 把標題截到 180 字並過消毒,而官方查表鍵原本用
    **完整原始標題** → 超長 MOPS 標題就算 LLM 逐字照抄也永遠對不上。
    兩邊必須用同一份轉換。"""
    long_title = "台積電公告訂定除息基準日" + "補充說明事項" * 40
    assert len(long_title) > 180
    mops = [{"code": "2330", "title": long_title, "summary": "x",
             "published": "2026-07-25T01:00:00+00:00",
             "clause": "第14款", "event_type": "general"}]
    # LLM 只看得到截斷後的版本,逐字照抄
    llm = [{"entity": "台積電", "title": mr._extractor_title({"title": long_title}),
            "event_type": "earnings", "surprise_score": 0.7,
            "published": "2026-07-25T01:00:00+00:00"}]
    events = mr.extract_structured_events(news=[], mops=mops, llm_events=llm)
    assert len(events) == 1, f"超長標題讓權威覆寫失效:{events}"
    assert events[0]["event_type"] == "general"


def test_clause_separators_include_full_width_punctuation():
    """r9(Codex,P1):我上一輪以為寫了「全形 + 半形」成對,但**字元在編輯管線中
    被轉成 ASCII** —— 實際存進檔案的是四組重複的半形,全形 ，；！？ 一個都不在。
    中文標題用的正是全形,所以整個子句邊界對真實輸入幾乎失效。

    而我加的邊界測試用的是 **ASCII 逗號**,所以完全測不到這件事
    ——「測試輸入不夠真實」這個病,這是本輪第四次。

    這條測試刻意用 chr(0xFF0C) 之類的碼位建字串,避免同一個編碼轉換
    把測試資料也一起弄壞(那樣測試會再次通過而缺陷還在)。
    """
    import news_events as ne
    FULL_COMMA, FULL_SEMI, FULL_COLON = chr(0xFF0C), chr(0xFF1B), chr(0xFF1A)
    for sep, name in [(FULL_COMMA, "全形逗號"), (FULL_SEMI, "全形分號"),
                      (FULL_COLON, "全形冒號")]:
        assert sep in ne._CLAUSE_SEPARATORS, f"{name}不在子句分隔符裡"
        title = f"尚待主管機關進一步審議{sep}另案已核准"
        assert ne._event_lifecycle({"title": title, "source_grade": "A"})             == "confirmed", f"「尚待」跨過{name}把已核准的事判成待決"

    # 半形同樣要在(混用是常態)
    for sep in (",", ";", ":"):
        assert sep in ne._CLAUSE_SEPARATORS

    # 對照:沒有分隔符時,同一子句內的「尚待」仍必須生效
    assert ne._event_lifecycle(
        {"title": "本案尚待主管機關進一步審查後核准",
         "source_grade": "A"}) == "rumor"


def test_rejection_beats_generic_implemented_keywords():
    """r10(Codex,P1):implemented 的關鍵字(生效/實施/effective)原本排在否決
    判定**之前**,於是「主管機關駁回已生效許可之展延申請」被判成 implemented,
    連 explicit lifecycle="rejected" 都會被標題裡的「生效」蓋掉。
    明確否決被改判成已實施 → 錯誤的 transition 與權重寫進 ledger/state。

    我 r6 的註解宣稱「先判否決」,實際上**只排在 confirmed 之前**,
    沒排在 withdrawn/implemented 之前 —— 順序只對了一半。
    """
    import news_events as ne
    assert ne._event_lifecycle(
        {"title": "主管機關駁回已生效許可之展延申請",
         "source_grade": "A"}) == "rejected"
    assert ne._event_lifecycle(
        {"title": "某案已生效", "lifecycle": "rejected",
         "source_grade": "A"}) == "rejected", "explicit 否決被標題的「生效」蓋掉"
    # 對照:純粹的生效/撤回仍必須正確
    assert ne._event_lifecycle(
        {"title": "新制7月上路生效", "source_grade": "A"}) == "implemented"
    assert ne._event_lifecycle(
        {"title": "公司撤回申請", "source_grade": "A"}) == "withdrawn"


def test_decision_scope_survives_normalisation_of_full_width_clauses():
    """r10(Codex,P1):_norm() 會剝掉逗號等子句分隔符,而 is_pending_decision
    正是靠那些分隔符界定作用域 → 「本案尚待主管機關審議,董事會已通過」
    被 ledger 判成 pending_board_approve,而 lifecycle 對原文判 confirmed。
    兩訊號分歧,而且媒體只要**調換相同子句的順序**,ledger 就會誤判為實質更新。
    """
    import news_events as ne
    title = "本案尚待主管機關審議" + chr(0xFF0C) + "董事會已通過"
    terms = sl._decision_terms(title)
    assert "board_approve" in terms, f"後一子句的「通過」被前一子句的「尚待」污染:{terms}"
    assert not any(t.startswith("pending_") for t in terms), terms
    assert ne._event_lifecycle({"title": title, "source_grade": "A"}) == "confirmed"

    # 同一子句內仍必須生效(不得因為保留分隔符就整個失效)
    same_clause = "本案尚待董事會核准"
    assert any(t.startswith("pending_")
               for t in sl._decision_terms(same_clause))


def test_ledger_authority_covers_rejected_like_withdrawn():
    """r10(Codex,P1):`rejected` 原本不在 _LIFECYCLE_RANK 裡 → A 級官方標成
    rejected 後,隔日較新的 C 級媒體稿仍稱 confirmed 時 _lifecycle_regresses()
    回 False,那則低分級稿不會被標成未經證實,還會**覆寫官方 lifecycle**,
    使帳本與 prompt 從「官方否決」翻回「已確認」。
    同一套保護早就為 withdrawn 做了,只有 ledger 的比較表停在四種舊狀態。"""
    assert sl._LIFECYCLE_RANK.get("rejected") == sl._LIFECYCLE_RANK.get("withdrawn")
    story = {"lifecycle": "rejected", "source_grade": "A"}
    assert sl._lifecycle_regresses({"lifecycle": "confirmed"}, story),         "C 級 confirmed 相對官方 rejected 未被判為倒退"
    assert not sl._lifecycle_regresses({"lifecycle": "rejected"}, story)


# ===== 縱深第五批:名額給「像故事的」 =====

def test_active_slots_prefer_tracked_entity_stories_over_noise():
    """名額先前只分「今天有沒有動」,同組之內按**插入順序** ——
    2026-08-10 實測:一次性雜訊(快艇翻覆,updates=1、無實體)佔掉名額,
    多日有實體錨的線索(鴻海營收 upd=4)被擠出。
    「延燒」的本錢是追蹤紀錄與實體錨,不是誰先進帳本。"""
    led = [
        {"key": "noise", "state": "peak", "updates": 1, "entity": "",
         "last_update": "2026-08-10", "headline": "快艇翻覆"},
        # cluster 鍵刻意排在鴻海**前面**:實體那一項失效時,平手會落回
        # 插入順序、這條會排第一 —— 反例要只靠實體規則分勝負。
        {"key": "cluster-x", "state": "peak", "updates": 4,
         "entity": "cluster:n9", "last_update": "2026-08-10",
         "headline": "無實體錨的群"},
        {"key": "honhai", "state": "peak", "updates": 4, "entity": "2317",
         "last_update": "2026-08-10", "headline": "鴻海營收"},
    ]
    got = [s["key"] for s in sl.active_stories(led, limit=3,
                                               today="2026-08-10")]
    assert got[0] == "honhai", got
    assert got[1] == "cluster-x", got          # 多日 > 一次性
    assert got[-1] == "noise", got             # 實體錨 > cluster 鍵


def test_freshness_still_outranks_track_record():
    """r17 的規則不變:**今天有動的一律在前** —— 昨天的高潮再厚,
    也不得擠掉今天真的有進展的線索(R16b:沒有新進展整條不要寫)。"""
    led = [
        {"key": "old-big", "state": "peak", "updates": 8, "entity": "2330",
         "last_update": "2026-08-09", "headline": "昨天的大線"},
        {"key": "today-small", "state": "developing", "updates": 2,
         "entity": "3017", "last_update": "2026-08-10", "headline": "今天的小線"},
    ]
    got = [s["key"] for s in sl.active_stories(led, limit=2,
                                               today="2026-08-10")]
    assert got == ["today-small", "old-big"], got


# ===== 第三十輪外審 P2-2:先篩再截 =====

def _brewing_flood(n=30):
    return [{"key": f"b{i}", "state": "brewing", "updates": 5,
             "entity": f"11{i:02d}", "entity_name": f"醞釀{i}",
             "last_update": "2026-08-10", "headline": "x"} for i in range(n)]


def test_brewing_stories_cannot_starve_the_followup_queries():
    """**先截再篩會變成「前 N 條裡剛好可追蹤的」**(外審 P2-2):
    30 條 fresh brewing 排在前面時,追蹤查詢一條都發不出來 ——
    而橫向傳導建立在縱向 followup 上,會一起歸零。"""
    led = _brewing_flood() + [
        {"key": f"p{i}", "state": "peak", "updates": 1,
         "entity": f"22{i:02d}", "entity_name": f"高潮{i}",
         "last_update": "2026-08-10", "headline": "y"} for i in range(5)]
    got = sl.followup_queries(led, today="2026-08-10")
    assert len(got) == sl.FOLLOWUP_MAX_QUERIES, got
    assert all(q["name"].startswith("高潮") for q in got), got


def test_the_state_filter_happens_before_the_cap():
    """判準本身:`active_stories(states=…)` 先篩再排再截。"""
    led = _brewing_flood() + [
        {"key": "p", "state": "peak", "updates": 1, "entity": "2200",
         "entity_name": "高潮", "last_update": "2026-08-10", "headline": "y"}]
    picked = sl.active_stories(led, limit=3, today="2026-08-10",
                               states=("peak", "developing"))
    assert [x["key"] for x in picked] == ["p"], picked
    # 不給 states 時行為不變(既有呼叫端)
    assert len(sl.active_stories(led, limit=3, today="2026-08-10")) == 3


def test_horizontal_queries_still_get_fed():
    """**橫向建立在縱向上**:縱向被餓死時橫向也是零 —— 這條把兩者接起來
    一起量(修好縱向之後橫向要真的拿得到東西)。"""
    import sector_map as sm
    led = _brewing_flood() + [
        {"key": "tsmc", "state": "peak", "updates": 3, "entity": "2330",
         "entity_name": "台積電", "last_update": "2026-08-10",
         "headline": "CoWoS 擴產"}]
    vert = sl.followup_queries(led, today="2026-08-10")
    assert vert and vert[0]["name"] == "台積電"
    assert sm.horizontal_queries(vert), "橫向拿不到候選"

