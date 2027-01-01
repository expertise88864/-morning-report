"""DeepSeek 尖峰計價不適用的北京假日清單(已對官方行事曆查證)。"""

from datetime import datetime

# DeepSeek's peak hours apply Monday–Friday, excluding Chinese public holidays.
# These are the full State Council holiday periods, including observed
# weekdays. Make-up working weekends remain off-peak under DeepSeek's wording.
# Sources: https://api-docs.deepseek.com/quick_start/pricing/
# https://www.beijing.gov.cn/cs/gncs/zcwj/202603/t20260327_4568275.html
# https://www.gov.cn/zhengce/zhengceku/202611/content_7085102.htm (2027, 国办发明电〔2026〕10号)
# 每年 11 月國務院公布隔年假日後要補一年;沒補的年份平日尖峰時段估不出成本(晨報 06:00 是離峰,不受影響)。
_HOLIDAY_RANGES = {2026: (
    ((1, 1), (1, 3)),
    ((2, 15), (2, 23)),
    ((4, 4), (4, 6)),
    ((5, 1), (5, 5)),
    ((6, 19), (6, 21)),
    ((9, 25), (9, 27)),
    ((10, 1), (10, 7)),
), 2027: (
    ((1, 1), (1, 3)),
    ((2, 5), (2, 13)),
    ((4, 3), (4, 5)),
    ((5, 1), (5, 5)),
    ((6, 9), (6, 9)),
    ((9, 15), (9, 15)),
    ((10, 1), (10, 7)),
)}


class UnknownPricingCalendar(ValueError):
    """The provider's holiday exception cannot be priced for this year."""


def is_offpeak_day(beijing: datetime) -> bool:
    """True for a weekend or verified public holiday in Beijing."""
    if beijing.weekday() >= 5:
        return True
    if beijing.year not in _HOLIDAY_RANGES:
        raise UnknownPricingCalendar(f"unverified DeepSeek holidays: {beijing.year}")
    return any(
        start <= (beijing.month, beijing.day) <= end
        for start, end in _HOLIDAY_RANGES[beijing.year]
    )
