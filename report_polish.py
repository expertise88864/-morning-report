"""信件內容的確定性整理(2026-11-04 使用者看實信後逐項要求)。

指令不是守衛:用語統一、段落順序與編號、昨天寫過的舊聞、已公布的財報,都由 Python 決定。
只讀昨日存檔、不做網路呼叫;呼叫端各自 try,任何失敗退回原值 —— 晨報不可斷。
"""
from __future__ import annotations

import datetime as dt
import gzip
import html as htmllib
import re

_TERMS = re.compile("荷莫茲|霍爾木茲")
#: 模型自己造的詞,沒讀過前幾封信的人看不懂(12-31 實信的標題「台股單點撐盤今早要補上擴散」)
_COINED = {"單點撐盤": "單靠一檔撐盤", "單點作價": "單靠一檔拉抬", "單點支撐": "單一檔的支撐"}
_HEADING = re.compile(r"(?m)^(?=#{1,3}\s*[一二三四五六七八九十]+(?:之[一二三四五六七八九十]+)?、)")


def normalize_terms(text: str) -> str:
    """同一個地名全信一種寫法(實信:同一條裡「荷姆茲」「荷莫茲」並存)。"""
    text = _TERMS.sub("荷姆茲", str(text or "")).replace("自行了斷", "自行了結")   # 11-07 實信
    for said, plain in _COINED.items():
        text = text.replace(said, plain)
    text = re.sub(r"(?<=\d)(?=(?:我們寫|本報問))", " ", text)
    text = _INDEX_CENTS.sub(lambda m: f"{float(m[0].replace(',', '')):,.0f}", text)   # 12-25:「37,888.74 點」與表格的 37,889 並列
    text = _BROKEN_BOLD.sub(r"\1", text)   # 11-10 實信:「**國巨*（2327…」粗體符號外露
    import source_placement   # 11-12 使用者:來源連結放段尾,不夾在句子中間
    return source_placement.last(_NO_STOP.sub("。", text))   # 11-10 實信:結論末句沒句號就接「主要風險」


_INDEX_CENTS = re.compile(r"(?<![\d,.])\d{2},\d{3}\.\d{1,2}(?=\s*點)")
_BROKEN_BOLD = re.compile(r"(?m)^(\s*(?:[-*]\s+)?\*\*[^*\n]{1,40})\*(?=[（(])")
_NO_STOP = re.compile(r"(?<=[\u4e00-\u9fff0-9%）)])(?=\n>?\s*\*\*主要風險\*\*)")


def order_sections(text: str) -> str:
    """七之四固定排在七之二後面(實信:11-03 在信末、11-04 在七之二後,位置由模型決定)。"""
    parts = _HEADING.split(str(text or ""))
    delta = next((p for p in parts if re.match(r"#{1,3}\s*七之四、", p)), None)
    anchor = next((i for i, p in enumerate(parts) if re.match(r"#{1,3}\s*七之二、", p)), None)
    if delta is None or anchor is None:
        return text
    parts.remove(delta)
    block = delta if delta.endswith("\n") else delta + "\n\n"
    parts[anchor] = parts[anchor] if parts[anchor].endswith("\n") else parts[anchor] + "\n\n"
    parts.insert(anchor + 1, block)
    return "".join(parts).rstrip("\n") + ("\n" if str(text).endswith("\n") else "")


_GRADE_NOTE = ('<div style="font-size:13px;line-height:1.6;color:#5b6675;margin:0 0 8px;">'
               "※ 把握＝對這個判斷的信心。標「未核實」的數字＝在引用的新聞、行情與官方營收財報裡都對不到。</div>")
_TECH_H = re.compile(r"(<h[1-6]\b[^>]*>\s*科技(?:板塊脈動)?(?:(?!</h[1-6]>).)*</h[1-6]>)", re.S)


