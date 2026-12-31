"""整理來賓對標的的立場並附出處;不作為市場判斷依據。

An exact quotation proves text provenance, not semantic entailment. The basis is
still a model classification and must be presented as a speaker's opinion.
Old records without this evidence remain readable but are not investment calls.
No state writes, provider requests, stock-specific exceptions or inferred stance.
"""
from __future__ import annotations

from copy import deepcopy

from podcast_dates import published_at

DIRECTIONS = frozenset({'bullish', 'bearish', 'neutral'})
BASES = frozenset({'investment_view', 'non_investment', 'unclear'})
#: 2026-12-31 使用者同意收緊:抽查 67 筆附原句的主張,只有三成是說話者明確講自己對這檔股票的方向。
#: 只有「方向」與「方向加時間或價位」能標看多看空;有前提的另存,描述(講過去、稱讚產品、轉述)不是立場。
CLAIMS = frozenset({'direction', 'level', 'condition', 'description'})
SHOWN_CLAIMS = frozenset({'direction', 'level'})
#: 公司的人講自己公司是利害關係人,不算看法
SPEAKERS = frozenset({'host', 'guest', 'company'})
MAX_QUOTE = 600


def _grounded(quote: object, transcript: object) -> bool:
    """原句夠長、不過長,而且逐字稿裡真的有。"""
    return isinstance(quote, str) and 8 <= len(quote) <= MAX_QUOTE and isinstance(transcript, str) and quote in transcript


def validate_ticker(ticker: dict, transcript: str) -> dict:
    """Replace all claimed validation metadata using the supplied transcript.

    Quotes must be verbatim spans of the actual model input, not the full audio
    beyond a truncation boundary. Do not normalize away negation or punctuation.
    Unknown basis/direction and unsupported quotes fail closed without deleting
    the company comment or converting an unknown opinion to neutral.
    """
    result = deepcopy(ticker)
    result.pop('direction_evidence', None)
    basis = ticker.get('stance_basis')
    quote = ticker.get('stance_quote')
    direction = ticker.get('direction')
    if not isinstance(basis, str) or basis not in BASES:
        basis = 'unclear'
    grounded = _grounded(quote, transcript)
    known = isinstance(direction, str) and direction in DIRECTIONS
    claim, speaker = ticker.get('claim_type'), ticker.get('speaker')
    claim = claim if isinstance(claim, str) and claim in CLAIMS else ''
    speaker = speaker if isinstance(speaker, str) and speaker in SPEAKERS else ''
    held = basis == 'investment_view' and grounded and known and bool(claim) and bool(speaker)
    status = ('non_investment' if basis == 'non_investment' or claim == 'description' or speaker == 'company'
              else 'conditional' if held and claim == 'condition'
              else 'attributed' if held
              else 'unverified')
    result['direction_evidence'] = {
        'version': 2, 'status': status,
        'quote': quote if grounded else '',
        'direction': direction if status in ('attributed', 'conditional') else '',
    }
    result.update(claim_type=claim, speaker=speaker)
    for key, limit in (('horizon', 30), ('condition', 80)):
        said = ticker.get(key)
        result[key] = said.strip()[:limit] if isinstance(said, str) else ''
    # Do not leave a fabricated quotation available to downstream projections.
    result.pop('stance_quote', None)
    result['stance_basis'] = basis
    result['direction'] = direction if status == 'attributed' else 'unknown'
    return result


def direction(ticker: dict) -> str:
    """Single consumer gate; absence of evidence is not a neutral investment view."""
    evidence = ticker.get('direction_evidence')
    value = ticker.get('direction')
    if not isinstance(evidence, dict) or evidence.get('version') not in (1, 2):
        return 'unknown'
    if evidence['version'] == 2 and (ticker.get('claim_type') not in SHOWN_CLAIMS
                                     or ticker.get('speaker') not in ('host', 'guest')):
        return 'unknown'
    quote = evidence.get('quote')
    if (evidence.get('status') != 'attributed'
            or ticker.get('stance_basis') != 'investment_view'
            or not isinstance(value, str) or value not in DIRECTIONS
            or evidence.get('direction') != value
            or not isinstance(quote, str) or not 8 <= len(quote) <= MAX_QUOTE):
        return 'unknown'
    return value


