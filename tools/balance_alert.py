# -*- coding: utf-8 -*-
"""DeepSeek 餘額快用完時先寄信提醒(2027-01-02 生產:餘額用完,當天晨報沒有分析文字)。

`podcast_alert.py` 只在請求被擋下時才寄,而那一晚三班 Podcast 都沒有新集數、根本沒有呼叫 DeepSeek,
等晨報寄出才知道。這裡每一班都直接查餘額(https://api-docs.deepseek.com/api/get-user-balance,
不是模型呼叫,不收費):不夠寫一封就每班都寄;不到 `DAYS` 天的用量則一天只寄一次(台北 15:30 那一班)。

查不到、格式看不懂都只印警告、回 0;該寄卻寄不出去才回 1。公開的執行紀錄不印餘額與剩餘天數。
"""
import datetime as dt
import json
import os
import sys
import time
from email.message import EmailMessage
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import quality_alert  # noqa: E402

URL = "https://api.deepseek.com/user/balance"
MANIFEST = Path(__file__).resolve().parents[1] / "state" / "run_manifest.json"
#: 分工寫稿上線後每封約 0.17～0.20 美元;加上 Podcast 摘要留一點餘裕
DAILY_USD, DAYS, CNY_PER_USD = 0.25, 7, 7.3
ONCE_A_DAY = "30 7 * * *"


def fetch(key: str, get=requests.get, sleep=time.sleep) -> dict:
    """查餘額;連線問題重試兩次。"""
    for wait in (2, 6, None):
        try:
            response = get(URL, headers={"Authorization": f"Bearer {key}", "Accept": "application/json"}, timeout=15)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException:
            if wait is None:
                raise
            sleep(wait)
    return {}


def dollars(answer: dict) -> float:
    """換算成美元的總餘額;格式不對就拋 `ValueError`,不可以當成 0。"""
    rows = answer.get("balance_infos") if isinstance(answer, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("balance_infos missing")
    total = 0.0
    for row in rows:
        amount, currency = float(row["total_balance"]), row["currency"]
        if currency not in ("USD", "CNY") or amount != amount:
            raise ValueError("unknown balance row")
        total += amount if currency == "USD" else amount / CNY_PER_USD
    return total


def daily_cost(manifest: Path = MANIFEST) -> float:
    """一天大約花多少:上一封的實際費用,最少算 `DAILY_USD`(備援信那天幾乎沒花錢)。"""
    try:
        spent = json.loads(manifest.read_text(encoding="utf-8"))["llm"]["cost_summary"]["total_usd"]
        return max(DAILY_USD, float(spent))
    except (OSError, ValueError, KeyError, TypeError):
        return DAILY_USD


def level(answer: dict, cost: float) -> tuple[str, int]:
    """(`ok`／`low`／`empty`, 還能寫幾天)。"""
    left = dollars(answer) / cost
    if answer.get("is_available") is False or left < 1:
        return "empty", 0
    return ("low" if left < DAYS else "ok"), int(left)


def build_message(state: str, days: int, run_url: str, now: dt.datetime) -> EmailMessage:
    msg = EmailMessage()
    what = "DeepSeek 餘額不夠寫下一封晨報" if state == "empty" else f"DeepSeek 餘額大約還能用 {days} 天"
    msg["Subject"] = f"[晨報品質] {now:%Y-%m-%d %H:%M} {what},請儲值"
    msg.set_content("\n".join([
        f"{what}。",
        "",
        "到這裡儲值:https://platform.deepseek.com/top_up",
        "",
        "沒有儲值的話,晨報照寄,但會少掉深度解讀、今天的判斷、新聞說明與醫學標題翻譯,Podcast 也沒有新摘要。",
        "儲值後不必做任何設定,下一班會自動恢復。",
        "餘額不夠寫下一封時,每一班(一天 4 班)都會再寄這封信;還夠用幾天時,一天只寄一次。",
        "",
        f"執行紀錄:{run_url}",
    ]))
    return msg


def main() -> int:
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key:
        print("::warning::balance_check_skipped:no_key")
        return 0
    try:
        state, days = level(fetch(key), daily_cost())
    except Exception as exc:  # noqa: BLE001 - 查不到餘額不是這一班的失敗
        print(f"::warning::balance_check_failed:{type(exc).__name__}")
        return 0
    if state == "ok" or (state == "low" and os.environ.get("SCHEDULE", "") != ONCE_A_DAY):
        print("[balance] 已查詢,這一班不寄提醒")
        return 0
    if not quality_alert.send(build_message(state, days, os.environ.get("RUN_URL", ""), dt.datetime.now(quality_alert.TPE))):
        return 1
    print("[balance] 已寄出餘額提醒")
    return 0


if __name__ == "__main__":
    sys.exit(main())
