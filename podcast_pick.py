"""每天 Podcast:平常 4 則,有股癌新集時 5 則(使用者 2026-12-11)。

使用者:「不用很詳細的盤勢解讀,主要針對總經、環境、科技狀況(尤其最新科技)以及國際新聞分析」,
並定下配額:「科技報橘 1 則、盤勢類一到兩則(有股癌則 2 則,沒有則 1 則)、其他總經科技國際 2 則」。
  1. 科技報橘 1 則;
  2. 盤勢類:有股癌新集 → 股癌 + 再 1 則;沒有 → 1 則。順序 股癌 > 財報狗 > 其他(最久沒出現的先);
  3. 總經/科技/國際 2 則,最久沒在信中出現的節目先上 → 每天輪替;
  4. 某類沒有新集時,空位由其他類補,總數仍是 4(有股癌 5);同一節目一天最多一則。
沒選上的集不標已顯示,隔天仍可入選;超過 load_podcast_digest 的時效就自然過期。
不 import morning_report。
"""
FOCUS_SLOTS = 2
MUST_SHOW = "科技報橘"
MARKET_ORDER = ("股癌", "財報狗")   # 盤勢保留名額的優先順序,其餘盤勢節目輪替
MARKET_SHOWS = frozenset({"游庭皓的財經皓角", "下班經濟學", "投資嗨什麼", *MARKET_ORDER})


def _last_shown(state: dict) -> dict:
    """節目名 → 最近一次在信中出現的時間(ISO 字串可直接比大小;沒出現過為空字串)。"""
    out = {}
    for show in (state or {}).values():
        if isinstance(show, dict):
            stamps = [str(ep.get("shown_at")) for ep in show.get("episodes") or [] if ep.get("shown_at")]
            out[show.get("name", "")] = max(stamps, default="")
    return out


def pick_daily(episodes: list[dict], state: dict, dedup=None) -> list[dict]:
    """`episodes` 已依顯示順序排好(每節目新集在前);回傳入選者,保持原本的顯示順序。

    `dedup` 是晨報的跨節目去重(聯名特輯整集略過、重複重點刪除)。逐一加入候選時就套用:
    跟已入選集是同一場聯名特輯的,改試該節目下一集或由下一檔補位,名額不會被重複內容佔掉;
    重複重點也只在入選集之間刪(外審 PR #78)。"""
    dedup = dedup or (lambda eps: eps)
    last = _last_shown(state)
    by_show: dict[str, list[int]] = {}   # 節目 → 候選集(新→舊)
    for i, ep in enumerate(episodes):
        by_show.setdefault(ep.get("show", ""), []).append(i)
    chosen: list[int] = []

    def take(shows, cap):
        for show in shows:
            if len(chosen) >= cap or any(episodes[i].get("show", "") == show for i in chosen):
                continue
            for idx in by_show[show]:
                trial = sorted(chosen + [idx])
                if len(dedup([episodes[i] for i in trial])) == len(trial):
                    chosen[:] = trial
                    break

    def stale(show):
        return last.get(show, ""), by_show[show][0]
    market = sorted((s for s in by_show if s in MARKET_SHOWS), key=lambda s: (
        MARKET_ORDER.index(s) if s in MARKET_ORDER else len(MARKET_ORDER), *stale(s)))
    focus = sorted((s for s in by_show if s not in MARKET_SHOWS and s != MUST_SHOW), key=stale)
    take([MUST_SHOW] if MUST_SHOW in by_show else [], 1)
    take(market, len(chosen) + 1)
    # 股癌**實際入選**才開盤勢第二則與第五個名額(股癌若是聯名重複被排除,仍是 4 則;外審 PR #78 第 4 輪)
    gooaye_in = any(episodes[i].get("show") == MARKET_ORDER[0] for i in chosen)
    limit = 1 + (2 if gooaye_in else 1) + FOCUS_SLOTS        # 平常 4 則,有股癌 5 則
    take(market, len(chosen) + (1 if gooaye_in else 0))
    take(focus, len(chosen) + FOCUS_SLOTS)
    take(focus, limit)    # 某類不足時,空位由其他類補
    take(market, limit)
    return dedup([episodes[i] for i in chosen])
