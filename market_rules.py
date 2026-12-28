"""現在生效的市場規則:平盤以下能不能放空(2026-12-28 使用者同意)。

證交所每天公布「平盤下得融(借)券賣出之證券名單」。2026-11-23 起全部上市股票都標「*」(禁止);平常只有前一天
大跌的那幾檔有標(11/20 大跌隔天也只有 56%)。限空期間融券、借券變少是規則造成的,不能寫成空方回補或軋空。
只讀今天與上一個交易日兩份名單;讀不到就整行不寫,不沿用舊狀態。不進計分與預測。
"""
from __future__ import annotations

import re

URL = "https://www.twse.com.tw/rwd/zh/marginTrading/TWT92U?response=json&date="
ALL, LIFTED = 0.95, 0.60
#: 市場整體的融券借券數字;「某位投資人回補自己的空單」是他的操作,不受這條規則影響(12/23 實信)
_SHORT = re.compile(r"融券|借券|放空(?:餘額|意願|量|金額|張數|比)|空單餘額")
_WRONG = re.compile(r"回補|軋空|認輸|放空意願|看空的?(?:人|力道)[^。]{0,6}(?:減|少)|轉多")
#: 說「不能這樣解讀」的句子是對的,不刪
_DENIED = re.compile(r"不能|不可|不得|不應|不宜|不要|不代表|不等於|不表示|不算|不是|並非|並不|無法|未必|難以|別[把將]")
_HEAD = re.compile(r"\s*(?:[-*•]\s+|#+\s+|\d+[.、]\s*)?(?:\*\*[^*\n]+(?:[：:]\*\*\s*|\*\*(?:[：:]\s*|\s+)))?")      # 粗體後面有冒號或空白才是標題
#: 錯誤標題後面的話逐個分句看,只有看得出是已經發生的紀錄(有數字、有過去的時間或買賣超、沒有猜測)才留。分不出來的一律不留
_FIGURE = re.compile(r"\d\s*(?:%|％|億|萬|張|點|元|檔|家|倍)")
_RECORD = re.compile(r"昨|上[週周]|前一?[日天]|\d+/\d+|當天|收[盤在漲跌高低]|買超|賣超")
_MEASURED = re.compile(r"^(?!.*[再續仍還攻]).*(?:[漲跌升降增減買賣收]|成交|反彈|回落)")
_GUESS = re.compile(r"[偏看翻做轉利][多空]|有利|不利|樂觀|悲觀|後市|支撐|可[能望以再續期]|有望|或[許將有可會]|恐[怕將會慌]|預[期估計測料]|估計|推估|料[將會]|若|如果|"
                    r"將(?!近)|會(?:漲|跌|反彈|續|再|轉|走|上|下|有|更)|應[會該可]|看[好壞漲跌向到]|[上下]看|看\s*\d|想像|有機會|目標價|今[天日]|明[天日]|[本下][週周]|接下來|未來")
_FUTURES = re.compile(r"期貨|台指|期指|未平倉|口")


def _day(get, day: str) -> dict:
    """`{"share", "n", "etf"}`:四碼股票裡禁止平盤下放空的比例、檔數,以及 0050 有沒有被禁。日期對不上回空字典。"""
    data = get(URL + day.replace("-", ""), timeout=15, headers={"User-Agent": "Mozilla/5.0"}).json()
    if data.get("stat") != "OK" or str(data.get("date")) != day.replace("-", "") or "平盤下" not in str((data.get("fields") or [""])[-1]):
        return {}
    marks = {str(r[0]).strip(): "*" in str(r[-1]) for r in data.get("data") or []}
    stocks = [v for code, v in marks.items() if re.fullmatch(r"[1-9]\d{3}", code)]
    return {"share": sum(stocks) / len(stocks), "n": sum(stocks), "etf": marks.get("0050", False)} if len(stocks) >= 500 else {}


