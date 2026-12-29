"""顯示前過濾不相關與重複的新聞;規則保守、不呼叫模型。"""
import re
import unicodedata
from difflib import SequenceMatcher


#: 個人討論貼文不是新聞(2026-10-28:「2891 中信金 - 富邦現金股利… - 股市爆料同學會 - CMoney」成了中信金新聞卡)。
_FORUM = re.compile(r"股市爆料同學會|[-－–]\s*(?:PTT|批踢踢|Dcard|Mobile01)[^-－–]*$", re.I)


def forum_post(title: str) -> bool:
    return bool(_FORUM.search(str(title or "")))


def without_forum_posts(news: list | None, today=None) -> list:
    """討論區貼文、與標題日期已過期的舊聞都不進分析(兩條生成路徑共用的入口)。"""
    return [n for n in news or [] if not (isinstance(n, dict) and (
        forum_post(n.get("title")) or (today is not None and stale_title_date(n.get("title"), today))))]


def current_inputs(news: list | None, quotes: dict | None, today, universe=None) -> tuple[list, dict]:
    """主新聞與兩個補充池(研究用新聞、AI 模型新聞)一起濾 —— 特化證據包與備援提示詞
    都會另外讀補充池,只濾主清單的話舊聞會從那裡回來(PR #31 外審)。回傳 quotes 的淺拷貝。
    觀測站的例行小額公告(取得設備、增資子公司…)也在這裡拿掉(使用者 2026-10-29);
    生技公司沒有新藥／藥證／解盲這類重大進展的新聞與公告也不進(使用者 2026-10-30)。"""
    import announcement_filter as af
    import typhoon_staleness
    q = dict(quotes or {})
    old_typhoon = typhoon_staleness.drop(q, today)   # 舊颱風的停班課、路徑被重新收錄(11-24 實信)
    caps, kinds = af.market_caps(universe), af.industries(universe)

    def keep(rows):
        return [n for n in without_forum_posts(rows, today) if not old_typhoon(n) and not af.biotech_minor(n, kinds)
                and not (str(n.get("source") or "") == "MOPS" and af.routine(n, caps))]
    if isinstance(q.get("NEWS_RESEARCH_SOURCES"), list):
        q["NEWS_RESEARCH_SOURCES"] = keep(q["NEWS_RESEARCH_SOURCES"])
    if isinstance(q.get("AI_MODELS"), dict) and isinstance(q["AI_MODELS"].get("news"), list):
        q["AI_MODELS"] = dict(q["AI_MODELS"], news=keep(q["AI_MODELS"]["news"]))
    if isinstance(q.get("TW_MOPS"), list):
        q["TW_MOPS"] = [m for m in q["TW_MOPS"]
                        if not (isinstance(m, dict) and (af.routine(m, caps) or af.biotech_minor(m, kinds)))]
    return keep(news), q


#: 標題自己寫的日期早於報告日這麼多天,就是被重新收錄的舊聞(週五→週一是 3 天,留餘裕)。
STALE_TITLE_DAYS = 5
_TITLE_DAY = re.compile(r"(?:(?<!\d)(\d{1,2})月|(?<![\d/]))(\d{1,2})日(?!起)")
_FUTURE = re.compile(r"將|預計|預定|訂於|即將|起跑|登場")
#: 「N 日」不是日期的寫法:期間(近5日、連3個交易日)與技術指標(20日移動平均線、60日新高;PR #31 外審)。
_NOT_A_DATE = re.compile(
    r"(?:近|連|前|後|第|每|逾|約|過去|最近|未來|上)\s*\d{1,2}\s*個?(?:交易)?日"
    r"|\d{1,2}\s*個?(?:交易)?日\s*(?:移動|平均|均|線|[KkＫ]|RSI|KD|MACD|乖離|內|來|以來|新高|新低|高點|低點"
    r"|漲幅|跌幅|累計|累積|前|後)", re.I)   # 「5日後上市」「3日前公告」是相對期間


