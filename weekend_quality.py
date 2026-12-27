"""週末信的閱讀背景說明;離線產生,不推論投資立場或因果。"""
import datetime as dt
import re
import sys

import news_memory as memory
from news_display_quality import forum_post


def load_context(episodes, directory, now, degraded):
    """The caller-owned degradation boundary keeps the Sunday mail available."""
    try:
        return related_news(episodes, directory, now)
    except Exception as exc:
        degraded.append('weekend_podcast_context')
        print(f'::warning::weekend_podcast_context ({type(exc).__name__})', file=sys.stderr)
        return {}


def related_news(episodes, directory, now):
    """Select source titles by explicit company name, not by price or stance.

    These are reading links, not proposition-level corroboration. No portfolio,
    history reconstruction, model request or persistent state is involved.
    """
    archive = memory.load(directory, now.isoformat(), days=7)
    day = now.astimezone(memory.TPE).date()
    if not archive and not any((directory / f'{day - dt.timedelta(days=i):%Y-%m-%d}.json.gz').is_file()
                               for i in range(8)):
        raise FileNotFoundError('recent news archive unavailable')
    names = {str(t.get('name') or '').strip()
             for ep in episodes for t in (ep.get('digest') or {}).get('tickers', [])}
    result = {}
    for name in names:
        if len(name) < 2:
            continue
        rows, seen = [], set()
        for row in reversed(archive):
            stamp = memory.timestamp(row.get('published_at'))
            title = str(row.get('title') or '')
            url = memory.source_url(row.get('url'))
            if (stamp is None or not dt.timedelta(0) <= now - stamp <= dt.timedelta(days=7)
                    or not url or url in seen or forum_post(title)):
                continue
            # Latin names require word boundaries (AMD must not match an acronym suffix).
            pattern = re.escape(name)
            if name.isascii():
                pattern = r'(?<!\w)' + pattern + r'(?!\w)'
            if not re.search(pattern, title, re.I):
                continue
            seen.add(url)
            rows.append({'title': title, 'url': url, 'published_at': stamp.astimezone(memory.TPE).isoformat()})
        result[name] = sorted(rows, key=lambda r: r['published_at'], reverse=True)[:2]
    return result


def repeated(text: str, points: list) -> bool:
    """「操作思路」只是把上面某一點換句話再說一次(12-27 實信)。"""
    def pairs(value):
        value = re.sub(r"\W|主持人(?:的操作思路|認為|判斷|指出)?", "", str(value))
        return {value[i:i + 2] for i in range(len(value) - 1)}
    mine = pairs(text)
    return bool(mine) and any(len(mine & pairs(p)) >= 0.5 * len(mine) for p in points)


def award_key(title):
    """Narrow exact event signature; preserve other organisations/medal counts.

    Only the observed Changhua hospital invention-expo duplicate is covered.
    Negated/corrected/historical coverage must remain distinct.
    """
    if not re.search(r'彰基|彰化基督教醫院', title) or not re.search(r'創博會|創新技術博覽會', title):
        return None
    if re.search(r'未|不|否認|更正|去年|前年|歷年|回顧|取消|撤', title):
        return None
    normalized = title.translate(str.maketrans('一二兩三四五六七八九', '1223456789'))
    medals = re.search(r'(\d+)金\s*(\d+)銀\s*(\d+)銅', normalized)
    if not medals:
        return None
    years = tuple(re.findall(r'\d{3,4}年', normalized))
    return ('彰基創博會', years, medals.groups())
