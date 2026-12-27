"""錄下一班晨報寫稿前後的輸入,供之後離線重播:改了提示詞、查核或版面,可以拿真實的早晨重跑,不必付費。

只在環境變數 `RECORD_DIR` 有值時錄;任何失敗都只印類型,不影響晨報。
持股(`PORTFOLIO*`)一律不錄。內容含新聞全文,而這個 repo 是公開的:正式班的錄存檔
由 workflow 用公鑰加密後才上傳,私鑰只在使用者的電腦(見 `tools/recording.py`)。
"""
from __future__ import annotations

import datetime as _datetime
import json
import os
import sys
import threading
from pathlib import Path

#: 型別標記。JSON 會把 tuple 變 list、把非字串鍵變字串,重播就不是同一份輸入。
_TAG = "~"
#: 重播與測試會把 `datetime.datetime` 換成固定時鐘,型別判斷要用原本的類別。
_REAL = _datetime.datetime
_LOCK = threading.Lock()      # 分工寫稿會同時存好幾份,序號不可重複


def pack(value):
    """任意巢狀資料 → 可還原的 JSON 原生型別;還原不了的以 `repr` 記下型別。"""
    if value is None or isinstance(value, (bool, int, float, str)) and type(value) in (bool, int, float, str):
        return value
    if isinstance(value, dict):
        if all(type(k) is str for k in value) and _TAG not in value:
            return {k: pack(v) for k, v in value.items()}
        return {_TAG: "dict", "v": [[pack(k), pack(v)] for k, v in value.items()]}
    if isinstance(value, list):
        return [pack(v) for v in value]
    for name, kind in (("tuple", tuple), ("frozenset", frozenset), ("set", set)):
        if isinstance(value, kind):
            return {_TAG: name, "v": [pack(v) for v in value]}
    for name, kind in (("datetime", _REAL), ("date", _datetime.date)):
        if isinstance(value, kind):
            return {_TAG: name, "v": value.isoformat()}
    if callable(getattr(value, "item", None)) and not getattr(value, "shape", None):   # numpy 純量
        return pack(value.item())
    if type(value).__name__ in ("DataFrame", "Series"):      # 日線:欄位與日期索引都要還原
        frame = value.to_frame("~s") if type(value).__name__ == "Series" else value
        return {_TAG: "frame", "series": frame is not value, "tz": str(getattr(frame.index, "tz", None) or ""),
                "dates": hasattr(frame.index, "tz"), "index": [pack(i) for i in frame.index],
                "columns": {str(c): [pack(v) for v in frame[c].tolist()] for c in frame.columns}}
    return {_TAG: "repr", "type": type(value).__name__}


_KINDS = {"tuple": tuple, "set": set, "frozenset": frozenset}


def unpack(value):
    if isinstance(value, list):
        return [unpack(v) for v in value]
    if not isinstance(value, dict):
        return value
    kind = value.get(_TAG)
    if kind is None:
        return {k: unpack(v) for k, v in value.items()}
    if kind == "dict":
        return {unpack(k): unpack(v) for k, v in value["v"]}
    if kind in _KINDS:
        return _KINDS[kind](unpack(v) for v in value["v"])
    if kind == "datetime":
        return _REAL.fromisoformat(value["v"])
    if kind == "date":
        return _datetime.date.fromisoformat(value["v"])
    if kind == "frame":
        import pandas as pd
        index = unpack(value["index"])
        if value["dates"]:
            index = pd.DatetimeIndex(pd.to_datetime(index, utc=bool(value["tz"])))
            index = index.tz_convert(value["tz"]) if value["tz"] else index
        frame = pd.DataFrame({k: unpack(v) for k, v in value["columns"].items()}, index=index)
        return frame["~s"].rename(None) if value["series"] else frame
    return None


def _public(quotes):
    return {k: v for k, v in quotes.items() if not str(k).startswith("PORTFOLIO")}


def save(name: str, **parts) -> None:
    """把 `parts` 存成 `RECORD_DIR/<序號>_<name>.json`;沒有設定就什麼都不做。"""
    folder = os.environ.get("RECORD_DIR", "").strip()
    if not folder:
        return
    try:
        if isinstance(parts.get("quotes"), dict):
            parts["quotes"] = _public(parts["quotes"])
        target = Path(folder)
        target.mkdir(parents=True, exist_ok=True)
        body = {"at": _REAL.now(_datetime.timezone.utc).isoformat(),
                "commit": os.environ.get("GITHUB_SHA", ""), "parts": pack(parts)}
        text = json.dumps(body, ensure_ascii=False)
        with _LOCK:
            path = target / f"{len(list(target.glob('*.json'))):02d}_{name}.json"
            path.write_text(text, encoding="utf-8")
    except Exception as e:      # noqa: BLE001 - 錄存失敗不影響晨報
        print(f"[recording] 略過 {name}: {type(e).__name__}", file=sys.stderr)


def load(folder) -> list:
    """讀回一班的錄存:依序的 `(name, at, commit, parts)`。"""
    out = []
    for path in sorted(Path(folder).glob("*.json")):
        body = json.loads(path.read_text(encoding="utf-8"))
        out.append((path.stem.split("_", 1)[1], body["at"], body["commit"], unpack(body["parts"])))
    return out
