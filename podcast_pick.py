"""每天 Podcast 只顯示 4 則(使用者 2026-12-11)。

使用者:「不用很詳細的盤勢解讀,主要針對總經、環境、科技狀況(尤其最新科技)以及國際新聞分析;
每天顯示 4 則 podcast,一定要有科技報橘」。節目全部保留(使用者選的),挑選順序:
  1. 科技報橘必定入選(有未顯示的新集時);
  2. 總經/科技/國際類節目優先,盤勢類(MARKET_SHOWS)在還有空位時才補;
  3. 同一類裡,最久沒在信中出現的節目先上 → 每天輪替,不會總是同一檔;
  4. 同一節目一天最多一則。
沒選上的集不標已顯示,隔天仍可入選;超過 load_podcast_digest 的時效就自然過期。
不 import morning_report。
"""
DAILY_LIMIT = 4
MUST_SHOW = "科技報橘"
MARKET_SHOWS = frozenset({"游庭皓的財經皓角", "股癌", "財報狗", "下班經濟學", "投資嗨什麼"})


def _last_shown(state: dict) -> dict:
    """節目名 → 最近一次在信中出現的時間(ISO 字串可直接比大小;沒出現過為空字串)。"""
    out = {}
    for show in (state or {}).values():
        if isinstance(show, dict):
            stamps = [str(ep.get("shown_at")) for ep in show.get("episodes") or [] if ep.get("shown_at")]
            out[show.get("name", "")] = max(stamps, default="")
    return out


def pick_daily(episodes: list[dict], state: dict, limit: int = DAILY_LIMIT, dedup=None) -> list[dict]:
    """`episodes` 已依顯示順序排好(每節目新集在前);回傳入選者,保持原本的顯示順序。

    `dedup` 是晨報的跨節目去重(聯名特輯整集略過、重複重點刪除)。逐一加入候選時就套用:
    跟已入選集是同一場聯名特輯的就跳過、由下一檔補位,四個名額不會被重複內容佔掉;
    重複重點也只在入選集之間刪(外審 PR #78)。"""
    dedup = dedup or (lambda eps: eps)
    last = _last_shown(state)
    first_of_show = {}
    for i, ep in enumerate(episodes):
        first_of_show.setdefault(ep.get("show", ""), i)

    def rank(show):
        tier = 0 if show == MUST_SHOW else 2 if show in MARKET_SHOWS else 1
        return tier, last.get(show, ""), first_of_show[show]

    chosen: list[int] = []
    for show in sorted(first_of_show, key=rank):
        if len(chosen) >= max(0, limit):
            break
        trial = sorted(chosen + [first_of_show[show]])
        if len(dedup([episodes[i] for i in trial])) == len(trial):
            chosen = trial
    return dedup([episodes[i] for i in chosen])
