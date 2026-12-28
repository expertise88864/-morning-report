"""把美國官方公布的 FOMC 會議結束日換算成台北的決議與會議紀要公布時刻。"""
import datetime as dt
from zoneinfo import ZoneInfo

#: 2027 年會議結束日(federalreserve.gov,2026-12-09 更新版)。10/26-27 官網標為「貨幣政策策略會議」,
#: 沒有寫明會公布利率決策,先不列;年底再對一次官網。
MEETINGS_2027 = tuple(dt.date(2027, m, d) for m, d in ((1, 27), (3, 17), (4, 28), (6, 9), (7, 28), (9, 15), (11, 17)))

#: 換算期貨隱含利率要知道上一次會議在哪個月(那個月混了新舊利率);跨年後 2027 年的清單自己就夠。
LAST_2026 = dt.date(2026, 12, 9)


def events(meetings, start: dt.date, end: dt.date) -> list[dict]:
    result = []
    for meeting in meetings:
        # 會議紀要在決議後三週、同一時刻公布(聯準會官網)
        for days, title, note in ((0, 'FOMC 利率決策（台北時間）', '決策日前後美股波動放大'),
                                  (21, 'FOMC 會議紀要（台北時間）', '看委員對下次利率的分歧')):
            local = dt.datetime.combine(meeting + dt.timedelta(days=days), dt.time(14), ZoneInfo('America/New_York'))
            taipei = local.astimezone(ZoneInfo('Asia/Taipei'))
            if not days and meeting.month % 3 == 0:      # 3、6、9、12 月那次會更新官員的利率預測
                note += '；這次會公布官員的利率預測（點陣圖）'
            if start <= taipei.date() <= end:
                result.append({'date': taipei.date(), 'time': taipei.strftime('%H:%M'),
                               'title': title, 'note': note, 'impact': 'high'})
    return result
