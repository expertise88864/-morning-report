"""排程觸發的時間窗:被 GitHub 拖過午夜的前一天觸發點不可以寄信。

2026-12-03 事故:12-02 06:42(台北)那一班排程被 GitHub 延遲約 18 小時,
到 12-03 00:41 才開跑。程式用「現在」當報告日,把它當成 12-03 的晨報
—— 美股還在盤中、台股是前一天的資料 —— 半夜寄出;12-03 真正的排程
隨後又因「今天已寄過」空轉。

三個 cron 最早是台北 05:07;GitHub 只會延後、不會提早,所以台北 05:07
前出現的 `schedule` run 必定是前一天的觸發點。只擋排程:手動觸發是
使用者的救援管道;看門狗的補寄在 `tools/report_watchdog.py` 另有 07:00
的判定窗(12-02 事故)。
"""
import os

#: 最早的 cron 是 05:07(台北);早於此時的排程 run 必定是被拖過午夜的舊觸發點。
EARLIEST_SCHEDULE = (5, 7)


def stale_schedule_note(now_tpe, run_kind: str = "") -> str:
    """是被拖過午夜的舊排程就回一句理由,否則回空字串。"""
    kind = run_kind or os.environ.get("GITHUB_EVENT_NAME") or ""
    if kind != "schedule" or (now_tpe.hour, now_tpe.minute) >= EARLIEST_SCHEDULE:
        return ""
    return (f"本班排程在台北 {now_tpe:%m-%d %H:%M} 才被觸發,是前一天的觸發點被 "
            f"GitHub 延遲過午夜 —— 今天的資料還沒到齊,不寄送")
