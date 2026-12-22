"""從實際寄出的新聞段落取回有出處的觀點;取回的是觀點,不當作事實。"""
import datetime as dt
import re

from bs4 import BeautifulSoup

import fallback_recap as fr


def extract(html, news, date, origin):
    """Renderer-added source links count only when they match today's news URLs."""
    if origin not in fr.ALLOWED_ORIGINS:
        return {}
    dt.date.fromisoformat(date)
    urls = {str(n.get('link') or n.get('url') or '')
            for n in news if isinstance(n, dict)}
    urls = {url for url in urls if url.startswith(('https://', 'http://'))}
    soup = BeautifulSoup(html, 'html.parser')
    for node in soup(['script', 'style', 'head']):
        node.decompose()
    active, items = False, []
    for node in soup.find_all(lambda t: t.name in ('h1', 'h2', 'h3', 'p', 'li') or t.has_attr('data-item')):
        if node.name.startswith('h'):
            active = node.get_text().strip() in {'八、科技板塊脈動', '九、其他類股資訊'}
            continue
        if not active or node.find_parent(lambda t: t.name in ('p', 'li') or t.has_attr('data-item')):
            continue
        # 新版排版一則分成幾行(標題、簡介、短段、來源):行與行之間要留分隔
        rows = node.find_all('div', recursive=False) if node.has_attr('data-item') else []
        statement = '\n'.join(r.get_text().strip() for r in rows) or node.get_text().strip()
        links = list(dict.fromkeys(a.get('href') for a in node.find_all('a')))
        if (not statement or len(statement) > fr.MAX_CHARS or not links
                or len(links) > 12 or any(link not in urls for link in links)
                or re.search(r'持倉|持有股數|我的部位|你的部位|組合曝險|PORTFOLIO', statement, re.I)):
            continue
        item = {'statement': statement, 'source_urls': links}
        if item not in items:
            items.append(item)
    return {'date': date, 'analysis_origin': origin,
            'status': 'unvalidated_model_opinion', 'items': items[:fr.MAX_ITEMS]}