def display_pass(html: str) -> str:
    """只用在寄出去的那份(存檔與跨日回顧靠內部段落名,外審 PR #41):標題去掉編號、換掉寫稿用語、
    補「把握」與「未核實」的說明。失敗就寄原信。"""
    try:
        import brief_blocks
        import mail_design
        out = brief_blocks.plain_headings(str(html or ""))   # 2026-12-22 新版:隱藏過的段落讓編號跳號,標題改不編號
        out = out.replace("新聞清單", "新聞")
        return mail_design.apply(_TECH_H.sub(lambda m: m[1] + _GRADE_NOTE, out, count=1))
    except Exception as exc:  # noqa: BLE001 - 晨報不可斷
        print(f"::warning::display_pass_failed:{type(exc).__name__}", flush=True)
        return html


#: 值得列出的賽事(WTA 1000、500 與年終賽)。不改 _tennis_tier 的級別標籤:同城市 ATP 級別常不同(外審 PR #41)。
_TENNIS_NOTABLE = ("finals", "wuhan", "beijing", "china open", "dubai", "doha", "qatar", "brisbane", "abu dhabi", "adelaide",
                   "linz", "charleston", "stuttgart", "queen's", "berlin", "bad homburg", "eastbourne", "washington",
                   "dc open", "seoul", "ningbo", "tokyo", "pan pacific", "strasbourg", "monterrey", "merida", "mérida")


def notable_tennis(name) -> bool:
    low = str(name or "").lower()
    return any(k in low for k in _TENNIS_NOTABLE)


def twse_session_pct(get, expected_close=None) -> float | None:
    return twse_session(get, expected_close)[0]


