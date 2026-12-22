"""從新聞標題取公司名稱當卡片標籤;不從「受影響標的」反推公司。"""
import re
from news_actor_roles import comparison_target

_NON_ISSUER_PHRASES = re.compile(r"東南亞|統一投信|統一發票|台灣大學")


def companies(item: dict, packet: dict, card: dict | None = None) -> str:
    """找出新聞標題真正在講的公司,回傳顯示用名稱;只是拿來比較的公司不算。"""
    import company_profiles
    from news_events import mentions_entity
    from official_announcements import issuer
    from card_curation import referenced   # card 給了 → 標題點名的公司還要被卡片寫到(10-27)

    names = {str(code): str(value[0] or code)
             for code, value in company_profiles.PROFILES.items()}
    for row in packet.get('tw_universe') or []:
        if isinstance(row, dict) and row.get('code') and row.get('name'):
            names[str(row['code'])] = str(row['name'])
    title = str(item.get('title') or '')
    title_without_homonyms = _NON_ISSUER_PHRASES.sub(' ', title)
    found = []
    official = issuer(item)
    for code, name in names.items():
        # Exclude longer aliases so 台塑 does not match 台塑化.
        probe = title_without_homonyms
        for longer in names.values():
            if name != longer and name in longer:
                probe = re.sub(re.escape(longer), ' ', probe)
        if code == official or (mentions_entity(probe, code, {code: (name,)})
                                and not comparison_target(probe, (name, code))
                                and (card is None or referenced(card, code, (name,)))):
            found.append((title_without_homonyms.find(name) if name in title_without_homonyms else len(title), code, name))
    grouped: dict[str, tuple[int, list[str]]] = {}
    for position, code, name in sorted(found):
        grouped.setdefault(name, (position, []))[1].append(code)
    def label(name: str, codes: list[str]) -> str:
        if len(codes) == 1:
            return f'{name}（{codes[0]}）'
        explicit = [code for code in codes if code == official or re.search(
            rf'(?<![A-Za-z0-9]){re.escape(code)}(?![A-Za-z0-9])', title, re.I)]
        return f'{name}（{"／".join(explicit)}）' if explicit else name
    return '、'.join(label(name, codes) for name, (_, codes) in grouped.items())
