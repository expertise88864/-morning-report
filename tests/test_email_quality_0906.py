"""Final email, not just intermediate Markdown, is the acceptance boundary."""
import copy
from html.parser import HTMLParser

import pytest

import analysis_render as ar
import email_content_audit as audit
import email_size
import email_quality_findings as email_findings
import email_mobile as mobile
import finding_domains
import morning_report as mr
import run_quality


def page(body):
    return '<html><head></head><body class="original">' + body + '</body></html>'


def table(columns=5, rows=2):
    return '<table class="s0"><tr>' + ''.join(f'<th>欄{i}</th>' for i in range(columns)) + '</tr>' + ''.join(
        '<tr>' + ''.join(f'<td><a href="https://example.test/{r}/{i}">值{r}-{i}</a></td>'
                        for i in range(columns)) + '</tr>' for r in range(rows)) + '</table>'


class Tags(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, attrs))


def test_mobile_stacks_wide_table_preserving_content_links_and_classes():
    raw = page(table())
    out = mobile.enhance(raw)
    assert mobile.enhance(out) == out
    assert 'class="original mail-reading"' in out
    assert 'class="s0 mail-data mail-stack"' in out
    assert out.count('class="mail-label"') == 10
    assert 'mail-cell' not in out  # no unused class repeated on every data cell
    for r in range(2):
        for i in range(5):
            assert out.count(f'值{r}-{i}') == 1
            assert f'href="https://example.test/{r}/{i}"' in out
    for _, attrs in Tags(out).tags:
        assert len([a for a in attrs if a[0] == "class"]) <= 1


@pytest.mark.parametrize("body", [table(3), table().replace('<td>', '<td colspan="2">', 1),
                                  table().replace('<th>欄0</th>', '<th></th>', 1)])
def test_small_or_merged_or_unnamed_tables_do_not_stack(body):
    out = mobile.enhance(page(body))
    assert 'class="mail-label"' not in out


def test_nested_layout_is_not_stacked_but_its_data_table_is():
    raw = page('<table role="presentation"><tr><td>' + table() + '</td></tr></table>')
    out = mobile.enhance(raw)
    assert '<table role="presentation" class="mail-reading">' in out
    assert 'class="s0 mail-data mail-stack"' in out


def test_header_text_is_escaped_not_copied_as_markup():
    raw = page(table().replace('欄0', '&lt;img src=x onerror=evil()&gt;', 1))
    out = mobile.enhance(raw)
    assert '<img' not in out and '&lt;img' in out


def test_inline_minimal_email_remains_valid_without_head():
    assert mobile.enhance('<div>備援正文</div>') == '<div>備援正文</div>'


def test_finalization_errors_keep_mail_and_make_quality_defect(monkeypatch):
    def fail(_):
        raise ValueError("private error text")
    monkeypatch.setattr(mobile, "enhance", fail)
    m = {}
    raw = page("完整正文")
    assert audit.finalize("", raw, m) == raw
    assert m["llm"]["email_html"]["mobile_error"] == "ValueError"
    assert "private" not in str(m)
    assert "email_finalization_failed" in {f["code"] for f in run_quality.assess(m)}


def test_final_email_over_gmail_limit_is_reported_without_removing_content():
    payload = "字" * 35000
    html = page(payload)
    manifest = {}
    delivered = audit.finalize("", html, manifest)
    assert payload in delivered
    record = manifest["llm"]["email_html"]
    assert record["html_bytes"] == email_size.sent_bytes(delivered)
    assert record["html_bytes"] > 102 * 1024
    assert record["gmail_safety_margin_bytes"] == 95 * 1024 - record["html_bytes"]
    assert record["gmail_clipping_headroom_bytes"] == 102 * 1024 - record["html_bytes"]
    assert record["gmail_safety_margin_bytes"] < 0
    assert record["gmail_clipping_headroom_bytes"] < 0
    findings = run_quality.assess(manifest)
    assert any(f["code"] == "email_gmail_clipping_risk" and f["severity"] == "degraded"
               for f in findings)


def test_final_email_at_gmail_limit_has_no_clipping_finding():
    manifest = {"llm": {"email_html": {"html_bytes": 102 * 1024}}}
    assert "email_gmail_clipping_risk" not in {f["code"] for f in run_quality.assess(manifest)}


def test_final_email_findings_are_content_domain_and_malformed_record_is_safe():
    codes = {code for code, _, _ in email_findings.assess({
        "missing_sections": ["段落"], "mobile_error": "ValueError",
        "html_bytes": 120_000})}
    assert codes == {"email_content_lost", "email_finalization_failed",
                     "email_gmail_clipping_risk"}
    assert all(finding_domains.finding_domain(code) == finding_domains.DOMAIN_CONTENT
               for code in codes)
    assert email_findings.assess({"html_bytes": {"bad": "shape"}}) == []


