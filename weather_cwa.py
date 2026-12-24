"""天氣備援:中央氣象署「鄉鎮未來 1 週預報」開放資料(使用者 2026-12-23:「加一個備用天氣來源」)。

主來源 Open-Meteo 對 GitHub 的共用 IP 限流時(12-23 實信兩地都 429,信上沒有天氣),
缺的地點改用這裡補。氣象署把開放資料放在 AWS 公開資料庫,免帳號、免金鑰、允許匿名下載
(https://registry.opendata.aws/cwa_opendata/)。不抓氣象署官網頁面:官網防火牆會擋程式(12-23 實測 403)。
備援比主來源少兩樣,一律照實留空、不補零:
  - 降雨機率只公布前三天,第四天起是「-」→ `None`,畫面顯示「—」;
  - 沒有陣風與雨量 → 不給 `wind`/`gust`/`rain_sum`,本報的停班停課風雨預測當天不算
    (颱風警報與人事總處公告是另外的來源,不受影響)。
不 import morning_report;抓取函式由呼叫端傳入。
"""
from __future__ import annotations

import datetime as dt

SOURCE = "中央氣象署"
URL = "https://cwaopendata.s3.ap-northeast-1.amazonaws.com/Forecast/F-D0047-{}.json"
#: 晨報的地點名 → (縣市檔案編號, 鄉鎮代碼);019=彰化縣、075=臺中市
TOWNS = {"彰化市": ("019", "10007010"), "台中北區": ("075", "66000050")}
MAX_AGE = dt.timedelta(hours=24)   # 氣象署每天更新數次;超過一天沒更新就不用
_WANTED = {"最高溫度": "MaxTemperature", "最低溫度": "MinTemperature",
           "12小時降雨機率": "ProbabilityOfPrecipitation", "天氣現象": "Weather"}


def _numbers(values: list) -> list[int]:
    return [int(v) for v in values if str(v).lstrip("-").isdigit()]   # 「-」= 氣象署未公布


def parse(doc: dict, name: str, geocode: str, now: dt.datetime) -> dict | None:
    """一份縣市檔 → 與 `fetch_weather()` 同形狀的一個地點;過期或今天的資料不完整就回 None。"""
    data = doc["cwaopendata"]["Dataset"]
    if now - dt.datetime.fromisoformat(data["DatasetInfo"]["IssueTime"]) > MAX_AGE:
        return None
    today = now.date()
    town = next(t for t in data["Locations"]["Location"] if t["Geocode"] == geocode)
    days: dict[dt.date, dict[str, list]] = {}      # 日期 → 欄位 → [(開始小時, 值)]
    for element in town["WeatherElement"]:
        field = _WANTED.get(element["ElementName"])
        for slot in element["Time"] if field else []:
            start = dt.datetime.fromisoformat(slot["StartTime"])
            if start.date() >= today:
                days.setdefault(start.date(), {}).setdefault(field, []).append(
                    (start.hour, slot["ElementValue"].get(field)))
    week = []
    for date, got in sorted(days.items()):
        high, low, rain = (_numbers([v for _, v in got.get(k, [])]) for k in (
            "MaxTemperature", "MinTemperature", "ProbabilityOfPrecipitation"))
        if high and low:
            week.append({"date": date.isoformat(), "wd": "一二三四五六日"[date.weekday()],
                         "t_min": min(low), "t_max": max(high), "rain_prob": max(rain, default=None)})
    # 渲染端把第一格當今天;今天缺任何一項就寧可沒有這個地點,也不拿明天冒充今天
    if not week or week[0]["date"] != today.isoformat() or week[0]["rain_prob"] is None:
        return None
    sky = [(not 6 <= hour < 18, text) for hour, text in days[today].get("Weather", [])
           if isinstance(text, str) and text.strip()]   # 白天優先
    if not sky:
        return None
    return {"name": name, "source": SOURCE, "label": min(sky, key=lambda x: x[0])[1], "week": week,
            **{k: week[0][k] for k in ("t_min", "t_max", "rain_prob")}}


def fill(locs: list[dict], names: list[str], http_get, now: dt.datetime) -> list[dict]:
    """主來源缺的地點用氣象署補上,維持 `names` 的順序;補不到就維持缺席(晨報不可斷)。"""
    have = {loc["name"]: loc for loc in locs}
    for name in names:
        if name in have or name not in TOWNS:
            continue
        number, geocode = TOWNS[name]
        try:
            response = http_get(URL.format(number), timeout=20)
            response.raise_for_status()
            got = parse(response.json(), name, geocode, now)
        except Exception as exc:  # noqa: BLE001 - 備援失敗只少一個地點
            print(f"[weather] {name} 氣象署備援失敗: {type(exc).__name__}", flush=True)
            continue
        print(f"[weather] {name} 氣象署備援:{'補上' if got else '沒有今天的完整資料'}", flush=True)
        if got:
            have[name] = got
    return [have[n] for n in names if n in have]


def credit(locs: list[dict] | None) -> str:
    """用到備援的地點要標明來源;全部來自主來源時不顯示。"""
    names = [str(loc["name"]) for loc in locs or [] if loc.get("source") == SOURCE]
    return f"（{'、'.join(names)}天氣來源：{SOURCE}）" if names else ""
