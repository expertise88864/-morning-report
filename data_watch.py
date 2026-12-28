"""重大美國數據:公布前一定列出三種情況,公布後隔天一定對照結果(2026-12-27 使用者同意)。

12/22、12/23 兩封信在 PCE 公布前都沒有出現情境表,因為模型沒照格式寫時整段就不顯示。這裡補上:
  * 48 小時內有高影響數據而模型沒寫成表格時,用行事曆的預期值(沒有就用前值)產生簡版。
  * 公布後從 FRED 公開的 CSV 讀實際值(和行事曆前值同一個來源),寫出高於、符合或低於預期,
    以及那個交易日收盤的方向;只寫同時發生的走勢,不說是數據造成的。
  * 官方資料庫還沒更新時照實說,留到下一封再查一次。

不進計分與預測。網路存取由呼叫端注入,任何失敗都不影響晨報。
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import re
from zoneinfo import ZoneInfo

import brief_blocks as bb
from brief_theme import SUB
from econ_dates import FRED

_TPE, _ET = ZoneInfo("Asia/Taipei"), ZoneInfo("America/New_York")
AHEAD = dt.timedelta(hours=48)
MAX_SHOWN = 4
#: 公布日與資料所屬月份第一天最多差幾天;更早的是上一期,還沒更新。
#: 月初到月中公布的(就業、物價、零售)新的一期在 48 天內,上一期最少 59 天;PCE 月底才公布,新的一期可到 61 天、上一期最少 80 天。
_EARLY, _MONTHLY, _LATE, _WEEKLY, _QUARTERLY = 55, 62, 80, 9, 150
#: 行事曆標題 → (中文, 序列, 換算, 單位, 倍率, 期別上限, 走勢類別)。GDP 只收初值:修正值的日期和初值相同,分不出更新了沒有。
SERIES = (
    (r"^Core PCE Price Index m/m", "核心 PCE 月增率", "PCEPILFE", "pch", "%", 1, _MONTHLY, "pce"),
    (r"^PCE Price Index m/m", "PCE 月增率", "PCEPI", "pch", "%", 1, _MONTHLY, "pce"),
    (r"^Core CPI m/m", "核心 CPI 月增率", "CPILFESL", "pch", "%", 1, _EARLY, "cpi"),
    (r"^CPI m/m", "CPI 月增率", "CPIAUCSL", "pch", "%", 1, _EARLY, "prices"),
    (r"^CPI y/y", "CPI 年增率", "CPIAUCNS", "pc1", "%", 1, _EARLY, "prices"),
    (r"^Core PPI m/m", "核心 PPI 月增率", "PPIFES", "pch", "%", 1, _EARLY, "prices"),
    (r"^PPI m/m", "PPI 月增率", "PPIFIS", "pch", "%", 1, _EARLY, "prices"),
    (r"^Average Hourly Earnings m/m", "平均時薪月增率", "CES0500000003", "pch", "%", 1, _EARLY, "prices"),
    (r"^Non-?Farm Employment Change", "非農新增就業", "PAYEMS", "chg", " 萬人", 0.1, _EARLY, "growth"),
    (r"^Unemployment Rate", "失業率", "UNRATE", "lin", "%", 1, _EARLY, "slack"),
    (r"^Core Retail Sales m/m", "核心零售銷售月增率", "RSFSXMV", "pch", "%", 1, _EARLY, "growth"),
    (r"^Retail Sales m/m", "零售銷售月增率", "RSAFS", "pch", "%", 1, _EARLY, "growth"),
    (r"^JOLTS Job Openings", "職缺數", "JTSJOL", "lin", " 萬個", 0.1, _LATE, "growth"),
    (r"^Unemployment Claims", "初領失業金人數", "ICSA", "lin", " 萬人", 0.0001, _WEEKLY, "slack"),
    (r"^Advance GDP q/q", "GDP 初值季增年率", "A191RL1Q225SBEA", "lin", "%", 1, _QUARTERLY, "growth"),
)
#: 走勢類別 → 高於與低於時(先動的市場, 台股可能反應)。升息或降息循環都說得通的寫法:「降息預期降溫」在 2026 年底已經過時。
#: 只有核心 CPI 和克里夫蘭聯準銀行估計的差距測得到方向(2021 年起 71 次,而且仍有約一半的日子相反),所以只有核心 CPI、而且和預期比時才寫;PCE 測不到,其他沒有測過(2026-12-28 使用者同意)。
_HOT = ("美債殖利率與美元先走高", "市場會押利率更高；過去高於模型估計時，費半與 0050 隔天開盤平均偏弱，但約一半的日子沒有跟著跌")
_COOL = ("美債殖利率與美元先回落", "市場會押利率更低；過去低於模型估計時，費半與 0050 隔天開盤平均偏強，但不是每次都這樣")
_SILENT = ("可能只有小幅變動", "過去公布後，費半與台股開盤都測不到固定反應")
_UP = ("美債殖利率與美元先走高", "市場會押利率更高；先看費半往哪邊走")
_DOWN = ("美債殖利率與美元先回落", "市場會押利率更低；先看費半往哪邊走")
_STRONG = ("美債殖利率先走高", "景氣擔憂降低，但市場也會押利率更高；先看費半往哪邊走")
_SOFT = ("美債殖利率先回落", "市場會押利率更低，但景氣擔憂也會升高；先看費半往哪邊走")
_MOVES = {"cpi": (_HOT, _COOL), "pce": (_SILENT, _SILENT), "prices": (_UP, _DOWN), "growth": (_STRONG, _SOFT), "slack": (_SOFT, _STRONG)}


def _known(title: str) -> tuple | None:
    name = re.sub(r"^\[USD\]\s*", "", str(title or ""))
    return next((s for s in SERIES if re.match(s[0], name, re.I)), None) if name != str(title or "") else None


def _number(text) -> float | None:
    """行事曆的數字:「0.2%」「180K」「7.65M」。"""
    found = re.search(r"(-?\d+(?:\.\d+)?)\s*([KM]?)", str(text or ""))
    return float(found[1]) * {"K": 1e3, "M": 1e6, "": 1}[found[2]] if found else None


def _said(series: tuple, text: str) -> str:
    """行事曆的數字換成中文單位:「180K」→「18 萬人」。"""
    value = _number(text)
    return "" if value is None else f"{value / 1e4:.4g}{series[4]}" if "萬" in series[4] else f"{value:g}{series[4]}"


def _when(event: dict) -> dt.datetime | None:
    try:
        day = event["date"] if isinstance(event["date"], dt.date) else dt.date.fromisoformat(str(event["date"])[:10])
        hour, minute = map(int, str(event["time"]).split(":"))
        return dt.datetime(day.year, day.month, day.day, hour, minute, tzinfo=_TPE)
    except (KeyError, TypeError, ValueError):
        return None


def upcoming(quotes: dict, now: dt.datetime) -> list[dict]:
    """48 小時內、對得到官方資料庫的美國高影響數據。"""
    out = []
    for event in quotes.get("EVENT_CALENDAR") or []:
        series, when = _known(event.get("title")), _when(event)
        note = str(event.get("note") or "")
        if series and when and now < when <= now + AHEAD:
            expected, before = (re.search(rf"{word} ([^、\s]+)", note) for word in ("預期", "前值"))
            out.append({"c": re.sub(r"^\[USD\]\s*", "", str(event["title"])), "at": when.isoformat(),
                        "f": expected[1] if expected else "", "p": before[1] if before else ""})
    return out


def scenarios(quotes: dict, now: dt.datetime) -> str:
    """模型沒寫出情境表時的簡版;最先公布、有預期值的那一項優先。"""
    try:
        rows = sorted((e for e in upcoming(quotes, now) if e["f"] or e["p"]),
                      key=lambda e: (e["at"], not e["f"], next(i for i, s in enumerate(SERIES) if re.match(s[0], e["c"], re.I))))
        if not rows:
            return ""
        event = rows[0]
        series = _known("[USD] " + event["c"])
        base, word = (event["f"], "預期的") if event["f"] else (event["p"], "前值")
        line, when = _said(series, base), dt.datetime.fromisoformat(event["at"])
        high, low = _MOVES["prices" if series[7] == "cpi" and not event["f"] else series[7]]      # 和前值比沒有測過
        return bb.scene_table(
            [f"{when.month}/{when.day} {when:%H:%M}", series[1], *(f"{n} {_said(series, event[k])}" for n, k in (("預期", "f"), ("前值", "p")) if event[k])],
            [(f"高於{word} {line}", *high), (f"等於 {line}", "變動不大", "影響有限，回到原本的主線"), (f"低於{word} {line}", *low)])
    except Exception as exc:  # noqa: BLE001 - 少一張表不可讓晨報斷
        print(f"::warning::data_scenarios_failed:{type(exc).__name__}", flush=True)
        return ""


def _actual(series: tuple, when: dt.datetime, get) -> float | None:
    """官方資料庫的最新一期;還停在上一期時回 None。"""
    since = (when.date() - dt.timedelta(days=460)).isoformat()
    reply = get(FRED, timeout=10, retries=1, params={"id": series[2], "transformation": series[3], "cosd": since})
    reply.raise_for_status()
    day, value = reply.text.strip().splitlines()[-1].split(",")[:2]
    fresh = when.astimezone(_ET).date() - dt.date.fromisoformat(day) <= dt.timedelta(days=series[6])
    return round(float(value) * series[5], 1) + 0.0 if fresh and value.strip() not in ("", ".") else None


def _session(quotes: dict, when: dt.datetime) -> str:
    """公布當天美股收盤的方向;那天沒有收盤就不寫。"""
    day, said = when.astimezone(_ET).date().isoformat(), []
    for key, name in (("10Y", "10 年期殖利率"), ("NDX", "那斯達克100"), ("SOX", "費半")):
        rows = (quotes.get("MARKET_HISTORY") or {}).get(key) or []
        at = next((i for i, r in enumerate(rows) if str(r[0]) == day), 0)
        if at:
            move = (rows[at][1] / rows[at - 1][1] - 1) * 100
            said.append(f"{name}{'持平' if abs(move) < 0.1 else '上升' if key == '10Y' and move > 0 else '下降' if key == '10Y' else '上漲' if move > 0 else '下跌'}")
    return f"當天美股收盤：{'、'.join(said)}。" if len(said) == 3 else ""


def results(quotes: dict, last: dict, now: dt.datetime, get) -> list[dict]:
    """上一封預告、現在已經公布的數據。[{c, at, f, p, text, found}]"""
    out: list[dict] = []
    for event in (last or {}).get("data_watch") or []:
        try:
            when, series = dt.datetime.fromisoformat(event["at"]), _known("[USD] " + event["c"])
            if not series or not now - dt.timedelta(days=4) <= when <= now or len(out) >= MAX_SHOWN:
                continue
            try:
                value = _actual(series, when, get)
            except Exception as exc:  # noqa: BLE001 - 查不到就照實寫
                print(f"::warning::data_result_failed:{series[2]}:{type(exc).__name__}", flush=True)
                value = None
            head = f"{series[1]}（{when.month}/{when.day} 公布）"
            if value is None:
                out.append({**event, "found": False, "text": f"{head}：官方資料庫還沒更新，下一封再補上結果。"})
                continue
            expected = _number(event["f"])
            scale = 1e4 if "萬" in series[4] else 1
            against = "" if expected is None else (
                f"，{'符合' if abs(value - round(expected / scale, 1)) < 0.05 else '高於' if value > expected / scale else '低於'}預期的 {_said(series, event['f'])}")
            before = f"（前值 {_said(series, event['p'])}）" if event.get("p") else ""
            out.append({**event, "found": True, "text": f"{head}：{value:g}{series[4]}{against}{before}。"})
        except (KeyError, TypeError, ValueError):
            continue
    for last_of_day in {e["at"][:10]: e for e in out if e["found"]}.values():
        last_of_day["text"] += _session(quotes, dt.datetime.fromisoformat(last_of_day["at"]))
    return out


def remember(quotes: dict, now: dt.datetime) -> list[dict]:
    """這封信要記住的:還沒公布的,以及公布了但官方資料庫還沒更新的。"""
    late = [{k: e[k] for k in ("c", "at", "f", "p")} for e in quotes.get("DATA_RESULTS") or [] if not e["found"]]
    return late + [e for e in upcoming(quotes, now) if e["c"] not in {x["c"] for x in late}]


def prompt_block(quotes: dict) -> str:
    rows = [e["text"] for e in quotes.get("DATA_RESULTS") or [] if e["found"]]
    rows += [said] if (said := (quotes.get("NOWCAST") or {}).get("after")) else []
    return ("\n【昨天公布的數據（程式從官方資料庫讀出,照抄不可改寫;不可寫成漲跌的唯一原因）】\n" + "\n".join(rows) + "\n") if rows else ""


def note(text: str | None) -> str:
    return f'<div style="font-size:17px;line-height:1.7;margin:0 0 12px;">{htmllib.escape(text)}</div>' if text else ""


def render(rows: list | None, after: str | None = None) -> str:
    """`after` 是公布前模型估計的對照;沒有結果可寫時(CPI 已經在專版裡)不單獨出現。"""
    lines = "".join(note(e["text"]) for e in rows or []) + (note(after) if rows else "")
    return f'<div style="font-size:15px;font-weight:700;color:{SUB};margin:0 0 6px;">數據公布的結果</div>{lines}<div style="height:12px;"></div>' if lines else ""
