"""12-03 事故:12-02 06:42 那班排程被 GitHub 拖到 12-03 00:41 才跑,
被當成 12-03 的晨報半夜寄出(美股盤中、台股舊資料)。"""
import datetime as dt
import inspect

import morning_report as mr
import schedule_window as sw


def _at(h, m=0):
    return dt.datetime(2026, 12, 3, h, m, tzinfo=mr.TPE)


def test_a_schedule_run_before_the_earliest_cron_is_stale():
    assert "延遲過午夜" in sw.stale_schedule_note(_at(0, 41), "schedule")
    assert sw.stale_schedule_note(_at(4, 59), "schedule")
    assert sw.stale_schedule_note(_at(5, 6), "schedule")    # 外審 PR #75:05:00–05:06 也必定是舊觸發點
    assert sw.stale_schedule_note(_at(5, 7), "schedule") == ""
    assert sw.stale_schedule_note(_at(8, 30), "schedule") == ""


def test_manual_and_rescue_runs_are_not_blocked_by_the_clock():
    """手動觸發是使用者的救援管道;補寄另有看門狗 07:00 判定窗。"""
    assert sw.stale_schedule_note(_at(0, 41), "workflow_dispatch") == ""


def test_event_name_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    assert sw.stale_schedule_note(_at(0, 41))
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    assert sw.stale_schedule_note(_at(0, 41)) == ""


def test_main_returns_before_any_work_on_a_stale_trigger(monkeypatch):
    class _Clock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return _at(0, 41)
    monkeypatch.setattr(mr.dt, "datetime", _Clock)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    outcomes = []
    monkeypatch.setattr(mr, "_publish_terminal_outcome",
                        lambda o, *, state_dirty: outcomes.append((o, state_dirty)))
    monkeypatch.setattr(mr, "already_delivered_today",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("不該再往下跑")))
    assert mr.main() == 0
    assert outcomes == [("stale_schedule", False)]


def test_the_guard_sits_before_mode_and_weekend_paths():
    src = inspect.getsource(mr.main)
    i = src.index("stale_schedule_note(now_tpe)")
    assert i < src.index("already_delivered_today(now_tpe)")
    assert i < src.index("run_weekend_digest(") and i < src.index("determine_mode(")


def test_the_window_tracks_the_earliest_cron_in_the_workflow():
    """cron 前移而這裡沒跟,守衛就會擋掉真正的主班。"""
    import re
    from pathlib import Path
    yml = (Path(__file__).resolve().parent.parent / ".github/workflows/morning-report-b.yml").read_text(encoding="utf-8")
    crons = [(int(h), int(m)) for m, h in re.findall(r'cron:\s*"(\d+) (\d+) \* \* \*"', yml)]
    assert crons, "workflow 裡找不到 cron"
    earliest = min(((h + 8) % 24, m) for h, m in crons)   # UTC → 台北
    assert earliest == sw.EARLIEST_SCHEDULE, (earliest, crons)
