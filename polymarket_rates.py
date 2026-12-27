"""聯準會利率相關的預測市場;只供顯示。"""
import datetime as dt


HIKE_TOTAL_SLUG = "how-many-fed-rate-hikes-in-2026-20260623190717369"
HIKE_TOTAL_ZH = {f"{n} ({25 * n} bps)": f"累計{n}碼" for n in range(5)}
HIKE_TOTAL_ZH["5+ (125+ bps)"] = "累計5碼以上"
#: 2027 年的合約改成數「宣布升息幾次」,一次升 2 碼也只算一次(合約條文,2026-12-27 核對),名稱不可沿用「碼」。
HIKE_COUNT_SLUG = "how-many-fed-rate-hikes-in-2027"
HIKE_COUNT_ZH = {"0": "不升息", **{str(n): f"升息{n}次" for n in range(1, 8)}, "8+": "升息8次以上"}
# 使用者 2026-10-15:升降息盤只列機率最高前三個(完整選項仍進快照)。
DISPLAY_TOP = 3


def decision_rows(now, *, search, outright, annotate, format_line, is_future,
                  months, outcomes, warn):
    """Nearest three future meetings, including year to disambiguate January."""
    rows = []
    try:
        candidates = [event for event in search("Fed decision", limit=20)
                      if isinstance(event, dict) and not event.get("closed")
                      and str(event.get("title", "")).startswith("Fed Decision in")
                      and is_future(event, now.astimezone(dt.timezone.utc))]
        candidates.sort(key=lambda event: str(event.get("endDate")))
    except Exception as exc:
        warn(f"Fed decisions: {exc}")
        return rows
    seen = set()
    for event in candidates:
        month = str(event.get("title", "")).removeprefix("Fed Decision in").strip(" ?")
        slug = str(event.get("slug") or "")
        year = str(event.get("endDate") or "")[:4]
        if month not in months or not slug or not year.isdigit() or (year, month) in seen:
            continue
        seen.add((year, month))
        if len(seen) > 3:
            break
        try:
            complete = []
            options = outright(slug, outcomes, top=DISPLAY_TOP, min_prob=0.0, capture=complete)
            if options:
                label = f"Fed {year}年{months[month]}決議"
                annotate(f"pulse|fed-decision|{slug}", options, now)
                rows.append({"label": label, "detail": format_line(options), "outcomes": complete,
                             "display_limit": len(options),
                             "source_url": "https://polymarket.com/event/" + slug})
        except Exception as exc:
            warn(f"Fed {year} {month}: {exc}")
    return rows


def total_hikes_row(now, *, events, outright, annotate, format_line, is_future, warn):
    """2026 年的合約數的是幾碼;美東跨年後換成 2027 年的合約,數的是幾次。"""
    # The calendar-year contract closes at US midnight, not Taipei midnight.
    utc = now.astimezone(dt.timezone.utc)
    slug, names, label = HIKE_TOTAL_SLUG, HIKE_TOTAL_ZH, "2026 全年累計升息幅度（1碼=25基點）"
    if utc >= dt.datetime(2027, 1, 1, 4, 59, tzinfo=dt.timezone.utc):
        slug, names, label = HIKE_COUNT_SLUG, HIKE_COUNT_ZH, "2027 全年升息次數"
    try:
        found = events({"slug": slug})
        if not found or found[0].get("closed") or not is_future(found[0], utc):
            return []
        complete = []
        options = outright(slug, names, top=DISPLAY_TOP, min_prob=0.0, capture=complete)
        if not options:
            return []
        annotate(f"pulse|{slug}", options, now)
        return [{"label": label, "detail": format_line(options), "outcomes": complete,
                 "display_limit": len(options),
                 "source_url": "https://polymarket.com/event/" + slug}]
    except Exception as exc:
        warn(f"Fed annual hikes: {exc}")
        return []
