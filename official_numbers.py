"""官方營收與財報數字(使用者 2026-11-10:「財報和營收數字用官方資料核對」)。

證交所與櫃買中心的開放資料:每月營收(t187ap05)、最新一季綜合損益(t187ap14)。
用途有二,都只在備援分析的證據核對裡用:

  * 佐證:句子裡的營收、年增率、EPS、稅後淨利對得上官方數字,就不算「查不到來源」
    (11-10 實信:藥華藥前三季稅後淨利 76 億元被標成查無來源,官方是 76.03 億)。
  * 更正:同一個月份的單月營收或年增率與官方不符,在該條後面附上官方數字。
    官方資料比新聞晚幾天更新 —— 月份對不上就不比。

本班的資料放在模組裡(不進 quotes:兩千家公司的數字會灌爆 prompt 與行情比對)。
純函式加一份本班的表;抓取用呼叫端給的 `get`,任何一個來源失敗都只少那一份。
"""
from __future__ import annotations

import re

_TWSE = "https://openapi.twse.com.tw/v1/opendata/"
_TPEX = "https://www.tpex.org.tw/openapi/v1/mopsfin_"
SOURCES = (("revenue", _TWSE + "t187ap05_L"), ("revenue", _TPEX + "t187ap05_O"),
           ("income", _TWSE + "t187ap14_L"), ("income", _TPEX + "t187ap14_O"),
           ("margin", _TWSE + "t187ap17_L"), ("margin", _TPEX + "187ap17_O"))   # 毛利率是年初到該季的累計
_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
_CODE = re.compile(r"(?<![\d.,])(\d{4})(?![\d.,%])")

_DATA: dict[str, dict] = {}


def reset() -> None:
    _DATA.clear()


def _num(value) -> float | None:
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _field(row: dict, *needles: str):
    """欄位名兩個市場不完全一樣(「基本每股盈餘(元)」/「基本每股盈餘」):用關鍵字找。"""
    return next((v for k, v in row.items() if all(n in str(k) for n in needles)), None)


def _yi(thousands) -> float | None:
    value = _num(thousands)
    return None if value is None else value / 1e5   # 千元 → 億元


def _revenue(row: dict) -> dict:
    month = str(_field(row, "資料年月") or "").strip()
    return {"month": int(month[-2:]) if month[-2:].isdigit() else None,
            "rev": _yi(_field(row, "當月營收")), "yoy": _num(_field(row, "去年同月增減")),
            "ym": month, "last": _yi(_field(row, "上月營收")), "ago": _yi(_field(row, "去年當月營收")),
            "sector": str(_field(row, "產業別") or "").strip(), "mom": _num(_field(row, "上月比較增減")), "cum": _yi(_field(row, "當月累計營收")),
            "cum_yoy": _num(_field(row, "前期比較增減"))}


def _income(row: dict) -> dict:
    return {"eps": _num(_field(row, "基本每股盈餘")), "net": _yi(_field(row, "稅後淨利")),
            "op": _yi(_field(row, "營業利益")), "q_rev": _yi(_field(row, "營業收入"))}


def _margin(row: dict) -> dict:
    year, season = _num(_field(row, "年度") or row.get("Year")), _num(_field(row, "季別"))
    return {"gm": _num(_field(row, "毛利率")),
            "name": str(_field(row, "公司名稱") or row.get("CompanyName") or "").strip(),
            "gm_period": f"{int(year) + 1911} 年" + ("第 1 季" if season == 1 else f"前 {int(season)} 季累計")
            if year and season else ""}


_PARSE = {"revenue": _revenue, "income": _income, "margin": _margin}


def load(get, log=print) -> int:
    """抓四份官方資料進本班的表,回傳公司數。任何一份失敗只記一行,不拋例外。"""
    reset()
    for kind, url in SOURCES:
        try:
            response = get(url, timeout=20, headers=_HEADERS)
            response.raise_for_status()
            rows = response.json()
            if not isinstance(rows, list):
                raise ValueError("回應不是清單")
            for row in rows:
                if not isinstance(row, dict):
                    continue
                code = str(_field(row, "公司代號") or row.get("SecuritiesCompanyCode") or "").strip()
                if len(code) == 4 and code.isdigit():
                    _DATA.setdefault(code, {}).update(_PARSE[kind](row))
                    _DATA[code]["listed"] = _DATA[code].get("listed") or url.startswith(_TWSE)
        except Exception as exc:   # noqa: BLE001 - 少一份佐證不可讓晨報斷
            log(f"[official] {url.rsplit('/', 1)[-1]} 抓取失敗(該份不用於核對): {type(exc).__name__}")
    log(f"[official] 官方營收/財報 {len(_DATA)} 家")
    return len(_DATA)


def _codes(block: str) -> list[str]:
    return [c for c in dict.fromkeys(_CODE.findall(str(block or ""))) if c in _DATA]