def stale_title_date(title, today) -> bool:
    """「薔琵颱風24日颱風假資訊…」(10-29 收到、RSS 發布時間是 10-28):標題日期 5 天前 → 舊聞。"""
    import datetime as dt
    import typhoon_staleness
    text = str(title or "")
    m = _TITLE_DAY.search(text)
    if not m or typhoon_staleness.another_subject(text) or _FUTURE.search(text) or _NOT_A_DATE.search(text):
        return False
    try:   # 只認同年內「已經過去」的日期;比今天晚的一律當作還沒發生(「聯發科30日法說」)
        event = dt.date(today.year, int(m[1] or today.month), int(m[2]))
    except ValueError:
        return False
    # 寫了月份但遠在兩個月前:可能是明年的公告(「1月3日開始交易」),不猜
    return STALE_TITLE_DAYS <= (today - event).days <= 60


def relevant(label: str, title: str) -> bool:
    # A stock discussion repost is not local reporting, even with a ticker prefix.
    if forum_post(title) or re.search(r"-\s*Facebook\s*$", title):   # 社群貼文不是在地報導(11-28 實信)
        return False
    if re.match(r"^\s*討論牆\s*[|｜]", title):
        return False
    if label == "建商動態" and re.search(r"[【\[].*分享[】\]]", title):
        return False
    if label in {"建商動態", "房市", "建設"} and re.search(r"裝修案例|裝修.*效果圖|室內設計.*案例", title):
        return False
    required = {
        "醫界追蹤": r"醫院|醫療|急診|醫師|護理|衛福|健保|病患|病床|等床",
        "彰基/中國醫": r"彰基|彰化基督教|中國醫|中醫大|醫院|醫學|醫療|醫師|護理|病",   # 12-27 實信:新社花海
        "房市": r"房|屋|宅|建案|建商|推案|地王|地價|重劃|土地|不動產|坪|租金|租屋|貸款|限貸|都更|社宅",   # 12-27:科博館週年
        "疫情": r"疫|病|感染|確診|群聚|登革|茲卡|流感|諾羅|結核|疾管|食物中毒|食品中毒|腹瀉",   # 12-29:市議員專訪混進來
        "交通異動": r"路|道|車|橋|[台臺]\s?\d|國\s?\d|捷運|高鐵|[台臺]鐵|交通|公車|轉運|匝道|號誌",   # 12-30:機關辦公大樓動土
        "學區/文教": r"學校|學區|中學|高中|國中|國小|教育|招生|入學|校園|明道|葳格",
    }
    if label in required and not re.search(required[label], title):
        return False
    # 11-03、11-04 實信:毒駕爭議、政治人物參香混進「建設」。只排除已知雜訊,不用白名單(會擋掉真的建設案)
    if label == "建設" and re.search(r"選戰|造勢|競選|後援會|參香|輔選|力挺|毒駕|酒駕|役男|就任|就職|宣誓|卸任|交接", title):
        return False
    if label == "產業/科技" and not re.search(
            r"產業|科技|半導體|晶圓|園區|中科|工業|企業|廠|投資|招商|製造|研發|供應鏈|產線|(?<![A-Za-z])AI(?![A-Za-z])",
            title, re.I):
        return False
    return True


def title_key(title: str) -> str:
    # Strip RSS publisher suffix only; retain all words, numbers and negations.
    title = re.split(r"\s+-\s+", title)[0]
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", title))


def unique(rows: list[dict]) -> list[dict]:
    out, seen = [], set()
    for row in rows:
        # A discussion wrapper is not a second independent news source.
        if re.match(r"^\s*討論牆\s*[|｜]", str(row.get("title") or "")):
            continue
        key = title_key(str(row.get("title") or ""))
        if key and not any(duplicate(key, old) for old in seen):
            out.append(row)
            seen.add(key)
    return out


def duplicate(left: str, right: str) -> bool:
    if left == right:
        return True
    # Near matches require a shared distinctive quotation and stable qualifiers.
    quotes = set(re.findall(r"「([^」]{5,})」", left))
    if not quotes.intersection(re.findall(r"「([^」]{5,})」", right)):
        return False
    guard = r"\d+(?:\.\d+)?|不|未|無|否認|駁斥|澄清|傳出|證實|擬|可能|確定"
    return (re.findall(guard, left) == re.findall(guard, right)
            and SequenceMatcher(None, left, right, autojunk=False).ratio() >= .88)
