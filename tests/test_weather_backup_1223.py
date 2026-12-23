"""天氣備援:Open-Meteo 被限流時改用中央氣象署開放資料(使用者 2026-12-23)。"""
import copy
import datetime as dt
import json
from pathlib import Path

import pytest

import morning_report as mr
import weather_cwa as wc
import weather_dedupe as wd

DOCS = json.loads((Path(__file__).parent / "fixtures" / "cwa_week_1223.json").read_text(encoding="utf-8"))   # 12-23 實檔節錄
NAMES = [n for n, _, _ in mr.WEATHER_LOCATIONS]
NOW = dt.datetime(2026, 12, 23, 13, 0, tzinfo=mr.TPE)


def _parse(doc=None, now=NOW):
    return wc.parse(doc or DOCS["019"], "彰化市", "10007010", now)


def _edited(edit):
    doc = copy.deepcopy(DOCS["019"])
    data = doc["cwaopendata"]["Dataset"]
    edit(data, {e["ElementName"]: e["Time"] for e in data["Locations"]["Location"][0]["WeatherElement"]})
    return doc


class _Reply:
    status_code = 200

    def __init__(self, doc):
        self.doc = doc

    def raise_for_status(self):
        pass

    def json(self):
        return self.doc


def _cwa(url, **k):
    return _Reply(DOCS[url[-8:-5]])


def test_every_place_in_the_mail_has_a_backup_town():
    assert set(NAMES) <= set(wc.TOWNS)


def test_real_file_becomes_the_same_shape_as_the_main_source():
    loc = _parse()
    assert (loc["t_min"], loc["t_max"], loc["rain_prob"], loc["label"]) == (19, 24, 10, "晴時多雲")
    assert [w["date"] for w in loc["week"]] == [f"2026-12-{d}" for d in range(23, 30)]
    assert loc["week"][2] == {"date": "2026-12-25", "wd": "五", "t_min": 13, "t_max": 23, "rain_prob": 20}
    assert [w["rain_prob"] for w in loc["week"][3:]] == [None] * 4   # 氣象署寫「-」,不可當成 0%
    assert not {"wind", "gust", "rain_sum"} & set(loc)               # 沒有的不補零


def test_stale_or_incomplete_today_is_refused():
    assert _parse(now=NOW + dt.timedelta(hours=30)) is None          # 超過一天沒更新
    assert _parse(now=NOW - dt.timedelta(days=1)) is None            # 檔案裡沒有今天
    assert _parse(_edited(lambda d, e: [t["ElementValue"].update(ProbabilityOfPrecipitation="-")
                                        for t in e["12小時降雨機率"][:2]])) is None
    assert _parse(_edited(lambda d, e: e["天氣現象"].clear())) is None


def test_early_morning_slots_group_by_day_and_prefer_daytime_sky():
    """清晨六點前的檔案第一格是昨晚或凌晨:昨晚的不算今天,天氣用白天那格。"""
    def edit(data, el):
        data["DatasetInfo"]["IssueTime"] = "2026-12-23T23:00:00+08:00"
        el["天氣現象"][1]["ElementValue"]["Weather"] = "昨晚的雨"
        el["天氣現象"].insert(2, {"StartTime": "2026-12-24T00:00:00+08:00", "ElementValue": {"Weather": "凌晨的霧"}})
        el["最低溫度"].insert(2, {"StartTime": "2026-12-24T00:00:00+08:00", "ElementValue": {"MinTemperature": "-1"}})
    loc = _parse(_edited(edit), dt.datetime(2026, 12, 24, 5, 40, tzinfo=mr.TPE))
    assert loc["week"][0]["date"] == "2026-12-24" and loc["label"] == "晴時多雲"
    assert (loc["t_min"], loc["t_max"]) == (-1, 26)


def test_rate_limited_main_source_falls_back_and_the_card_says_so(monkeypatch):
    class Clock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 23, 13, 0, tzinfo=tz)
    monkeypatch.setattr(mr.dt, "datetime", Clock)

    def limited(url, **k):
        if "open-meteo" in url:
            raise OSError("429 Too Many Requests")
        return _cwa(url)
    monkeypatch.setattr(mr, "_http_get", limited)
    locs = mr.fetch_weather()
    assert [loc["name"] for loc in locs] == NAMES
    page = mr._render_weather_html(locs)
    assert "彰化市</b> 19~24°C 晴時多雲・降雨 10%" in page and "None" not in page
    assert "彰化市、台中北區天氣來源：中央氣象署" in page and page.count(">—</span>") == 4 * len(NAMES)


def test_only_the_missing_place_uses_the_backup():
    main = {"name": "台中北區", "week": [], "t_min": 1, "t_max": 2, "rain_prob": 3, "label": "晴朗"}
    got = wc.fill([main], NAMES, _cwa, NOW)
    assert [x["name"] for x in got] == NAMES and got[1] is main
    assert wc.credit(got) == "（彰化市天氣來源：中央氣象署）" and wc.credit([main]) == ""

    def boom(url, **k):
        raise OSError("down")
    assert wc.fill([main], NAMES, boom, NOW) == [main]
    assert wc.fill([main], NAMES, lambda url, **k: _Reply({"message": "x"}), NOW) == [main]


def test_empty_main_response_is_not_shown_as_zero_degrees(monkeypatch):
    monkeypatch.setattr(mr, "_http_get", lambda *a, **k: _Reply({"daily": {}}))
    assert mr.fetch_weather() == []


def test_backup_places_are_upgraded_before_rendering_but_never_downgraded():
    backup = [{"name": n, "source": wc.SOURCE} for n in NAMES]
    main = [{"name": n} for n in NAMES]
    quotes = {"WEATHER": backup}
    wd.refetch(quotes, lambda: main, len(NAMES))
    assert quotes["WEATHER"] == main
    wd.refetch(quotes, lambda: pytest.fail("主來源齊全就不該再抓"), len(NAMES))
    for worse in ([], main[:1], backup):
        quotes = {"WEATHER": backup}
        wd.refetch(quotes, lambda worse=worse: worse, len(NAMES))
        assert quotes["WEATHER"] is backup
