"""證交所三大法人買賣超(T86)的逐日存檔:已收盤的日子只抓一次(2026-12-30)。

晨報每天要近 30 個交易日的資料,而過去的日子不會再變。12/29 證交所每次都回應、但每次十幾秒,
30 次就花了 397 秒,信晚了約 20 分鐘;「太慢但成功」不會觸發既有的連續失敗保護。

一天一檔,只留晨報用到的欄位。內容對不上日期、檔數太少或讀不動就當沒有,回頭向證交所抓。不連網:抓資料的函式由呼叫端給。
"""
from __future__ import annotations

import gzip
import json
import os
import re
import sys
from pathlib import Path

#: 平常一天約 1,200 檔以上;太少是證交所還沒整理完,不可以存成定案
MIN_ROWS = 800
_DAY = re.compile(r"20\d{6}")
_KEEP = (lambda k: k == "證券代號", lambda k: k.startswith("外陸資買賣超股數"), lambda k: k == "投信買賣超股數", lambda k: k == "自營商買賣超股數")


def _testing() -> bool:
    return bool(os.environ.get("PYTEST_CURRENT_TEST"))


def _file(root: Path, day: str) -> Path:
    return Path(root) / f"{day[:4]}-{day[4:6]}-{day[6:]}.json.gz"


def check(payload, day: str) -> list[dict]:
    """存檔的規則:日期相符、四個欄位都在、檔數夠、代號不重複、數字讀得懂。不符合就丟 ValueError。"""
    columns, rows = payload["columns"], payload["rows"]
    if payload["day"] != day or len(columns) != 4 or not all(rule(c) for rule, c in zip(_KEEP, columns)):
        raise ValueError("t86_archive:header")
    if len(rows) < MIN_ROWS or len({r[0] for r in rows}) != len(rows):
        raise ValueError("t86_archive:rows")
    for row in rows:
        if len(row) != 4 or not all(re.fullmatch(r"-?[\d,]+", str(v).strip()) for v in row[1:]):
            raise ValueError("t86_archive:value")
    if not any(int(str(r[1]).replace(",", "")) for r in rows):
        raise ValueError("t86_archive:all_zero")
    return [dict(zip(columns, r)) for r in rows]


def read(path: Path) -> list[dict]:
    """讀一天的存檔;壓縮壞掉、格式不對、內容不合都丟 ValueError,呼叫端只要接一種。"""
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return check(json.load(f), Path(path).name[:10].replace("-", ""))
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001 - zlib.error、少一格的列都不是 ValueError(外審 PR #151)
        raise ValueError(f"t86_archive:{type(exc).__name__}") from exc


def _save(root: Path, day: str, rows: list[dict]) -> None:
    keys = [next((k for k in rows[0] if rule(k.strip())), "") for rule in _KEEP]
    payload = {"day": day, "columns": [k.strip() for k in keys], "rows": [[str(r.get(k) or "").strip() for k in keys] for r in rows]}
    check(payload, day)
    Path(root).mkdir(parents=True, exist_ok=True)
    path, part = _file(root, day), _file(root, day).with_suffix(".tmp")
    try:
        part.write_bytes(gzip.compress(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), mtime=0))
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)


def rows(day: str, fetch, root: Path, today: str) -> list[dict]:
    """這一天的資料:有存檔用存檔,沒有就 `fetch(day)` 再存。`fetch` 的錯誤照丟;存不了只留紀錄。"""
    usable = bool(_DAY.fullmatch(day)) and day < today and not _testing()
    if usable and _file(root, day).exists():
        try:
            return read(_file(root, day))
        except ValueError as exc:
            print(f"::warning::t86_archive_unreadable:{day}:{exc}", file=sys.stderr)
    found = fetch(day)
    if usable and found:
        try:
            _save(root, day, found)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"[twse] {day} 法人資料不存檔:{exc}", file=sys.stderr)
    return found
