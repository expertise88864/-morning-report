"""量真正寄出去的那一份有多大,超過約 100KB 就留紀錄。

11/17 實信 104.7KB,超過 Gmail ~102KB 剪信線,信末被摺疊;當時選擇那天精簡體育。
2026-12-28 使用者改為一律保留完整內容:那幾天信末要點「查看整封郵件」。不做網路呼叫。
"""
from __future__ import annotations

LIMIT_KB = 100.0


def sent_bytes(html: str) -> int:
    """真正寄出去的那一份有多大。套版型會加外框與重列的標題,量存檔版會低估。"""
    from report_polish import display_pass
    return len(display_pass(html).encode("utf-8"))


def over(kb: float) -> bool:
    return kb > LIMIT_KB