def load(get, quotes: dict, target: str) -> dict:
    """`{"state": "banned" | "lifted", ...}`;平常日與讀不到都是空字典。"""
    try:
        now = _day(get, str(target)[:10])
        if now.get("share", 0) >= ALL:
            return {"state": "banned", **now}
        if now and now["share"] < LIFTED:
            before = _day(get, str(quotes.get("LAST_TRADING_SESSION") or "")[:10])
            if before.get("share", 0) >= ALL:
                return {"state": "lifted", "before": before["n"], **now}
    except Exception as exc:   # noqa: BLE001 - 少一行規則不可讓晨報斷
        print(f"[market-rules] 略過: {type(exc).__name__}", flush=True)
    return {}


def text(rules: dict | None) -> str:
    state = (rules or {}).get("state")
    if state == "banned":
        return "市場規則：上市股票目前不能在平盤以下放空" + ("。" if (rules or {}).get("etf") else "（0050 不受限）。")
    if state == "lifted":
        return f"今天起恢復平盤以下可放空：受限的上市股票由 {rules['before']:,} 檔降到 {rules['n']:,} 檔。" if rules else ""
    return ""


def prompt_note(rules: dict | None) -> str:
    if (rules or {}).get("state") != "banned":
        return f"※ {text(rules)}\n" if text(rules) else ""
    return ("※ 台股目前禁止在平盤以下放空，融券與借券賣出是被規則壓低的：不得把融券、借券減少寫成空方回補、軋空或看法轉多，"
            "也不得用它們支持多空判斷。\n")


def scrub(body: str, rules: dict | None) -> str:
    """限空期間,拿掉「融券減少＝空方回補」這種解讀;同一句前面的事實、行首標題、否定的說法與期貨空單都留著。"""
    if (rules or {}).get("state") != "banned" or not isinstance(body, str):
        return body
    out = []
    for line in body.split("\n"):
        new = re.sub(r"[^。；|｜]*[。；]" + ("" if re.search(r"[|｜]", line) else "|[^。；]+$"), _facts_only, line)
        if new == line or not re.fullmatch(r"\s*(?:[-*•]|#+|\d+[.、])?\s*", new):      # 整條只有那句解讀:不留空的項目符號
            out.append(new)
    return "\n".join(out)


def _records(rest: str) -> str:
    """錯誤標題後面那句話裡,從頭算起連續是紀錄的分句;開頭可以先交代出處或時間。遇到第一個不是紀錄的分句就停。"""
    kept, lead = [], []
    for part in rest.rstrip("。；").split("，"):
        if _GUESS.search(part) or _WRONG.search(part):
            break
        dated = lead and _RECORD.search(lead[0]) and _MEASURED.search(part)      # 「昨日，台積電上漲 2%」:時間寫在前一個分句
        if _FIGURE.search(part) and (_RECORD.search(part) or dated):
            kept, lead = [*kept, *lead, part], []
        elif not kept and not lead and (_RECORD.search(part) or re.search(r"^據|統計$|資料$|公布$|後$", part.strip())):
            lead = [part]
        else:
            break
    return "，".join(kept) + (rest[-1] if rest[-1:] and rest[-1] in "。；" else "") if kept else ""


def _facts_only(m: re.Match) -> str:
    whole = m[0]
    if not _SHORT.search(whole) or not _WRONG.search(whole) or _FUTURES.search(whole):
        return whole
    head, end = _HEAD.match(whole)[0], whole[-1] if whole[-1] in "。；" else ""
    if _SHORT.search(head) and _WRONG.search(head) and not _DENIED.search(head):      # 標題本身就是那句解讀:標題也拿掉
        rest, mark = whole[len(head):], re.match(r"\s*(?:[-*•]\s+|#+\s+|\d+[.、]\s*)?", head)[0]
        rest = _records(rest)
        if not rest:
            return mark
        whole, head = mark + rest, mark
        if not _SHORT.search(rest) or not _WRONG.search(rest):
            return whole
    parts = whole[len(head):len(whole) - len(end)].split("，")
    for i, part in enumerate(parts):
        if _WRONG.search(part.split("而是")[-1]) and not _DENIED.search(part.split("而是")[-1]) and not re.search(r"(?:不[能可得要應宜]|別)[把將]", "，".join(parts[:i])):
            kept = "，".join(parts[:i])          # 解讀後面接的是它的推論,一起拿掉
            kept = "" if re.match(r"雖然|因為|由於|隨著|若|如果", kept) else kept
            return head + kept + end if kept else head
    return whole