def twse_session(get, expected_close=None) -> tuple[float | None, float | None]:
    """上一交易日加權漲跌與**全市場**成交金額(億;11-10 實信:卡片只加總普通股,7,929 億 vs 官方 8,770 億)。
    漲跌,用證交所官方的漲跌點數。不能拿 Yahoo 歷史的最後兩筆算:Yahoo 少一天時
    最後一筆會被改成證交所收盤,前一筆就差了兩天(11-05 實信:-0.83% 寫成 -4.39%)。
    查不到或收盤對不上就回 None,廣度卡不顯示。"""
    try:
        response = get("https://openapi.twse.com.tw/v1/exchangeReport/FMTQIK", timeout=15,
                       headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
        row = response.json()[-1]
        close = float(str(row["TAIEX"]).replace(",", ""))
        change = float(str(row["Change"]).replace(",", "").replace("+", ""))
        if expected_close and abs(close - float(expected_close)) / close > 0.005:
            return None, None
        pct = change / (close - change) * 100
        value = float(str(row.get("TradeValue") or "").replace(",", "") or 0) / 1e8
    except Exception as exc:  # noqa: BLE001 - 少一個數字不可讓晨報斷
        print(f"[report-polish] 加權漲跌查詢失敗: {type(exc).__name__}", flush=True)
        return None, None
    return (round(pct, 2) if abs(pct) <= 11 else None), (round(value) if value > 0 else None)


def big_move_line(pct: float | None, breadth: dict | None, when: str = "昨日") -> str:
    """大波動日今日結論的第一句由程式寫,模型漏寫也看得到(11-06 實信:跌 3.20% 結論沒寫)。"""
    if not big_move_rule(pct, breadth):
        return ""
    ratio = (breadth or {}).get("advance_ratio")
    parts = ([f"加權 {pct:+.2f}%"] if pct is not None else []) + ([f"上漲家數{'僅佔' if ratio < 40 else '佔'} {ratio:.1f}%"] if ratio is not None else [])   # 11-10:大漲日不寫「僅」
    return f"{when}台股大幅波動:" + "、".join(parts) + "。"


_T86_RETRIED: list = []


def twice(fetch):
    """同一天的資料抓兩次,第二次的錯誤照丟。"""
    try:
        return fetch()
    except Exception as exc:  # noqa: BLE001 - 再試一次
        print(f"[twse] 第一次失敗,同一天再試一次:{type(exc).__name__}", flush=True)
        return fetch()


def wait_once_for_t86(host_stats: dict | None = None, seconds: int = 180) -> bool:
    """法人資料全端點失敗時整班只等一次(11-06 實信:06:08 異常、之後恢復)。測試環境不等。"""
    import os
    import time
    if _T86_RETRIED or os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    _T86_RETRIED.append(True)
    print(f"[twse] T86 全端點失敗,{seconds} 秒後重試一次", flush=True)
    time.sleep(seconds)
    # 同主機連續失敗 4 次會熔斷,不重設的話等完也連不到伺服器(外審 PR #44)。整班只重設這一次。
    for host in ("www.twse.com.tw", "openapi.twse.com.tw"):
        if host in (host_stats or {}):
            host_stats[host]["streak"] = 0
    return True


def taiex_card_text(pred: dict | None, pct: float | None) -> str:
    """廣度卡第一句:昨日加權收盤與漲跌(實信:跌 3.6% 的隔天,信裡找不到這個數字)。"""
    close = (pred or {}).get("last_close")
    if pct is None or not close:
        return ""
    color = "#dc2626" if pct > 0 else "#16a34a" if pct < 0 else "#64748b"
    return f'加權指數 <b>{close:,.0f}</b> <b style="color:{color};">{pct:+.2f}%</b><br>'


def once(card: str, line: str, table: str) -> str:
    """行情表已經有加權指數時,漲跌家數下面不再寫一次(2026-12-28 使用者同意);表裡沒有就保留。"""
    return card.replace(line, "", 1) if line and "<td>加權指數</td>" in table else card


def price(value) -> str:
    """「37988.0」「2265.72」→「37,988」「2,265.72」;不是數字就原樣。"""
    return f"{value:,.2f}".rstrip("0").rstrip(".") if isinstance(value, (int, float)) else str(value)


def breadth_label(ratio: float) -> tuple[str, str]:
    """(顏色, 說法)。12-25 實信:上漲 660 檔、下跌 323 檔(59.8%)被寫成「窄幅(少數股撐盤)」。"""
    if ratio >= 60:
        return "#dc2626", "普漲（強勢）"
    if ratio <= 40:
        return "#16a34a", "普跌（弱勢）"
    if 45 <= ratio <= 55:
        return "#64748b", "多空均衡"
    return ("#dc2626", "漲多跌少") if ratio > 55 else ("#16a34a", "跌多漲少")


def big_move_rule(pct: float | None, breadth: dict | None, when: str = "昨日") -> str:
    """大波動日才加的寫稿規則:結論要交代,不可淡化。門檻由 Python 判,不交給模型。"""
    ratio = (breadth or {}).get("advance_ratio")
    big = (pct is not None and abs(pct) >= 2) or (ratio is not None and (ratio <= 20 or ratio >= 80))
    if not big:
        return ""
    move = "、".join(([f"加權 {pct:+.2f}%"] if pct is not None else [])
                    + ([f"上漲佔比 {ratio:.1f}%"] if ratio is not None else []))
    return (f"\n  ⚠ {when}台股大幅波動({move}):「今日結論」必須寫出這個幅度與主因,"
            "「十、台灣本地動態」第一條交代哪些族群領漲或領跌。原因只能引用新聞或行情資料,查不到就寫"
            "「新聞未見單一原因」;不可用「不是全面崩潰」這類說法淡化。")


#: 財報日曆(yfinance)的代號 → 新聞裡的寫法。
_EARNINGS_NAMES = {"NVDA": "NVDA|輝達|NVIDIA", "AAPL": "AAPL|蘋果|Apple", "MSFT": "MSFT|微軟|Microsoft",
                   "AVGO": "AVGO|博通|Broadcom", "TSLA": "TSLA|特斯拉|Tesla", "AMD": "AMD|超微",
                   "GOOGL": "GOOGL|Alphabet|谷歌|Google", "META": "Meta", "MU": "美光|Micron", "QCOM": "QCOM|高通|Qualcomm"}
_RESULT = re.compile(r"財報|營收|EPS|earnings|results", re.I)
#: 和預期比較的說法本身就是結果;單純的年增、季增還要排除「預期」「預估」(那可能是預估值)。外審 PR #41
_COMPARED = re.compile(r"符合|超預期|超出|超越|優於|不如|低於|擊敗|\bbeats?\b|\bmiss(?:es)?\b|\btops?\b", re.I)
_GROWTH = re.compile(r"年增|季增")
_FORECAST = re.compile(r"預期|預估|看好|料將|estimate|expect|forecast", re.I)
_PREDICT = re.compile(r"預估|看好|料將|estimate|expect|forecast", re.I)
_WILL = re.compile(r"將|可望|有望|恐|或|能否|to\s*$", re.I)
_FUTURE = re.compile(r"將公布|將於|今晚|今夜|明晚|明日|前瞻|即將|本週|下週|登場|預告|等待|ahead of|preview|before earnings|will report", re.I)


def _has_result(title: str) -> bool:
    """標題看得出已公布才算。預測動詞管到後面整個標題;「預期」常只是比較基準,只看同一子句。
    判斷不了就當沒公布:行事曆多留一筆舊事件,傷害小於漏掉還沒公布的財報(外審 PR #41)。"""
    for compared in _COMPARED.finditer(title):
        before = title[:compared.start()]
        clause = re.split(r"[,，;；:：、。!！?？]", before)[-1]
        if not _PREDICT.search(before) and "預期" not in clause and not _WILL.search(clause[-3:]):
            return True
    return bool(_GROWTH.search(title)) and not _FORECAST.search(title)


def drop_reported_earnings(events: list, news: list, today: dt.date) -> list:
    """實信:七段已寫 AMD 財報大漲,風險事件還列「11/04 盤後 AMD 財報」。
    只拿掉今明兩天、新聞標題已看得出結果的那一筆;預告型標題不算。"""
    out = []
    for ev in events or []:
        ticker = str(ev.get("title") or "").removesuffix(" 財報")
        names = _EARNINGS_NAMES.get(ticker)
        near = isinstance(ev.get("date"), dt.date) and ev["date"] <= today + dt.timedelta(days=1)
        if names and near and any(
                re.search(rf"(?<![A-Za-z])(?:{names})(?![A-Za-z])", t) and _RESULT.search(t)
                and not _FUTURE.search(t)
                and _has_result(t)
                for t in (str(n.get("title") or "") for n in news or [])):
            continue
        out.append(ev)
    return out


#: 分析段落之後的區塊(排名標題依分數有兩種;排名可能整段缺席):之後是行情、體育,不能拿來比對。
_ANALYSIS_ENDS = ("台股關注名單", "台股波段觀察", "台股客觀關注", "近 5 日資金輪動", "個股排名", "Podcast 重點", "體育快訊", "在地快訊")


def _without_tables(raw: str) -> str:
    return re.sub(r"<!--NUM_START-->.*?<!--NUM_END-->", "", raw, flags=re.S)   # 深度解讀後面的行事曆與市場數字


def written(raw: str) -> list:
    """一封存檔信的分析段落(純文字);找不到終點就回空,寧可少擋。"""
    text = htmllib.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</(?:p|li|div|tr|h\d)>", "\n", _without_tables(raw))))
    start = text.find("昨夜三大重點")
    ends = [i for i in (text.find(m, start) for m in _ANALYSIS_ENDS) if i > 0]
    body = text[start:min(ends) if ends else 0] if start >= 0 else ""
    return [p.strip() for p in body.split("\n") if len(p.strip()) >= 40]


def load_previous(directory, today: dt.date, lookback_days: int = 4) -> dict:
    """前一封信寫過什麼:連結 + 分析段落(不含行情表與個股卡,那些數字每天都會再出現)。
    週日綜合信沒有分析段落:連結留著,再往前找到週六那封,不然週一會重寫週六寫過的新聞。"""
    import headlines_only
    seen: dict = {}
    for back in range(1, lookback_days + 1):
        path = directory / f"{today - dt.timedelta(days=back)}.html.gz"
        if not path.exists():
            continue
        raw = _without_tables(headlines_only.without(gzip.open(path, "rt", encoding="utf-8").read()))
        links = [htmllib.unescape(u) for u in re.findall(r'href="([^"]+)"', raw)]
        seen = {"links": seen.get("links", []) + links, "paragraphs": written(raw)}
        if seen["paragraphs"]:
            break
    return seen


_DOME = re.compile(r"超巨蛋|台中大巨蛋|台中巨蛋")
_DOME_BIG = re.compile(r"動工|開工|完工|啟用|開幕|停工|解約|流標|追加|變更|延宕|延期|延後|提前|上修|下修|超支|縮減|暫停|取消")


def _minor_dome_news(item: dict) -> bool:
    """11-06 使用者:超巨蛋沒有其他大消息不用寫(實信連兩天寫簽約)。有實質進展才留。"""
    title = str(item.get("title") or "")
    return bool(_DOME.search(title)) and not _DOME_BIG.search(title)


def fresh_news(news: list, previous: dict | None, today=None) -> list:
    """實信:創意 EPS 上修、BDI 2,648 點連兩天都寫。同一則連結,或 `news_slots.Told` 認得是同一件事
    就算昨天寫過;後續有新數字的報導不受影響。"""
    import news_slots
    import news_staleness   # 11-10:標題的資料月份太舊(11 月還在講 8 月銷量)不當新消息
    news = news_staleness.fresh([n for n in news or [] if not _minor_dome_news(n)], today)
    if not previous:
        return news
    links = set(previous.get("links") or [])
    before = news_slots.Told(previous.get("paragraphs") or [])

    def told(item: dict) -> bool:      # 英文事件附的中文報導寫過,也算寫過(外審 PR #129)
        if str(item.get("link") or item.get("url") or "") in links or (item.get("zh") and told(item["zh"])):
            return True
        return before.told(str(item.get("title") or ""), str(item.get("summary") or ""))

    kept = [n for n in news or [] if not told(n)]
    print(f"[report-polish] 昨日已寫過的新聞略過 {len(news or []) - len(kept)} 則", flush=True)
    return kept


#: 名字後面還接著這些字就是另一款模型(K3.2 與 K3.2 Flash)。
_OTHER_MODEL = r"(?![A-Za-z0-9]|\.\d|[\s\-]*(?:flash|pro|mini|max|lite|turbo|coder|thinking|ultra|nano|preview|helium)\b)"


def fresh_model_rows(rows: list, previous: dict | None) -> list:
    """OpenRouter 近 14 日新模型每天都在清單上;昨天寫過的那一筆不再給。"""
    text = "\n".join((previous or {}).get("paragraphs") or [])

    def told(row) -> bool:
        # 目錄寫 `anthropic/claude-opus-5.6`,信裡寫「Claude Opus 5.6」:去掉廠商名,連字號、點與空白都當成同一種(12-27,同一價格報了五天)
        match = re.search(r"上架\s+(\S+?):", str(row))
        parts = [re.escape(p) for p in re.split(r"[\-_.]+", match[1].split("/")[-1]) if p] if match else []
        return bool(parts) and bool(re.search(r"[\s\-_.·]*".join(parts) + _OTHER_MODEL, text, re.I))
    return [r for r in rows or [] if not told(r)]


def daily_chart(quotes: dict | None, report_date: str = "") -> str:
    """「值得留意」那一句:今天的值取自本班行情,歷史取自 quotes["HISTORY"]。失敗回空字串。"""
    try:
        import html

        import daily_chart as chart
        q = quotes or {}
        pcr = q.get("TAIFEX_PCR") or {}
        session = str(q.get("LAST_TRADING_SESSION") or "").replace("-", "")
        pcr_fresh = bool(session) and str(pcr.get("date") or "").replace("-", "").replace("/", "") == session
        today = {"date": str(report_date)[:10], "target_session_date": str(q.get("TARGET_SESSION") or "")[:10],
                 "taifex_foreign_oi": (q.get("TAIFEX_OI") or {}).get("foreign_oi_net"),
                 "vix": ((q.get("MACRO") or {}).get("VIX") or {}).get("close"),
                 "usdtwd": q.get("USDTWD"), "usdtwd_stale": bool(q.get("USDTWD_STALE")),
                 "actual_taiex_prev_close": (q.get("TAIEX_PRED") or {}).get("last_close"),
                 # 選擇權資料日期要等於上一交易日才算今天的值(與存歷史時同一條規則)
                 "txo_pc_oi_ratio": pcr.get("pc_oi_ratio") if pcr_fresh else None}
        return chart.render(chart.pick(q.get("HISTORY") or [], today), html.escape)
    except Exception as exc:  # noqa: BLE001 - 少一句話不可讓晨報斷
        print(f"::warning::daily_chart_failed:{type(exc).__name__}", flush=True)
        return ""
