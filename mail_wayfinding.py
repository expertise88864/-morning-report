"""寄出前加的路標:「核心到這裡」之後每一段的段號、目錄上的同一個號碼、信末的結束記號(2026-12-30 使用者同意)。

「核心到這裡」往下在手機上還有約 26 個畫面,原本看不出讀到哪裡;信末也沒有記號,被 Gmail 剪掉時看不出來。
目錄不做成連結:iOS 的 Gmail 點了沒有反應。段號由實際出現的段落算,對不上就只放結束記號。
"""
from __future__ import annotations

import re

from brief_theme import NAVY, SUB
from email_inline import Node

_NB = "\u00a0"      # 段號和段名、「第 1 段」不要被換行拆開
_LIST = re.compile(r"挑想看的讀：(.+?)。")


def _number(cell: Node) -> int:
    """在段名旁與目錄寫段號,回最後一號;目錄與段落的數目不一樣就都不寫。"""
    kids = cell.tags()
    at = next((i for i, k in enumerate(kids) if k.name == "div" and k.text().startswith("核心到這裡")), None)
    if at is None:
        return 0
    heads = [k for k in kids[at + 1:] if k.name == "h2"]
    line = next((n for n in kids[at].all("div") if _LIST.search(n.text())), None)
    names = _LIST.search(line.text())[1].split("、") if line else []
    if not heads or len(names) != len(heads) or not all(h.text().strip().startswith(re.sub(r" \d+ 則$", "", n)) for h, n in zip(heads, names)):
        print(f"[wayfinding] 目錄 {len(names)} 項、段落 {len(heads)} 段,不寫段號", flush=True)
        return 0
    listed = "　".join(f"{n}{_NB}{name}" for n, name in enumerate((x.replace(" ", _NB) for x in names), 1))
    line.kids = [_LIST.sub(lambda _: f"共 {len(heads)} 段，標題旁有段號，挑想看的讀：{listed}", line.text())]
    for n, head in enumerate(heads, 1):
        small = next((k for k in head.tags() if k.name == "small" and "display" not in k.css), None)
        label = f"第{_NB}{n}{_NB}段"
        if small:
            small.kids = [f"{label}・", *small.kids]
        else:                                            # 沒有則數的段落;另起一行的小字(排名規則)留在後面
            at = next((i for i, k in enumerate(head.kids) if isinstance(k, Node) and k.name == "small"), len(head.kids))
            head.kids[at:at] = ["　", Node("small", f"font-size:13px;font-weight:400;color:{SUB}", [label])]
    return len(heads)


def add(cell: Node) -> None:
    before = [k for k in cell.tags() if k.name == "h2"]
    count = _number(cell)
    if not before:                                       # 不是分段的信(降級版)就不加
        return
    where = "段號和第幾則就好，例如「4-1 寫錯」" if count else "段名和第幾則就好"
    said = f"今天的晨報到這裡，{count} 段都在。" if count else "今天的信到這裡。"
    cell.kids.append(Node("div", f"margin:44px 0 0;padding:12px 0;border-top:4px solid {NAVY};font-size:15px;color:{SUB}",
                          [Node("b", f"color:{NAVY}", [said]), Node("br"), f"哪一則寫錯、重複或特別有用，直接回信寫{where}。"]))
