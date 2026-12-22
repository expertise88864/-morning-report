# -*- coding: utf-8 -*-
"""跑晨報;程序被**原生當機**(segfault 等)帶走而信還沒寄時,同一班立刻再跑一次。

2026-12-22:`python morning_report.py` 在抓新聞全文那幾秒 segfault(exit 139)。原生當機不是
Python 例外,程式裡每一層 try 都接不到,整班直接沒信,只能等一兩個小時後的補漏排程。

- 只認原生當機的訊號。一般失敗(exit 1)與被取消/逾時(SIGTERM、SIGKILL)照原樣結束。
- **只在確定還沒寄時重跑**:寄信前一定先寫 `run_manifest.json`、寄完立刻寫收據,
  兩個檔有任何一個在本班動過就不重跑(重複寄信收不回來)。
- 重跑帶 `ARTICLE_EXTRACTOR=off`(見 `fulltext_fetch.extract_article`):正文抽取是那幾秒裡唯一的
  原生碼,不論是多執行緒競爭還是某一頁造成都避得開;代價是全文含版面雜訊,會記成降級。
- 兩次都開 faulthandler:下次當機時 log 會有 Python 堆疊(只有檔名行號,不含變數內容)。
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

_CRASH_SIGNALS = {int(getattr(signal, name)) for name in
                  ("SIGSEGV", "SIGBUS", "SIGABRT", "SIGFPE", "SIGILL") if hasattr(signal, name)}
#: 晨報自己的時間預算是 51 分、job 上限 78 分:超過這個時間才當機就不夠再跑一次。
RETRY_WINDOW_SECONDS = 900
_DELIVERY_MARKS = ("state/run_manifest.json", "state/delivery_receipt.json")


def _marks() -> list:
    """寄送相關檔案的內容;任何一個變了就代表本班已走到寄信階段。"""
    return [Path(p).read_bytes() if Path(p).exists() else None for p in _DELIVERY_MARKS]


def _exit_code(returncode: int) -> int:
    return 128 - returncode if returncode < 0 else returncode      # 與 shell 相同:-11 → 139


def _reset_state() -> None:
    """丟掉當掉那一輪寫到一半的 state(只在 CI 的拋棄式 checkout 做,本機絕不動)。"""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        subprocess.run(["git", "checkout", "-q", "--", "state"], check=True)
        subprocess.run(["git", "clean", "-fdq", "--", "state"], check=True)


def main(argv: list) -> int:
    env = {**os.environ, "PYTHONFAULTHANDLER": "1", "PYTHONUNBUFFERED": "1"}
    before, started = _marks(), time.monotonic()
    code = subprocess.run([sys.executable, *argv], env=env).returncode
    if -code not in _CRASH_SIGNALS:
        return _exit_code(code)
    if _marks() != before or time.monotonic() - started > RETRY_WINDOW_SECONDS:
        print(f"::error::晨報程序原生當機(signal {-code}),已到寄信階段或時間不足,不重跑", flush=True)
        return _exit_code(code)
    print(f"::warning::晨報程序原生當機(signal {-code}),信還沒寄 → 停用正文抽取器後重跑一次", flush=True)
    _reset_state()
    return _exit_code(subprocess.run([sys.executable, *argv],
                                     env={**env, "ARTICLE_EXTRACTOR": "off"}).returncode)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