def validate_digest(digest: dict, transcript: str) -> dict:
    """Keep commentary, expose missing evidence, and never request regeneration."""
    from podcast_quotes import validate as validate_quotes
    result = validate_quotes(digest, transcript)
    tickers = digest.get('tickers') or []
    counts = {'attributed': 0, 'conditional': 0, 'non_investment': 0, 'unverified': 0, 'invalid': 0}
    if not isinstance(tickers, list):
        tickers = []
        counts['invalid'] += 1
    # 一句話套在兩家以上的公司:那是在講產業,不是這檔股票的看法。空的或查無原文的不算「同一句」,照樣記成證據不足
    users: dict = {}
    for ticker in tickers:
        if isinstance(ticker, dict) and _grounded(ticker.get('stance_quote'), transcript):
            users.setdefault(ticker['stance_quote'], set()).add(str(ticker.get('code') or ticker.get('name') or ''))
    validated = []
    for ticker in tickers:
        if not isinstance(ticker, dict):
            counts['invalid'] += 1
            continue
        quote = ticker.get('stance_quote')
        if isinstance(quote, str) and len(users.get(quote, ())) > 1:
            ticker = {**ticker, 'claim_type': 'description'}
        row = validate_ticker(ticker, transcript)
        counts[row['direction_evidence']['status']] += 1
        validated.append(row)
    result['tickers'] = validated
    result['direction_quality'] = counts
    return result


#: 同一家公司在不同市場的代號
_SAME_CODE = {'TSM': '2330', 'GOOG': 'GOOGL'}
_SHOW = (' Podcast', ' Markets', '游庭皓的')


def consensus(digest: dict, today, days: int = 14, most: int = 5) -> tuple[list, int]:
    """([(標的, 看多的節目, 中性, 看空)], 這段期間的節目數);每個節目只算最近一次有原句佐證的說法。

    兩個以上節目談到、而且至少一個表態才列。同一檔以代號合併(Nvidia、輝達),名稱取最短的中文,沒有中文取最短的。
    """
    import re

    last: dict = {}
    names: dict = {}
    shows = set()
    for show in (digest or {}).values():
        if not isinstance(show, dict):
            continue
        title = str(show.get('name') or '')
        for word in _SHOW:
            title = title.replace(word, '')
        for episode in show.get('episodes') or []:
            day = published_at(episode.get('published')) if isinstance(episode, dict) else None
            if day is None or not 0 <= (today - day.date()).days < days:
                continue
            shows.add(title)
            digested = episode.get('digest')
            for ticker in (digested.get('tickers') if isinstance(digested, dict) else None) or []:
                said = direction(ticker) if isinstance(ticker, dict) else 'unknown'
                name = re.split(r'[（(]', str(ticker.get('name') or ''))[0].strip() if said != 'unknown' else ''
                if not name:
                    continue
                code = str(ticker.get('code') or '').upper()
                key = _SAME_CODE.get(code, code) or name.lower()
                names.setdefault(key, set()).add(name.removesuffix('ADR').strip() or name)
                if (key, title) not in last or day > last[key, title][0]:
                    last[key, title] = (day, said)
    # 有的節目沒寫代號:同名的併回有代號的那一檔
    known = {name.lower(): key for key, found in names.items() for name in found if key != name.lower()}
    rows: dict = {}
    for (key, title), (day, said) in sorted(last.items(), key=lambda item: (item[1][0], item[0]), reverse=True):
        sides = rows.setdefault(known.get(key, key), {})
        sides.setdefault(title, said)
    out = []
    for key, sides in rows.items():
        groups = [[t for t, s in sides.items() if s == kind] for kind in ('bullish', 'neutral', 'bearish')]
        if len(sides) >= 2 and (groups[0] or groups[2]):
            called = min(names[key], key=lambda n: (not re.search(r'[\u4e00-\u9fff]', n), len(n), n))
            out.append((called, *groups))
    out.sort(key=lambda row: (-sum(map(len, row[1:])), row[0]))
    return out[:most], len(shows)
