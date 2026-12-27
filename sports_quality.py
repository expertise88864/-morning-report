"""體育資料的來源狀態與數字顯示輔助;不推測結果、不連網。"""
import re
import sys


def cpbl_result_note(game: dict) -> str:
    """Flag a short final feed record, without guessing cancellation or rain.

    Shortened official games remain visible. The feed's normal inning count is
    not a rule for legal completion; without a finish reason we qualify it.
    """
    try:
        inning = float(game.get('current_period_id'))
        normal = float(game.get('minimum_periods'))
        if (inning.is_integer() and normal.is_integer() and 0 < inning < normal
                and game.get('status_type') == 'status.type.final'):
            print('::warning::CPBL 結束狀態待確認（局數與完賽標記需核對）', file=sys.stderr)
            return f'來源標示結束，但僅列至第 {int(inning)} 局；結束方式待確認，比分暫列'
    except (TypeError, ValueError, OverflowError):
        pass
    return ''


def mlb_summary(stat: dict, group: str) -> str:
    fields = (('inningsPitched', 'IP'), ('earnedRuns', 'ER'), ('strikeOuts', 'K'), ('baseOnBalls', 'BB'), ('era', 'ERA'))
    if group == 'hitting':
        fields = (('hits', 'H'), ('atBats', 'AB'), ('homeRuns', 'HR'), ('rbi', 'RBI'),
                  ('baseOnBalls', 'BB'), ('strikeOuts', 'K'), ('runs', 'R'))
    parts = [f'{stat[k]} {label}' for k, label in fields if stat.get(k) is not None]
    return ', '.join(parts) if parts else str(stat.get('summary') or '')


def _set_complete(hi: int, lo: int, event: str) -> bool:
    # 12-10/11 實信:Next Gen ATP Finals 每盤先拿 4 局(3-3 搶七),4-1 是完整的一盤。
    if re.search(r'next\s*gen', event, re.I):
        return hi == 4 and lo <= 3
    return hi >= 6 and hi - lo >= 2 or hi == 7 and lo == 6


def tennis_note(comp: dict, event: str = '') -> str:
    """產生網球比分的備註,例如退賽、不戰而勝或比分不完整。"""
    status = (comp.get('status') or {}).get('type') or {}
    text = ' '.join(str(status.get(k) or '') for k in ('name', 'description', 'detail', 'shortDetail'))
    if re.search(r'retir', text, re.I):
        return '退賽結束'
    if re.search(r'walkover', text, re.I):
        return '不戰而勝'
    if re.search(r'default|disqualif', text, re.I):
        return '判決勝負'
    players = comp.get('competitors') or []
    if len(players) != 2:
        return ''
    left, right = [p.get('linescores') or [] for p in players]
    if not left and not right:
        return ''
    if len(left) != len(right):
        return '比分資料不完整'
    try:
        for a, b in zip(left, right):
            hi, lo = sorted((int(a['value']), int(b['value'])), reverse=True)
            if not _set_complete(hi, lo, str(event or '')):
                return '非完整盤數，結束方式待確認'
    except (ValueError, TypeError, KeyError):
        return '比分資料不完整'
    return ''


#: 網球查詢會混進別的運動(12-27 實信:板球「悉尼六人隊」):標題要看得出是網球。
_TENNIS = re.compile(r'網球|網壇|網協|(?<![A-Za-z])(?:ATP|WTA|ITF|tennis|Wimbledon|THE SIX)(?![A-Za-z])|大滿貫|大師賽|球王|球后|台維斯盃|[澳法溫美]網|公開賽'
                     r'|種子|搶七|直落[二三2３3]|[男女][單雙]|黃澤林|張之臻|曾俊欣|吳易昺|商竣程|布雲朝克特|鄭欽文|王欣瑜|謝淑薇|詹詠然|詹皓晴|梁恩碩|盧彥勳', re.I)
#: 部落格平台、機器翻譯站與時尚網站的運動八卦(12-27 實信)。
_WEAK_SITE = re.compile(r'vocus|方格子|Martin Cid|馬丁西德|JUKSY', re.I)


def about_tennis(title: str) -> bool:
    from render_utils import _TENNIS_PLAYER_ZH as players
    return bool(_TENNIS.search(title)) or any(k.lower() in title.lower() or v in title for k, v in players.items())


def news_allowed(entry: dict) -> bool:
    title = str(entry.get('title') or '')
    if _WEAK_SITE.search(title):
        return False
    # Promotional programme schedules are not result/news reports, even if freshly reposted.
    # 2026-10-14 使用者:門票/賽程懶人包與 365Scores 機翻比賽報告也是低資訊頁。
    return not re.search(r'轉播預告|轉播表|直播連結|無廣告.*體育|免費直播|回饋列車.*小球員|特別感謝.*支持與陪伴'
                         r'|怎麼買|懶人包|整理一次看|-\s*365Scores\s*$|比賽報告、統計數據'
                         r'|-\s*Facebook\s*$|#[^\d\s]\S*.*#[^\d\s]\S*|賽事直播\s*[|｜]\s*DAZN|^\s*\[全部\]|直播.*-\s*懂球帝\s*$|^(?!.*_網球新聞)(?=.*(?:賽程賽果|賽果比分|籤表)).*-\s*懂球帝\s*$|巴掌格鬥|拳擊|(?<![A-Za-z])(?:UFC|MMA)(?![A-Za-z])', title)   # 11-27、11-29 實信


def tennis_score(win: dict, lose: dict) -> str:
    """Same provider set scores, with explicit finish status handled separately."""
    try:
        wls, lls = win.get('linescores') or [], lose.get('linescores') or []
        if not wls or len(wls) != len(lls):
            return ''
        sets = []
        for a, b in zip(wls, lls):
            av, bv = int(a['value']), int(b['value'])
            segment = f'{av}-{bv}'
            tb = b if av > bv else a
            if tb.get('tiebreak') is not None:
                segment += f"({int(tb['tiebreak'])})"
            sets.append(segment)
        return ' '.join(sets)
    except (ValueError, TypeError, KeyError):
        return ''
