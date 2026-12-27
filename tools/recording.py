# -*- coding: utf-8 -*-
"""晨報錄存的本機工具(搭配 `run_recording.py`)。不連網、不寄信、不呼叫模型。

    python -X utf8 tools/recording.py key                產生金鑰:私鑰留在本機,憑證放進 repo
    python -X utf8 tools/recording.py open 檔.cms 資料夾   解開從 Actions 下載的錄存
    python -X utf8 tools/recording.py replay 資料夾        用錄存重組提示詞並重新排版,寫出 replay.html

錄存只在 `ops/recording/recording-cert.pem` 存在時才會錄。私鑰遺失就再也解不開舊的錄存;
私鑰外流就換一把(刪掉憑證後重跑 `key`)。
"""
from __future__ import annotations

import difflib
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CERT = ROOT / "ops" / "recording" / "recording-cert.pem"
KEY = Path.home() / "morning-report-recording.key"


def _openssl() -> str:
    found = shutil.which("openssl")
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),):   # Windows:Git 內附的那一份
        for path in (Path(base) / "Git" / "mingw64" / "bin" / "openssl.exe",
                     Path(base) / "Git" / "usr" / "bin" / "openssl.exe"):
            found = found or (str(path) if path.exists() else None)
    if not found:
        raise SystemExit("找不到 openssl(Git for Windows 內附)")
    return found


def make_key(key: Path = KEY, cert: Path = CERT) -> None:
    for path in (key, cert):
        if path.exists():
            raise SystemExit(f"已經有 {path},不覆寫")
    cert.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([_openssl(), "req", "-x509", "-newkey", "rsa:3072", "-nodes", "-days", "3650",
                    "-subj", "//CN=morning-report-recording" if os.name == "nt" and os.environ.get("MSYSTEM")
                    else "/CN=morning-report-recording",
                    "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
    print(f"私鑰:{key}(只留在這台電腦,請自行備份)\n憑證:{cert}(可以公開,要提交進 repo)")


def open_recording(source: Path, folder: Path, key: Path = KEY) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    packed = folder / "recording.tgz"
    subprocess.run([_openssl(), "cms", "-decrypt", "-binary", "-inform", "DER", "-in", str(source),
                    "-inkey", str(key), "-out", str(packed)], check=True)
    with tarfile.open(packed) as tar:
        tar.extractall(folder, filter="data")
    packed.unlink()
    return folder / "recording"


def replay(folder: Path) -> dict:
    """錄存 → `{"prompt": 重組的提示詞, "recorded_prompt", "html"}`。資料檔請用錄存當時的 commit。"""
    sys.path.insert(0, str(ROOT))
    import run_recording
    import morning_report as mr
    out: dict = {}
    for name, _at, _commit, parts in run_recording.load(folder):
        if name == "inputs":
            from news_display_quality import current_inputs
            quotes = parts["quotes"]
            news, quotes = current_inputs(parts["news"], quotes, mr.dt.datetime.now(mr.TPE).date(), parts["tw0050"])
            out["prompt"] = mr._build_prompt(quotes, parts["fair"], parts["predictions"], news, parts["tw0050"] or [],
                                             mr.render_calibration_table(parts["calibration"]))
        elif name == "llm":
            out.setdefault("recorded_prompt", parts["prompt"])
        elif name == "render":
            out["html"] = mr.render_html(parts["quotes"], parts["fair"], parts["predictions"], parts["analysis"],
                                         parts["report_date"], parts["mode"])
    return out


def _freeze(folder: Path) -> None:
    """把主程式的「現在」固定在錄存當時,否則日期判斷會用今天。"""
    import run_recording
    sys.path.insert(0, str(ROOT))
    import morning_report as mr
    moments = [row[1] for row in run_recording.load(folder) if row[0] == "inputs"]
    if not moments:
        raise SystemExit("這份錄存沒有平日班的輸入(週日綜合只錄模型呼叫),不能重播")
    real = mr.dt.datetime
    at = real.fromisoformat(moments[0])

    class _AnyDatetime(type):
        """其他模組用 `isinstance(x, dt.datetime)` 判斷;錄存還原的是原本的類別,兩種都要算數。"""
        def __instancecheck__(cls, value):
            return isinstance(value, real)

    class Then(real, metaclass=_AnyDatetime):
        @classmethod
        def now(cls, tz=None):
            return at.astimezone(tz) if tz else at.astimezone(mr.TPE).replace(tzinfo=None)
    mr.dt.datetime = Then


def main(argv: list) -> int:
    if argv[:1] == ["key"]:
        make_key()
    elif argv[:1] == ["open"] and len(argv) == 3:
        print(open_recording(Path(argv[1]), Path(argv[2])))
    elif argv[:1] == ["replay"] and len(argv) == 2:
        folder = Path(argv[1])
        sys.path.insert(0, str(ROOT))
        _freeze(folder)
        out = replay(folder)
        (folder / "replay.html").write_text(out.get("html", ""), encoding="utf-8")
        diff = list(difflib.unified_diff(out.get("recorded_prompt", "").splitlines(),
                                         out.get("prompt", "").splitlines(), "錄存", "現在", lineterm="", n=0))
        print(f"提示詞差異 {len(diff)} 行;版面寫入 {folder / 'replay.html'}")
        print("\n".join(diff[:40]))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
