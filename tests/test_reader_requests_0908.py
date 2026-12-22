"""Reader acceptance criteria from the actual scheduled September 8 email."""
import copy

import analysis_render_depth as depth
import econ_terms
import email_mobile
import reader_prose
import render_utils


def test_rotation_keeps_one_rectangular_table_on_mobile():
    rot = {'table': [{'industry': '金融保險業', 'median_5d': 5.4,
                     'relative': 4.6, 'members': 15, 'up_5d': 15}],
           'market_median': .8, 'strong': [('金融保險業', 5.4, 4.6, 15)]}
    html = email_mobile.enhance('<html><head></head><body>' +
        render_utils._render_sector_rotation_table(rot, {}) + '</body></html>')
    table = html.split('<table', 1)[1].split('</table>')[0]
    assert 'data-mobile-layout' in table and 'mail-stack' not in table
    assert table.count('<th ') == 4 and table.count('<td ') == 4   # 12-22:相對大盤併入第二欄
    assert '+5.4%' in table and 'white-space:nowrap' not in table


def test_missing_entities_still_get_named_company_and_separate_link():
    packet = {'news': [{'source_item_id': 'n', 'title': '輝達展望成長',
                       'url': 'https://example.com/news'}]}
    card = {'source_item_id': 'n', 'why_it_matters': '訂單延續。'}
    original = copy.deepcopy(card)
    text = depth._news_line(card, packet)
    # 2026-10-20:主體與內文同一段(Markdown 分兩行),標題不印,原文連結接在第一句後。
    # 2026-10-21:比照備援「公司（代號，簡介）：」。
    assert text.startswith('**輝達（NVDA') and '**：\n本報解讀：訂單延續（[原文](' in text
    assert '輝達展望成長' not in text
    assert card == original


def test_calendar_translates_actual_untranslated_titles():
    for english, chinese in [('Main Refinancing Rate', '主要再融資利率'),
                             ('Monetary Policy Statement', '貨幣政策聲明'),
                             ('ECB Press Conference', '歐洲央行記者會'),
                             ('Core PPI m/m', '核心生產者物價指數月增率'),
                             ('Core CPI y/y', '核心消費者物價指數年增率')]:
        assert chinese in econ_terms.annotate(english)


def test_score_explanation_hidden_without_changing_source():
    text = '系統計分在美股休市下只採台灣本地訊號：淨結果為 -1。內部多空並存。'
    out = reader_prose.public_sections('## 我的明確立場\n立場：中性\n' + text)
    assert '系統計分' not in out and '內部多空並存。' in out
    article = '## 九、其他類股資訊\n' + text
    assert reader_prose.public_sections(article) == article


def test_legitimate_compound_risk_text_survives():
    text = '地緣政治風險：油價上升。下行風險：需求轉弱。'
    assert reader_prose.clean_text(text) == text


def test_local_multiline_and_legacy_projection_do_not_drop_text():
    # 2026-10-19:台灣本地動態維持獨立段落(十、),不再分派進八/九。
    md = '## 十、台灣本地動態\n- 第一行\n第二行\n\n## 我的明確立場\n立場：中性\n'
    assert '第二行' in reader_prose.public_sections(md)
    obj = {'taiwan_local': [{'what': '第一行\n第二行', 'impact': '影響A\n影響B'}]}
    result = reader_prose.public_sections(md, obj)
    assert all(s in result for s in ('## 十、台灣本地動態', '第一行', '第二行'))
    assert reader_prose.public_sections(result) == result


def test_item_nine_hides_observation_window_but_keeps_reasoning_and_state():
    """User attachment item 9: '刪除 影響觀察窗 量級依據'; keep the reasoning, not labels."""
    card = {'source_item_id': 'n', 'why_it_matters': '需求待確認。', 'horizon': '1-4w',
            'why_this_magnitude': '尚無合約金額。', 'confirmation_signal': '等待營收公告。',
            'materiality': 'high'}
    original = copy.deepcopy(card)
    rendered = depth._news_line(card)
    assert '影響觀察窗' not in rendered and '1–4 週' not in rendered
    # 2026-10-20 使用者精簡:量級說明不再進卡片(仍驗證)。
    assert '量級依據' not in rendered and '尚無合約金額' not in rendered
    assert '等待營收公告' in rendered and card == original
