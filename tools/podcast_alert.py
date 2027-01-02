# -*- coding: utf-8 -*-
"""Podcast 摘要被 DeepSeek 擋下(餘額不足/金鑰無效)時的告警信。

2026-12-19 生產:DeepSeek 餘額在週六晚上用完,之後三班 Podcast 全被 402 擋下,
workflow 卻是綠的、沒有任何告警;直到隔天 06:09 晨報寄出,品質信才說出來,而那時
週日晨報的 Podcast 只剩一個舊節目、醫學文獻也沒翻譯。這封信讓「需要儲值」在第一班
被擋下時就送到品質信箱(與晨報品質信同一個收件人與寄信規則,見 `quality_alert.send`)。

由 `.github/workflows/podcast-digest.yml` 在 `podcast_digest.py` 寫出 `refused=<原因>`
時觸發;處理之前每一班(一天 4 班)都會再寄一次。
"""
import datetime as dt
import os
import sys
from email.message import EmailMessage
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import quality_alert  # noqa: E402

_WHAT = {"payment": ("餘額不足", "到 DeepSeek 平台儲值(https://platform.deepseek.com/top_up)"),
         "auth": ("金鑰無效或沒有權限", "檢查或更換 DEEPSEEK_API_KEY")}


def build_message(reason: str, run_url: str, now: dt.datetime) -> EmailMessage:
    """告警信本體(純函式,好測)。"""
    why, todo = _WHAT.get(reason, (f"請求被拒({reason or '原因不明'})", "查看執行紀錄"))
    msg = EmailMessage()
    msg["Subject"] = f"[晨報品質] {now:%Y-%m-%d %H:%M} Podcast 摘要被 DeepSeek 擋下({why})"
    msg.set_content("\n".join([
        f"Podcast 摘要這一班被 DeepSeek 拒絕:{why}。**重試不會好**,要有人{todo}。",
        "",
        "影響:",
        "  - 新集數做不出摘要,下一封晨報的 Podcast 會只剩先前做好的舊集。",
        "  - 晨報本身也用同一個帳戶:醫學文獻翻譯、週末回顧等 AI 段落會一起缺。",
        "",
        "處理之後不必手動重跑:沒做成的集數沒有記成已處理,發布 72 小時內的會由",
        "下一班 Podcast(台北 09:30、15:30、21:30、03:30)自動補做。",
        "在處理之前,每一班都會再寄這封信。",
        "",
        f"執行紀錄:{run_url}",
    ]))
    return msg


def main() -> int:
    msg = build_message(os.environ.get("PODCAST_REFUSED", "").strip(),
                        os.environ.get("RUN_URL", ""), dt.datetime.now(quality_alert.TPE))
    if not quality_alert.send(msg):
        return 1
    print("[podcast] 已寄出供應商拒絕告警")   # 不印收件者位址(同 quality_alert)
    return 0


if __name__ == "__main__":
    sys.exit(main())