def test_heading_in_css_is_not_a_visible_section_and_card_loss_is_detected():
    # 2026-10-19:卡片以「本報解讀：」(Markdown)對上隱形標記(HTML)計數,不再數「→」。
    from legacy_layout import CARD_MARK
    expected = '## ' + ar.SECTION_OTHER + '\n本報解讀：A。\n\n本報解讀：C。'
    html = page('<style>/* ' + ar.SECTION_OTHER + ' */</style><h2>' + ar.SECTION_OTHER
                + '</h2><p>' + CARD_MARK + 'A。</p>')
    diag = audit.audit(expected, html)
    assert diag["missing_sections"] == [] and diag["lost_cards"] == 1
    empty = page('<style>/* ' + ar.SECTION_OTHER + ' */</style>')
    assert audit.audit(expected, empty)["missing_sections"] == [ar.SECTION_OTHER]


def test_trim_budget_measures_the_finished_mail(monkeypatch):
    from test_golden_faults import _golden_quotes
    monkeypatch.setenv("EMAIL_OVERFLOW_MODE", "trim")
    monkeypatch.setattr(mr, "_RUN_MANIFEST", {})
    monkeypatch.setattr(mr, "_DEGRADED_STEPS", [])
    monkeypatch.setattr(mr, "_render_journals_html",
                        lambda *a, **k: "JOURNAL_SENTINEL" + table(5, 110))
    # The fixture must exceed 95 KB with the optional table and fit without it
    # (2026-12-28: optional end tags are dropped above 97 KB, so the table grew from 70 to 110 rows).
    html = mr.render_html(_golden_quotes(), {"error": "fixture"}, {"error": "fixture"},
                          "## 八、科技板塊脈動\n" + "測" * 24000, "2026-09-06", "每日報")
    assert "JOURNAL_SENTINEL" not in html
    assert email_size.sent_bytes(html) <= 95 * 1024
    assert mr._RUN_MANIFEST["llm"]["email_html"]["html_bytes"] == email_size.sent_bytes(html)


def test_weekend_and_minimal_renderer_diagnostics_describe_returned_html(monkeypatch):
    monkeypatch.setattr(mr, "_RUN_MANIFEST", {})
    html = mr.render_weekend_digest_html("2026-09-06", table(), "", "", "", "")
    diag = mr._RUN_MANIFEST["llm"]["email_html"]
    assert diag["styles"] == "inline" and diag["html_bytes"] == email_size.sent_bytes(html) and diag["stored_bytes"] == len(html.encode("utf-8"))
    assert diag["gmail_safety_margin_bytes"] == 95 * 1024 - diag["html_bytes"]
    minimal = mr._render_minimal_html({}, {}, {}, "## 九、其他類股資訊\n傳導:A → B。",
                                      "2026-09-06", "每日報")
    diag = mr._RUN_MANIFEST["llm"]["email_html"]
    assert diag["mobile"] == "inline_fallback" and diag["lost_cards"] == 0
    assert diag["html_bytes"] == email_size.sent_bytes(minimal)
    assert diag["gmail_clipping_headroom_bytes"] == 102 * 1024 - diag["html_bytes"]


@pytest.mark.parametrize("tech,other", [(9, 9), (12, 10)])
def test_production_sized_report_reaches_final_html_without_missing_sectors(monkeypatch, tech, other):
    from test_analysis_cap_0905 import _render
    from test_golden_faults import _golden_quotes
    monkeypatch.setattr(mr, "_RUN_MANIFEST", {})
    monkeypatch.setattr(mr, "_DEGRADED_STEPS", [])
    def no_network(*args, **kwargs):
        raise AssertionError("Rendering must not fetch")
    monkeypatch.setattr(mr, "_http_get", no_network)
    monkeypatch.setattr(mr.requests, "get", no_network)
    analysis, _ = _render(tech, other)
    analysis = 'PREAMBLE_MUST_NOT_REACH_EMAIL\n' + analysis
    html = mr.render_html(copy.deepcopy(_golden_quotes()), {"error": "fixture"},
                          {"error": "fixture"}, analysis,
                          "2026-09-06", "每日報")
    diag = mr._RUN_MANIFEST["llm"]["email_html"]
    assert 'PREAMBLE_MUST_NOT_REACH_EMAIL' not in html
    assert diag["missing_sections"] == [] and diag["lost_cards"] == 0
    import reader_selection
    shown_o, shown_t = (min(reader_selection.FRONT_LIMIT_OTHER, other),
                        min(reader_selection.FRONT_LIMIT_TECH, tech))   # 10-29:科技 6、其他 10
    assert diag["chain_counts"][ar.SECTION_OTHER] == {"expected": shown_o, "html": shown_o}
    assert diag["chain_counts"][ar.SECTION_TECH] == {"expected": shown_t, "html": shown_t}
    assert "<style" not in html and diag["styles"] == "inline"
    # 2026-10-19 使用者:比照備援 —— 沒有總經段、讀者看不到箭頭與「本報解讀」標籤。
    assert html.index(ar.SECTION_TECH) < html.index(ar.SECTION_OTHER)
    assert ar.SECTION_MACRO not in html
    other_at = html.index(ar.SECTION_OTHER)
    cards = html[html.index(ar.SECTION_TECH):html.find('<h2', other_at) % (len(html) + 1)]
    assert '傳導:' not in html and '→' not in cards and '本報解讀' not in html