def facts(block: str) -> str:
    """這一條提到的公司的官方數字,寫成一段文字(交給證據核對的數字解析)。"""
    parts = []
    for code in _codes(block):
        d = _DATA[code]
        parts += [f"{d[k]:.2f} 億元" for k in ("rev", "cum", "net", "op", "q_rev") if d.get(k) is not None]
        parts += [f"{abs(d[k]):.2f}%" for k in ("yoy", "mom", "cum_yoy", "gm") if d.get(k) is not None]
        parts += [f"{d['eps']:.2f} 元"] if d.get("eps") is not None else []
    return " ".join(parts)


def _margin_text(code: str) -> str:
    d = _DATA.get(code) or {}
    return (f"{d.get('name') or code}官方 {d['gm_period']}毛利率 {d['gm']:.2f}%"
            if d.get("gm") is not None and d.get("gm_period") else "")


def margin_line(news) -> str:
    """提示詞用:今天新聞談到毛利率的公司,附上官方累計毛利率當對照;沒有就回空字串。"""
    codes = [str(n.get("company_label")) for n in news or [] if isinstance(n, dict)
             and "毛利率" in "".join(str(n.get(k) or "") for k in ("title", "summary", "fulltext"))]
    parts = [t for t in map(_margin_text, dict.fromkeys(codes)) if t][:12]
    return "- 官方毛利率(對照用):" + "、".join(parts) + "。\n" if parts else ""


def margin_note(block: str) -> str:
    """12/22 實信:「挑戰 56% 以上」是跨循環長期目標,官方累計已是 66.79%。條目的主體公司寫到毛利率的
    目標或展望、與官方累計差 2 個百分點以上、又沒寫出官方數字時附上對照。單季實績與增減幅度不比。只給對照,不判斷誰對誰錯。"""
    import evidence_autocite
    subject = [c for _, c in evidence_autocite.entities(block)]
    text = _margin_text(subject[0]) if subject else ""
    if not text:
        return ""
    gm = _DATA[subject[0]]["gm"]
    figure = re.compile(r"毛利率[^%\d增減升降滑]{0,14}(\d{1,2}(?:\.\d+)?)\s*%")
    said, aimed = [], False
    for clause in re.split(r"[，,。；;\n]", str(block)):   # 逐小句看:「第三季毛利率 59.5%，優於預期」是實績
        found = [float(x) for x in figure.findall(clause)]
        said += found
        clause = re.sub(r"(?:優於|高於|低於|符合|超過|超越|超|不如|遜於)(?:市場|法人)?(?:預期|財測|目標|展望)", "", clause)
        aimed = aimed or bool(found and re.search(r"長期|目標|挑戰|上看|展望|財測|可達|預期", clause))
    if not aimed or any(abs(x - gm) < 2 for x in said) or any(f"{gm:.{d}f}%" in str(block) for d in (1, 2)):
        return ""
    return f"（對照：{text}）"


def correction(block: str) -> str:
    return _revenue_correction(block) + margin_note(block)


def _revenue_correction(block: str) -> str:
    """只提到一家公司、月份與官方相同、單月營收或年增率卻對不上 → 一句官方數字;其餘回空。"""
    codes = _codes(block)
    if len(codes) != 1:
        return ""
    d = _DATA[codes[0]]
    month, rev, yoy = d.get("month"), d.get("rev"), d.get("yoy")
    if not month or rev is None:
        return ""
    # 「前 10 月營收」「累計 10 月營收」是累計,不拿來比單月(外審 PR #50)
    stated = re.search(rf"(?<![\d前至到計~～\-])(?<![前至到計]\s){month}\s*月(?:份)?(?:合併)?營收\s*(?:為|達|約)?\s*"
                       r"([\d,]+(?:\.\d+)?)\s*億", str(block))
    if not stated:
        return ""
    said = _num(stated.group(1))
    tail = str(block)[stated.end():stated.end() + 40]
    # 年增率要緊接在這筆單月營收後面(中間只容標點與月增率):隔著累計、EPS 等其他指標的不是它的(外審 PR #50)
    growth = re.match(r"元?\s*[，、；;,]?\s*(?:月[增減]\s*[+\-−]?\s*[\d.]+\s*%\s*[，、；;,]?\s*)?"
                      r"年([增減])\s*([+\-−]?)\s*([\d.]+)\s*%", tail)
    wrong_rev = said is not None and abs(said - rev) > max(0.01 * rev, 0.06)
    wrong_yoy = False
    if growth and yoy is not None:   # 「年減 5%」「年增 -5%」都是負的
        claimed = float(growth.group(3)) * (-1 if (growth.group(1) == "減") != (growth.group(2) in ("-", "−")) else 1)
        wrong_yoy = abs(claimed - yoy) > (0.06 if "." in growth.group(3) else 0.6)
    if not (wrong_rev or wrong_yoy):
        return ""
    official = f"{month} 月營收 {rev:,.2f} 億元" + (
        f"、年{'增' if yoy >= 0 else '減'} {abs(yoy):.1f}%" if yoy is not None else "")
    return f"（官方公告：{official}，與上述數字不同）"
