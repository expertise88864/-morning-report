"""同一節目「重複上傳」的辨識(2026-12-10/11 實信)。

游庭皓的財經皓角把 12/9 那集在 SoundCloud 上傳了三次(三個 guid、標題只差一個問號),
三次都被轉錄、也都進了信:12/10 信出現兩次,12/11 又出現一次。guid 去重擋不住,
跨節目去重又刻意略過同一節目(連續集標題格式雷同)。

判準刻意保守:同一節目、正規化後的標題完全相同、發布時間相差不到 72 小時才算同一集;
標題太短(像「EP721」)或沒有發布時間就不判定,寧可漏掉也不誤砍。
不 import morning_report(podcast_digest 也用它)。
"""
import datetime as dt
import re
from email.utils import parsedate_to_datetime

WINDOW_HOURS = 72
_MIN_KEY_CHARS = 12


def title_key(title) -> str:
    key = re.sub(r"[\W_]+", "", str(title or "")).lower()
    return key if len(key) >= _MIN_KEY_CHARS else ""


def published_at(ep: dict) -> dt.datetime | None:
    """state 裡的集:`published`(RFC822)優先,退回 `processed_at`。"""
    try:
        d = parsedate_to_datetime(str(ep.get("published") or "").strip())
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass
    try:
        return dt.datetime.strptime(str(ep.get("processed_at") or ""), "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def is_reupload(key: str, at: dt.datetime | None, seen: list[tuple]) -> bool:
    """`seen` 是同一節目已有的 `(title_key, 發布時間)`。"""
    if not key or at is None:
        return False
    return any(key == k and other is not None and abs((at - other).total_seconds()) <= WINDOW_HOURS * 3600
               for k, other in seen)


def drop_reuploads(episodes: list[dict]) -> list[dict]:
    """晨報讀 state 用(集數依發布時間新→舊):已顯示過的集保留(呼叫端自己略過),
    它與較新版本的重複上傳不再出現;同一批未顯示的重複上傳只留最新一版。"""
    seen = [(title_key(ep.get("title")), published_at(ep)) for ep in episodes if ep.get("shown_at")]
    out = []
    for ep in episodes:
        if not ep.get("shown_at"):
            twin = (title_key(ep.get("title")), published_at(ep))
            if is_reupload(*twin, seen):
                continue
            seen.append(twin)
        out.append(ep)
    return out
