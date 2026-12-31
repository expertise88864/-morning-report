# -*- coding: utf-8 -*-
"""同時用幾個程序跑完整套測試,一項不少;CI 與本機 preflight 共用。

**為什麼要有這支**(2026-12-31):整套八千多項用單一程序跑,GitHub 的機器快慢
不同,同一版本要 12~20 分鐘。那天有一次 8,086 項全部通過、耗時 19 分 39 秒,
收尾時碰到 20 分鐘上限被中止,發佈因此擋下。上限不放寬(卡死的測試要有人砍),
改成把測試檔分成幾份同時跑。

用法:

    python -m tools.ci_tests --junitxml=pytest-report.xml

怎麼保證沒有少跑:
- 每個測試檔恰好分到一份;檔案清單由磁碟列出,不是手寫。
- 任何一份的退出碼不是 0 就整體失敗,包括「一項都沒收集到」與超時。
- 每一份都必須交出 junit 報告,報告裡的檔案要和分到的檔案一一對上。
合併後的報告給 `tools/ci_pytest_annotations.py` 用,格式與單次執行相同。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
#: 份數比程序多,先做完的程序會接下一份,不必事先知道每個檔要多久
PARTS_PER_WORKER = 3
#: 單一份的時限,與所有份共用的總時限。總時限加上安裝套件的時間要比 job 的 20 分鐘短:
#: 由這裡中止才說得出是哪一份卡住,被 GitHub 砍掉就什麼都沒留下
PART_SECONDS = 600
TOTAL_SECONDS = 900


def test_files(root: Path = ROOT) -> list[str]:
    """`tests/` 底下 pytest 預設會收集的檔(test_*.py 與 *_test.py)。"""
    found = {p for pattern in ("test_*.py", "*_test.py") for p in (root / "tests").rglob(pattern)}
    return sorted(p.relative_to(root).as_posix() for p in found)


def split(files: Sequence[str], parts: int, root: Path = ROOT) -> list[list[str]]:
    """依檔案大小分成差不多重的幾份;每份內維持檔名順序。"""
    loads: list[tuple[int, list[str]]] = [(0, []) for _ in range(max(1, min(parts, len(files))))]
    for name in sorted(files, key=lambda f: (-(root / f).stat().st_size, f)):
        i = min(range(len(loads)), key=lambda k: loads[k][0])
        loads[i] = (loads[i][0] + (root / name).stat().st_size, [*loads[i][1], name])
    return [sorted(names) for _, names in loads]


def run_part(number: int, files: list[str], folder: Path, root: Path = ROOT, seconds: float = PART_SECONDS) -> str:
    """跑一份。回傳出錯的說明,空字串代表這一份全部通過。"""
    if seconds <= 0:
        print(f"[ci-tests] 第 {number} 份沒有跑:總時限已到", flush=True)
        return f"第 {number} 份沒有跑(總時限已到)"
    report, log = folder / f"part{number}.xml", folder / f"part{number}.log"
    began = time.monotonic()
    with log.open("wb") as out:
        try:
            code: int | None = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", f"--junitxml={report}", *files],
                cwd=root, stdout=out, stderr=subprocess.STDOUT, timeout=seconds, check=False).returncode
        except subprocess.TimeoutExpired:
            code = None
    text = log.read_text(encoding="utf-8", errors="replace")
    last = (text.strip().splitlines() or ["(沒有輸出)"])[-1]
    print(f"[ci-tests] 第 {number} 份 {len(files)} 檔 {time.monotonic() - began:.0f} 秒:{last}", flush=True)
    problem = ""
    if code is None:
        problem = f"第 {number} 份超過 {seconds:.0f} 秒,已中止"
    elif code != 0:
        problem = f"第 {number} 份退出碼 {code}"
    elif gone := missing(report, files, root):
        problem = f"第 {number} 份的報告沒有這些檔:{'、'.join(gone)}"
    if problem:
        print(f"[ci-tests] {problem};完整輸出:\n{text}", flush=True)
    return problem


def missing(report: Path, files: Sequence[str], root: Path = ROOT) -> list[str]:
    """分到這一份、報告裡卻一項測試都沒有的檔。沒有測試函式的檔也算,那代表它其實沒在測。"""
    try:
        cases = ET.parse(report).getroot().iter("testcase")
    except (OSError, ET.ParseError):
        return list(files)
    seen = set()
    for case in cases:
        # 只認 classname:它是真正被收集的模組。繼承來的測試,file 會是父類別那個檔,
        # 拿來用的話,父類別的檔一項都沒收集到也會被當成有測。整個模組略過時沒有 classname,才看 file
        dotted = (case.get("classname") or "").split(".")
        if dotted == [""]:
            seen.add((case.get("file") or "").replace("\\", "/"))
        seen.update("/".join(dotted[:n]) + ".py" for n in range(1, len(dotted) + 1))
    return [f for f in files if f not in seen]


def merge(reports: Sequence[Path], target: Path) -> int:
    """把各份的 junit 合成一份,回傳測試總數。讀不動的那份略過(它的失敗已經另外記下)。"""
    root = ET.Element("testsuites")
    for report in reports:
        try:
            top = ET.parse(report).getroot()
        except (OSError, ET.ParseError):
            continue
        root.extend(top.findall("testsuite") if top.tag == "testsuites" else [top])
    ET.ElementTree(root).write(target, encoding="utf-8", xml_declaration=True)
    return sum(1 for _ in root.iter("testcase"))


def main(argv: Sequence[str], root: Path = ROOT, workers: int | None = None, total_seconds: float = TOTAL_SECONDS) -> int:
    if len(argv) != 2 or not argv[1].startswith("--junitxml="):
        print("用法: python -m tools.ci_tests --junitxml=<報告檔>")
        return 2
    files = test_files(root)
    if not files:
        print("[ci-tests] 找不到任何測試檔")
        return 1
    ends = time.monotonic() + total_seconds
    n = workers or max(1, min(4, os.cpu_count() or 1))
    parts = split(files, n * PARTS_PER_WORKER, root)
    print(f"[ci-tests] {len(files)} 檔分成 {len(parts)} 份,同時跑 {n} 份", flush=True)
    with tempfile.TemporaryDirectory(prefix="ci-tests-") as tmp:
        folder = Path(tmp)
        with ThreadPoolExecutor(n) as pool:
            problems = [p for p in pool.map(
                lambda x: run_part(x[0], x[1], folder, root, min(PART_SECONDS, ends - time.monotonic())), enumerate(parts, 1)) if p]
        total = merge([folder / f"part{i}.xml" for i in range(1, len(parts) + 1)], Path(argv[1].split("=", 1)[1]).resolve())
    print(f"[ci-tests] 共 {total} 項;" + ("失敗:" + ";".join(problems) if problems else "全部通過"), flush=True)
    return 1 if problems or not total else 0


if __name__ == "__main__":                  # pragma: no cover - CLI 由 workflow 用
    sys.exit(main(sys.argv))
