"""新聞寫錯時公開更正(2026-12-28 使用者同意)。

路透與國際事實查核聯盟都要求:更正要讓看過原文的人看得到,並寫明「從什麼改成什麼」。
更正寫在 `news_corrections.json`,只由人登錄:使用者指出,或每週抽查後由使用者確認;模型不能登錄。
印之前要在那天的存檔信裡找到原句;每筆只印一次,確認後 14 天內沒印到就不再印。只收會影響判斷的錯,不收錯字。
"""
from __future__ import annotations

import datetime as dt
import gzip
import html as htmllib
import json
import re
from pathlib import Path

from session_calendar import with_replaced

FILE = Path(__file__).resolve().parent / "news_corrections.json"
FIELDS = ("mail", "wrong", "right", "source", "confirmed")
MOST, FRESH_DAYS = 2, 14


def _plain(raw: str) -> str:
    return re.sub(r"\s+", "", htmllib.unescape(re.sub(r"<[^>]+>", "", re.sub(r"(?s)<(style|script)\b.*?</\1>", "", raw))))


def _key(row: dict) -> str:
    return f"{row['mail']}:{row['wrong'][:20]}"


def load(today: str, archive, history: list | None, path=FILE) -> list[dict]:
    """今天要印的更正。登錄不完整、原句找不到、已經印過的都不印。"""
    day = dt.date.fromisoformat(today)
    printed = {k for r in with_replaced(history) if str(r.get("date") or "") < today for k in r.get("corrected") or []}
    out = []
    for row in json.loads(Path(path).read_text(encoding="utf-8")):
        if not all(isinstance(row.get(k), str) and row[k].strip() for k in FIELDS):
            print("::warning::correction_incomplete", flush=True)
            continue
        age = (day - dt.date.fromisoformat(row["confirmed"])).days
        if not 0 <= age <= FRESH_DAYS or _key(row) in printed or row["mail"] >= today:
            continue
        mail = Path(archive) / f"{row['mail']}.html.gz"
        if not mail.exists() or re.sub(r"\s+", "", row["wrong"]) not in _plain(gzip.open(mail, "rt", encoding="utf-8").read()):
            print(f"::warning::correction_not_in_mail:{row['mail']}", flush=True)
            continue
        out.append({k: row[k].strip() for k in FIELDS} | {"key": _key(row)})
    return out[:MOST]


def text(row: dict) -> str:
    day = dt.date.fromisoformat(row["mail"])
    return f"{day.month}/{day.day} 的信寫「{row['wrong']}」。正確是：{row['right'].rstrip('。')}。"


def attach(review: dict, today: str, archive, history: list | None) -> None:
    """併進「更正」欄;失敗只少這一欄。"""
    try:
        review["news_fixes"] = load(today, archive, history)
    except Exception as exc:  # noqa: BLE001 - 少一則更正不可讓晨報斷
        print(f"::warning::corrections_failed:{type(exc).__name__}", flush=True)
