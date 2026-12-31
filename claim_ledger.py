"""Podcast 對個股的看多看空:當下就記、只增不改,之後補上股價結果(使用者 2026-12-31 同意)。

只記在後台,信裡不排名、不給星等:回補資料顯示,四個節目的差距小於純運氣的常見差距,
單一節目約要 2～6 年才分得出來。這裡先把證據存好。

- 一筆 = 某節目某一集對某檔股票的一個說法,附逐字稿原句;寫進去的欄位不再改動,結果欄只能從空值填一次。
- 買進價是「記下之後第一個開盤」;5 日、20 日用還原股利的收盤價,同時記大盤 ETF 同期的報酬。
- 有前提的說法、28 天內同節目同方向的重複說法照記,但標明不評分。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import threading

import state_store
from podcast_stance import DIRECTIONS

RULE = 1
HORIZONS = {"r5": 5, "r20": 20}        # 進場那天算第 1 天
REPEAT_DAYS = 28
GIVE_UP_DAYS = 14                      # 這麼久還查不到開盤價,代號多半聽錯或在別的市場
STOP_DAYS = 90                         # 買進後這麼久還沒滿 20 個交易日:下市、改代號或長期停牌,不再追
BENCH = {"TW": "0050.TW", "US": "SPY"}
SECONDS = 60
_TPE = dt.timezone(dt.timedelta(hours=8))
_OPENS = {"TW": dt.time(9, 0), "US": dt.time(21, 30)}     # 台北時間;美股冬令 22:30,用較早的不會把已開盤當成未開盤


def _symbols(market: str, code: str) -> list[str]:
    if market == "TW" and re.fullmatch(r"\d{4,6}[A-Z]?", code):
        return [code + ".TW", code + ".TWO"]              # 上市或上櫃,查得到的那一個
    if market == "US" and re.fullmatch(r"[A-Z]{1,5}(?:[.-][A-Z])?", code):
        return [code.replace(".", "-")]
    return []


def collect(rows: list[dict], digest: dict, now: dt.datetime) -> int:
    """把還沒記過的說法加進 `rows`,回傳加了幾筆。只收 2026-12-31 收緊規則之後的紀錄(證據第 2 版)。"""
    seen = {row["id"] for row in rows}
    added = 0
    for key, show in (digest or {}).items():
        for episode in (show.get("episodes") if isinstance(show, dict) else None) or []:
            digested = episode.get("digest") if isinstance(episode, dict) else None
            for ticker in (digested.get("tickers") if isinstance(digested, dict) else None) or []:
                evidence = ticker.get("direction_evidence") if isinstance(ticker, dict) else None
                if not isinstance(evidence, dict) or evidence.get("version") != 2 \
                        or evidence.get("status") not in ("attributed", "conditional") or evidence.get("direction") not in DIRECTIONS:
                    continue
                market, code = str(ticker.get("market") or "").upper(), str(ticker.get("code") or "").strip().upper()
                name = "|".join((key, str(episode.get("guid")), code or str(ticker.get("name")), evidence["quote"]))
                row_id = hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]
                if row_id in seen:
                    continue
                seen.add(row_id)
                side = evidence["direction"]
                since = (now - dt.timedelta(days=REPEAT_DAYS)).isoformat()
                skip = ("中性" if side == "neutral" else "有前提" if evidence["status"] == "conditional"
                        else "代號無法確認" if not _symbols(market, code)
                        else "28 天內重複" if any(r["show"] == key and r["code"] == code and r["side"] == side and not r["skip"]
                                               and r["recorded"] >= since for r in rows) else "")
                rows.append({"id": row_id, "rule": RULE, "recorded": now.isoformat(timespec="seconds"),
                             "published": str(episode.get("published") or ""), "show": key, "speaker": ticker.get("speaker") or "",
                             "type": ticker.get("claim_type") or "", "horizon": ticker.get("horizon") or "",
                             "condition": ticker.get("condition") or "", "name": str(ticker.get("name") or ""), "code": code,
                             "market": market, "side": side, "quote": evidence["quote"], "skip": skip,
                             "symbol": None, "entry": None, "r5": None, "r20": None})
                added += 1
    return added


def _open_rows(rows: list[dict], now: dt.datetime) -> list[dict]:
    """還等得到結果的。一檔永遠結不了帳的股票不可一直留著,否則每班下載的起始日會停在它的買進日。"""
    oldest, stop = ((now - dt.timedelta(days=days)).isoformat() for days in (GIVE_UP_DAYS, STOP_DAYS))
    return [r for r in rows if not r["skip"] and r["r20"] is None
            and (r["entry"][0] >= stop[:10] if r["entry"] else r["recorded"] >= oldest)]


def _finished(bars: list, market: str, now: dt.datetime) -> list:
    """只留已經收盤的日子;美股那天要到台北隔天 06:00 才算收完。"""
    last = now.date() - dt.timedelta(days=1 if market == "TW" or now.hour >= 6 else 2)
    return [bar for bar in bars if bar[0] <= last.isoformat()]


def settle(rows: list[dict], bars: dict, now: dt.datetime) -> int:
    """`bars` = {代號: [(日期, 開盤, 收盤)]},還原股利、由舊到新。查不到就留空,下一班再試。"""
    filled = 0
    for row in _open_rows(rows, now):
        symbol = row["symbol"] or next((s for s in _symbols(row["market"], row["code"]) if bars.get(s)), None)
        series = _finished(bars.get(symbol) or [], row["market"], now)
        bench = {day: (o, c) for day, o, c in _finished(bars.get(BENCH[row["market"]]) or [], row["market"], now)}
        said = dt.datetime.fromisoformat(row["recorded"]).astimezone(_TPE)
        first = said.date() + dt.timedelta(days=said.time() >= _OPENS[row["market"]])
        at = next((i for i, bar in enumerate(series) if bar[0] >= (row["entry"] or [first.isoformat()])[0]), None)
        if at is None:
            continue
        day, bought, _ = series[at]
        if row["entry"] is None:
            row["symbol"], row["entry"] = symbol, [day, round(bought, 4)]
            filled += 1
        if row["entry"][0] != day:
            continue                                          # 進場那天的價格這次沒抓到,不拿別天代替
        for key, held in HORIZONS.items():
            if row[key] is None and at + held <= len(series):
                last = series[at + held - 1]
                if day in bench and last[0] in bench:
                    row[key] = [last[0], round((last[2] / bought - 1) * 100, 2),
                                round((bench[last[0]][1] / bench[day][0] - 1) * 100, 2)]
                    filled += 1
    return filled


def fetch(yf, symbols: list[str], start: str) -> dict:
    """Yahoo 日線(還原股利);晨報本來就用同一個套件。最多等 SECONDS 秒;失敗或逾時往外拋,由呼叫端留痕。"""
    out: dict = {}
    failed: list[Exception] = []

    def work():
        frame = yf.download(symbols, start=start, group_by="ticker", auto_adjust=True, progress=False, timeout=10)
        found = {}
        for symbol in symbols:
            try:
                part = frame[symbol]
                if "Volume" in part:                          # 颱風等臨時停市日,Yahoo 會給成交量 0、照抄前收的假行情
                    part = part[part["Volume"] > 0]
                part = part[["Open", "Close"]].dropna()
            except KeyError:
                continue
            found[symbol] = [(day.strftime("%Y-%m-%d"), float(o), float(c)) for day, o, c in part.itertuples() if o > 0 and c > 0]
        out.update(found)

    def guarded():
        try:
            work()
        except Exception as exc:      # noqa: BLE001 - 帶回主執行緒再拋
            failed.append(exc)
    worker = threading.Thread(target=guarded, daemon=True)
    worker.start()
    worker.join(SECONDS)
    if failed:
        raise failed[0]
    if worker.is_alive():
        raise TimeoutError(f"股價 {SECONDS} 秒內沒抓完")
    return dict(out)


def dump(rows: list[dict]) -> str:
    """一筆一行,差異看得懂。"""
    return "[\n" + ",\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n]\n"


def update(path, digest_path, yf, write, now: dt.datetime | None = None) -> str:
    """寄信之後跑:記下新的說法、補上到期的結果。帳本讀不動就整班不寫(拋 StateCorrupt 給呼叫端記錄)。"""
    now = now or dt.datetime.now(_TPE)
    rows, _ = state_store.load_json_state(path, expected=list)
    digest, _ = state_store.load_json_state(digest_path, expected=dict)
    added = collect(rows, digest, now)
    waiting = _open_rows(rows, now)
    filled = 0
    if waiting:
        wanted = sorted({s for r in waiting for s in ([r["symbol"]] if r["symbol"] else _symbols(r["market"], r["code"]))}
                        | {BENCH[r["market"]] for r in waiting})
        start = min((r["entry"] or [r["recorded"][:10]])[0] for r in waiting)
        try:
            filled = settle(rows, fetch(yf, wanted, start), now)
        finally:
            if added or filled:
                write(path, dump(rows))
    elif added:
        write(path, dump(rows))
    return f"新增 {added} 筆、補上 {filled} 個結果、共 {len(rows)} 筆"
