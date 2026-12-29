"""同一件事全信只寫一次、每則不過長(2026-12-25 使用者選定的閱讀樣張)。

提示詞已規定,這裡由程式收尾:
  * 後面的段落引用了同一則來源、文字又重疊三成以上,就是同一件事,留先寫的那一則。
    門檻由 29 封舊信校準:0.3 以上全是同一事件,只共用來源而講不同重點的都在 0.26 以下。
  * 太長的那一則留標題、前幾句、帶保留語氣的句子與「接下來看」。
七之四(敘事變化)本來就要講同一件事的變化,不比對。純文字處理;失敗回原文。
"""
from __future__ import annotations

import re

_HEADING = re.compile(r"(?m)^(?=#{1,3}\s*[一二三四五六七八九十]+(?:之[一二三四五六七八九十]+)?、)")
_URL = re.compile(r"\]\((https?://[^)\s]+)\)")
_BRIEF = ("七之二、", "八、", "九、", "十、")
SAME = 0.3
SHORT = 30                  # 太短的句子不拿來比,否則只共用公司名就會被當成同一件事
LIMIT, KEEP = 240, 4        # 目標 80～150 字;超過 LIMIT 才整理,留前 KEEP 句
_CAVEAT = re.compile(r"未證實|尚未|還沒|傳出|否認|不代表|不等於|預估|推論|未核實")
_WATCH = re.compile(r"^\**(?:接下來看|觀察重點|後續要看)")
#: 自己寫明今天沒有新事實的那一則(12-29 實信:「今日無新增事實;接下來看…」)。寫稿規則本來就是沒有新事實就略過。
_NOTHING = re.compile(r"今[日天](?:尚|還)?(?:無|沒有|沒)(?:任何)?新(?:增|的)?(?:事實|進展|內容|消息)")
_TRAIL = re.compile(r"(?:\s*\**\[[AB] 級[^\]\n]*\]\**|\s*\[[^\]\n]+\]\(https?://[^)\s]+\))+\s*$")


def _plain(text: str) -> str:
    return re.sub(r"\[[^\]\n]*\](?:\([^)\s]*\))?|[^\u4e00-\u9fffA-Za-z0-9]", "", text)


def _grams(text: str) -> set:
    text = _plain(text)
    return {text[i:i + 3] for i in range(len(text) - 2)}


def shorten(para: str) -> str:
    """太長的一則縮成重點;分級與來源留在原位。"""
    tail = _TRAIL.search(para)
    body, end = (para[:tail.start()], tail[0]) if tail else (para, "")
    if len(_plain(body)) <= LIMIT:
        return para
    sentences = [s for s in re.split(r"(?<=[。！？])(?![」』）*])", body) if s.strip()]
    kept = [s for i, s in enumerate(sentences) if i < KEEP or _CAVEAT.search(s) or _WATCH.match(s.strip())]
    out = "".join(kept)
    return para if out.count("**") % 2 or len(kept) == len(sentences) else out.rstrip() + end


def apply(text: str, manifest: dict | None = None) -> str:
    """七段先看(深度解讀),之後各段依信裡的順序比對。"""
    try:
        return _apply(str(text or ""), manifest)
    except Exception as exc:  # noqa: BLE001 - 整理失敗不可讓晨報斷
        print(f"::warning::one_event_failed:{type(exc).__name__}", flush=True)
        return text


def _apply(text: str, manifest: dict | None) -> str:
    seen: list[tuple[set, set]] = []
    sections = _HEADING.split(text)
    top = next((s for s in sections if re.match(r"#{1,3}\s*七、", s)), "")
    for block in re.split(r"\n(?=\s*(?:[-*]|\d+[.、])\s)", top.partition("\n")[2]):
        if block.strip():
            seen.append((set(_URL.findall(block)), _grams(block)))
    out, dropped, cut = [], 0, 0
    for section in sections:
        head, newline, body = section.partition("\n")
        name = re.sub(r"^#{1,3}\s*", "", head)
        if not name.startswith(_BRIEF):
            out.append(section)
            continue
        kept, removed = [], []
        # 沒有空行分隔的清單也要逐則看
        paras = [p for p in re.split(r"\n\s*\n|\n(?=\s*(?:[-*]\s|\*\*|【|\d+[.、]\s))", body.strip("\n")) if p.strip()]
        for para in paras:
            urls, marks = set(_URL.findall(para)), _grams(para)
            if urls and len(marks) >= SHORT and any(
                    urls & u and len(marks & m) >= SAME * min(len(marks), len(m)) for u, m in seen if len(m) >= SHORT):
                removed.append(para)
                continue
            if _NOTHING.search(para) and len(paras) - len(removed) > 3:
                removed.append(para)
                continue
            short = shorten(para)
            cut += short != para
            kept.append(short)
            seen.append((urls, marks))
        if not kept and removed:          # 段落不留空
            kept = [shorten(removed.pop(0))]
        dropped += len(removed)
        out.append(head + newline + "\n" + "\n\n".join(kept) + "\n\n" if kept else section)
    if dropped or cut:
        print(f"[one-event] 重複的事件略過 {dropped} 則、過長縮短 {cut} 則", flush=True)
    if isinstance(manifest, dict):
        manifest.setdefault("llm", {})["one_event"] = {"dropped": dropped, "shortened": cut}
    return "".join(out)
