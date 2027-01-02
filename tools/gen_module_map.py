# -*- coding: utf-8 -*-
"""產生 docs/MODULES.md(模組地圖)。

說明文字取自每個模組開頭 docstring 的第一句,所以改模組說明就等於改地圖,不必維護兩份。
這裡只宣告「哪個模組屬於哪一組」。新增、改名或刪除根目錄模組之後執行:

    python tools/gen_module_map.py          # 重寫 docs/MODULES.md
    python tools/gen_module_map.py --check  # 只檢查是否過期(CI 由 tests/test_project_docs.py 執行)
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "MODULES.md"

#: (組名, 這一組負責什麼, 模組清單)。依資料在系統裡流動的順序排列。
GROUPS: tuple[tuple[str, str, str], ...] = (
    ("1. 主流程", "把一天的工作串成八個階段;從 `main()` 與 `_PIPELINE` 讀起。",
     "morning_report app_context num_utils"),
    ("2. 新聞抓取與篩選", "決定去哪裡找新聞、哪些留下、哪些值得讀全文。",
     "extra_news world_desk tech_desk told_before follow_up gnews_registry gnews_resolve fetch_plan fulltext_fetch source_depth source_text news_rules news_coverage "
     "news_display_quality news_staleness news_taxonomy_guard news_identity_guards news_ids announcement_filter "
     "official_announcements mover_news finance_editorial tw_policy_sources local_news_routing local_news_event_dates "
     "world_severity typhoon_staleness content_risk company_ingress"),
    ("3. 事件辨識與長期記憶", "認出多篇報導是同一件事,並跨日追蹤它的發展。",
     "news_events news_clusters news_cluster_selection event_identity event_actions event_graph event_score cross_lang "
     "entity_alias subject_identity story_ledger news_memory news_memory_selection news_research_context "
     "news_research_runtime news_temporal_context release_series week_review week_themes week_outlook priced_in week_risk macro_board news_slots"),
    ("4. 市場資料與交易日", "行情、總經、交易日曆,以及資料過期或缺漏時的補救。",
     "us_market_session us_quote_backup us_quote_recovery us_earnings session_calendar tw_holidays official_quotes t86_archive bar_gaps second_source index_open trading_halts "
     "corporate_splits futures_roll taiex_close market_fresh macro_observation_time fomc_calendar event_clock "
     "calendar_uncertainty scenario_window data_quality net_retry taifex_open taifex_night official_numbers sector_rotation market_facts futures_desk night_clock news_clock prior_chapters same_facts fed_odds reaction_table co_move open_mood index_drivers market_rules nowcast"),
    ("5. 預測、計分與回測", "數值預測與選股研究;係數凍結,改動須有回測證據。",
     "model_confidence model_history_store history_quality valuation forecast_shadow fair_00662 fz_score factor_ic alpha_factors overfit_check "
     "backtest_runner portfolio_risk calibration_table"),
    ("6. 證據包與提示詞", "把素材編號、控制長度,組成送給模型的內容。",
     "evidence_packet evidence_registry evidence_namespaces evidence_serialize news_normalize news_facts source_registry "
     "signal_tensions tension_refs sector_map payload_budget payload_compact payload_history_context "
     "payload_history_dates prompt_profiles writing_rules news_impact reader_evidence_writing instrument_registry"),
    ("7. 呼叫大型語言模型", "供應商轉接、重試、備援、費用與輸出格式的還原。",
     "llm_config llm_http llm_telemetry llm_pricing deepseek_responses deepseek_calendar gemini_adapter "
     "extractor_failover completion_contract json_contract json_parse_diagnostic json_segments json_stray_brace "
     "schema_budget repair_contract_context newsroom newsroom_checks news_graphic"),
    ("8. 分析結果的驗證", "模型寫完之後,由程式檢查證據、數字、立場與因果說法。",
     "analysis_schema analysis_contracts analysis_validate analysis_grounding analysis_depth analysis_stages "
     "analysis_crosscheck analysis_metrics analysis_origin analysis_recap claim_map legacy_evidence evidence_autocite evidence_context "
     "evidence_units headline_amounts target_price numeric_evidence_audit legacy_actor_guard news_actor_roles "
     "price_reaction_guard reader_causality_guard reader_hedge_0921 reader_hedge_causality_guard "
     "reader_price_causality_guard conclusion_guard figure_guard day_words record_words stance_authority stance_score_alignment stance_score_claims "
     "quality_rejection_detail llm_postprocess"),
    ("9. 觀察點與備援延續", "昨天說要觀察的事,今天有沒有交代。",
     "call_ledger headlines_only news_corrections data_watch legacy_watch watch_assessment watch_expiry fallback_delivered fallback_recap fallback_recap_runtime "
     "fallback_watch_gap"),
    ("10. 給讀者的文字整理", "標題、排序、用語與來源連結;不改證據、不改分數。",
     "analysis_render analysis_render_depth card_curation editorial_priority reader_editorial reader_fact_labels "
     "reader_prose reader_revision reader_selection brief_theme brief_blocks deep_read impact_path guidance prose_lint figure_wording cause_rule plain_terms one_event ahead econ_dates base_rates podcast_card weather_card market_table period_card sunday_page week_watch week_data week_overview week_figures week_checks outlook_2027 tsmc_day cpi_day fed_day big_day revenue_table forecast_review report_polish report_tidy news_heading industry_class "
     "company_profiles econ_terms sector_readout top5_readout content_overlap source_link_policy source_placement "
     "session_wording traditional_guard prose_join weekend_quality journal_selection derm_papers weather_dedupe weather_cwa"),
    ("11. Email 版面", "HTML 元件、手機閱讀與信件大小。",
     "render_utils daily_chart email_mobile email_markup email_size email_inline mail_design mail_spec mail_tables mail_tidy mail_charts mail_figures daily_figures mail_wide mail_wayfinding mail_subject link_shorten email_style_dictionary email_syntax_compact "
     "email_content_audit email_quality_findings legacy_layout reading_guide"),
    ("12. Podcast", "獨立排程轉錄與摘要,晨報只讀結果。",
     "podcast_digest podcast_pick podcast_reupload podcast_dates podcast_input podcast_prompt_context podcast_evidence "
     "podcast_stance claim_ledger podcast_quotes podcast_topic podcast_overlap podcast_comparison podcast_revision gooaye_radar"),
    ("13. 體育與預測市場", "只供顯示,不進任何投資模型。",
     "sports_season sports_quality sports_news_selection nba_scoreboard apbc tennis_market_context tennis_news_context "
     "polymarket_binary polymarket_outcomes polymarket_rates polymarket_pulse_history polymarket_local_elections"),
    ("14. 執行紀錄、寄送與狀態", "確保信寄得出去、只寄一次,且出錯看得見。",
     "run_manifest run_recording run_quality quality_metrics finding_domains degradation_registry health_trends delivery_contract "
     "delivery_sla schedule_window receipt_handoff receipt_freshness state_store state_publish state_migrations"),
    ("15. 發佈門檻", "程式上線前的檢查;`_delivery*.py` 由多個專案共用。",
     "_delivery _delivery_review delivery_destination _test_delivery _test_delivery_review"),
)

#: 共用檔不為了地圖改它的英文說明,中文寫在這裡。
OVERRIDES = {
    "_delivery": "推送到 main 之前,向 GitHub 查證同一個 commit 的完整 CI 結果",
    "_delivery_review": "推送到 main 之前,確認整個 PR 已通過外部模型審查",
    "_test_delivery": "發佈門檻的離線測試",
    "_test_delivery_review": "PR 審查門檻的離線測試",
}


#: 括號裡出現這些字就是開發註記(哪天、誰要求、從哪裡拆出),地圖不列。
_DEV_NOTE = r"使用者|實信|抽出|搬出|外審|A5-|G1|20\d\d-\d\d"
_OPEN, _CLOSE = "(\uff08", ")\uff09"   # 半形與全形括號;全形用碼位寫,避免編輯時被轉成半形
_PAREN = "[{o}][^{o}{c}]*(?:[{o}][^{o}{c}]*[{c}][^{o}{c}]*)*[{c}]".format(o=_OPEN, c=_CLOSE)


def _drop_dev_notes(text: str) -> str:
    return re.sub(_PAREN, lambda m: "" if re.search(_DEV_NOTE, m.group()) else m.group(), text)


def summary(path: Path) -> str:
    """模組說明第一行的第一句(去掉粗體記號、模組自稱與句號)。第一行要自成一句,測試會檢查括號成對。"""
    if path.stem in OVERRIDES:
        return OVERRIDES[path.stem]
    doc = (ast.get_docstring(ast.parse(path.read_text(encoding="utf-8"))) or "").strip()
    first = (doc.splitlines() or [""])[0]
    first = _drop_dev_notes(re.split(r"。", first, maxsplit=1)[0].replace("**", ""))
    first = re.sub(r"^%s(?:\.py)?\s*[—-]+\s*" % re.escape(path.stem), "", first)
    return first.rstrip(";:, \uff1b\uff1a\uff0c").replace("|", "\\|")


def modules() -> set[str]:
    return {p.stem for p in ROOT.glob("*.py")}


def problems() -> list[str]:
    """宣告與實際檔案的差異:漏列、已刪除、重複。"""
    listed = [m for _, _, names in GROUPS for m in names.split()]
    actual = modules()
    return ([f"未分組:{m}" for m in sorted(actual - set(listed))]
            + [f"檔案不存在:{m}" for m in sorted(set(listed) - actual)]
            + [f"重複列出:{m}" for m in sorted({m for m in listed if listed.count(m) > 1})])


def render() -> str:
    out = ["# 模組地圖", "",
           "> 本檔由 `python tools/gen_module_map.py` 產生,請勿手改。說明取自各模組開頭的第一句。",
           "> 系統如何運作請先看 [ARCHITECTURE.md](ARCHITECTURE.md)。", ""]
    for title, purpose, names in GROUPS:
        out += [f"## {title}", "", purpose, "", "| 模組 | 負責什麼 |", "|---|---|"]
        out += [f"| [`{m}`](../{m}.py) | {summary(ROOT / f'{m}.py')} |" for m in names.split()]
        out.append("")
    return "\n".join(out)


def main(argv: list[str]) -> int:
    found = problems()
    if found:
        print("模組分組需要更新(tools/gen_module_map.py 的 GROUPS):\n  " + "\n  ".join(found), file=sys.stderr)
        return 1
    text = render()
    if "--check" in argv:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
        if current != text:
            print("docs/MODULES.md 已過期,請執行 python tools/gen_module_map.py", file=sys.stderr)
            return 1
        return 0
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"已寫入 {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
