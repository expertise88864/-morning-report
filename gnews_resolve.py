"""把 Google 新聞的轉址還原成原始文章網址(2026-12-22 使用者:「真正抓到重要資訊」)。

12/22 的 637 則新聞有 450 則來自 Google 新聞,連結只是轉址,抓不到內文:588 則候選裡 403 則
沒有可抓的連結,近 8 封信引用的來源有 55% 只有標題。還原分兩步:文章頁取簽章,再批次換網址
(12/22 實測 36 則全部還原,其中 31 則抓得到正文)。

只還原「抓取計畫排得到」的那些。失敗就維持原樣(只有標題),晨報不可斷。這裡自己送請求、
自己熔斷,不走 `morning_report._http_get`:它的同站熔斷會讓後面同一個網域的 RSS 一起停。
還原結果寫在 `resolved_url`,**不改 `link`**(新聞編號與去重都靠它)。
"""
from __future__ import annotations

import html as _html
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from urllib.parse import urlparse

LIMIT = 110          # 一次最多還原幾則
SECONDS = 75.0       # 整個步驟的時間上限
WORKERS = 4
BATCH = 12
MAX_FAILURES = 4     # 連續失敗幾次就停(被限流時不硬打)
#: 原文頁標題要涵蓋 RSS 標題的比例。10/30 實害:兩則新聞的「全文」都是媒體首頁的頭條。
TITLE_COVER = 0.6
_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
_PAGE = "https://news.google.com/rss/articles/"
_BATCH_URL = "https://news.google.com/_/DotsSplashUi/data/batchexecute"
_ID = re.compile(r"^https://news\.google\.com/(?:rss/)?articles/([A-Za-z0-9_\-]{20,})")
_SIG, _TS = re.compile(r'data-n-a-sg="([^"]+)"'), re.compile(r'data-n-a-ts="(\d+)"')


def article_id(item) -> str:
    match = _ID.match(str((item or {}).get("link") or "")) if isinstance(item, dict) else None
    return match.group(1) if match else ""


def pending(item) -> bool:
    """沒有內文、也還沒還原的 Google 新聞轉址。"""
    return bool(article_id(item)) and not item.get("fulltext") and not item.get("resolved_url")


def _call(article: str, stamp: int, signature: str, index: int) -> list:
    inner = ["garturlreq", [["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1, None, None, None, None,
                             None, 0, 1], "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0],
             article, stamp, signature]
    return ["Fbv4je", json.dumps(inner), None, str(index)]


def parse_batch(text: str) -> dict[int, str]:
    """`{請求序號: 網址}`。回應的順序不保證與請求相同,一律用序號對,對不到就不用。"""
    out: dict[int, str] = {}
    for line in str(text or "").splitlines():
        if not line.startswith("[["):
            continue
        try:
            rows = json.loads(line)
        except ValueError:
            continue
        for row in rows:
            try:
                if row[0] != "wrb.fr" or row[1] != "Fbv4je" or not row[2]:
                    continue
                kind, url = json.loads(row[2])[:2]
                if kind != "garturlres" or not isinstance(url, str):
                    continue   # 一則換不出來不可以拖累同一批的其他則(外審 PR #95)
                host = (urlparse(url).hostname or "").lower()
                if url.startswith(("https://", "http://")) and "." in host and not host.endswith("google.com"):
                    out[int(row[6])] = url
            except (ValueError, TypeError, IndexError, KeyError):
                continue
    return out


def resolve(items, seconds_left, floor: float, get, post, limit: int = LIMIT, clock=time.monotonic) -> int:
    """就地寫入 `resolved_url`,回還原則數。`get`／`post` 是 requests 的同名函式。"""
    jobs = [n for n in items or [] if pending(n)][:limit]
    if not jobs:
        return 0
    start, fails = clock(), [0]

    def _stop() -> bool:
        return fails[0] >= MAX_FAILURES or clock() - start > SECONDS or seconds_left() < floor

    def _signature(item):
        if _stop():
            return None
        try:
            page = get(_PAGE + article_id(item), headers=_UA, timeout=8)
            sig, stamp = _SIG.search(page.text), _TS.search(page.text)
            if page.status_code == 200 and sig and stamp:
                fails[0] = 0
                return item, int(stamp.group(1)), _html.unescape(sig.group(1))
        except Exception:   # noqa: BLE001 - 一則失敗不得拖垮整批
            pass
        fails[0] += 1
        return None

    done = refused = 0   # 一批一批「簽章 → 換網址」:時間用完時,前面幾批已經有結果
    with ThreadPoolExecutor(max_workers=min(WORKERS, len(jobs))) as pool:
        for at in range(0, len(jobs), BATCH):
            if _stop() or refused >= 2:
                break
            signed = [s for s in pool.map(_signature, jobs[at:at + BATCH]) if s]
            if not signed:
                continue
            calls = [_call(article_id(n), stamp, sig, i) for i, (n, stamp, sig) in enumerate(signed)]
            try:
                answer = post(_BATCH_URL, data={"f.req": json.dumps([calls])}, headers=_UA, timeout=15)
                urls = parse_batch(answer.text) if answer.status_code == 200 else {}
            except Exception:   # noqa: BLE001
                urls = {}
            refused = 0 if urls else refused + 1
            for i, url in urls.items():
                if 0 <= i < len(signed):
                    signed[i][0]["resolved_url"] = url
                    done += 1
    print(f"[gnews] 還原 {done}/{len(jobs)} 則原文連結,{clock() - start:.0f} 秒", flush=True)
    return done


def _norm(text: str) -> str:
    return re.sub(r"[\W_]+", "", _html.unescape(str(text or ""))).lower()


def same_article(title: str, page: str) -> bool:
    """原文頁的標題是不是這則新聞。還原錯、轉到首頁或登入頁時寧可沒有內文。"""
    want = _norm(re.sub(r"\s+[-|｜]\s+[^-|｜]{1,30}$", "", str(title or "")))
    head = str(page or "")[:300000]
    heads = re.findall(r"<title[^>]*>(.*?)</title>", head, re.S | re.I)[:1]
    for tag in re.findall(r"<meta\b[^>]*>", head, re.I):
        value = re.search(r"content=([\"'])(.*?)\1", tag, re.S)
        if value and re.search(r"[\"']og:title[\"']", tag):
            heads.append(value.group(2))
    if len(want) < 6:
        return False
    for got in map(_norm, heads):
        blocks = SequenceMatcher(None, want, got[:300], autojunk=False).get_matching_blocks()
        if sum(b.size for b in blocks if b.size >= 2) / len(want) >= TITLE_COVER:
            return True
    return False


def page_html(item: dict, response) -> str:
    """抓回來的網頁。還原來的網址要先確認是同一篇;沒宣告編碼的中文頁改用偵測到的編碼。"""
    if not item.get("resolved_url"):
        return response.text
    if str(getattr(response, "encoding", "") or "").lower() == "iso-8859-1":
        response.encoding = getattr(response, "apparent_encoding", None) or "utf-8"
    return response.text if same_article(item.get("title"), response.text) else ""
