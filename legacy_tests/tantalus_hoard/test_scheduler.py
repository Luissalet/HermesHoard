"""The two scheduler lanes: a slow sweep never blocks a product check."""

from __future__ import annotations

import threading
import time

from tantalus_hoard.scheduler import Scheduler, lane_of


class SlowEngine:
    def __init__(self):
        self.release = threading.Event()
        self.done: list[str] = []

    def run_secondhand(self, ref):
        self.release.wait(5)
        self.done.append(f"sweep:{ref}")
        return {"ok": True}

    def check_target(self, ref):
        self.done.append(f"check:{ref}")
        return {"state": "IN_STOCK"}


class NoStore:
    def pending_revalidations(self, now):
        return []

    def due_targets(self, now, limit=30):
        return []

    def watchers(self, enabled=True):
        return []


def test_lanes():
    assert lane_of("check") == lane_of("revalidate") == "checks"
    assert lane_of("secondhand") == lane_of("information") == lane_of("discovery") == "sweeps"


def test_check_runs_while_a_sweep_is_busy():
    engine = SlowEngine()
    sched = Scheduler(engine, NoStore())
    sched.start()
    try:
        sched.submit("secondhand", "w1")
        time.sleep(0.2)
        assert sched.status()["lanes"]["sweeps"]["current"]["kind"] == "secondhand"
        result = sched.run_now("check", "t1", timeout=5)
        assert result == {"state": "IN_STOCK"} and engine.done == ["check:t1"]
        engine.release.set()
        for _ in range(50):
            if "sweep:w1" in engine.done:
                break
            time.sleep(0.05)
        assert engine.done == ["check:t1", "sweep:w1"]
    finally:
        engine.release.set()
        sched.stop()


def test_duplicate_submissions_are_ignored():
    sched = Scheduler(SlowEngine(), NoStore())
    assert sched.submit("check", "t1") is not None
    assert sched.submit("check", "t1") is None


def test_the_tick_queues_what_the_store_says_is_due_and_status_keeps_its_shape():
    class DueStore(NoStore):
        def due_targets(self, now, limit=30):
            return [{"id": "t9"}]

    engine = SlowEngine()
    sched = Scheduler(engine, DueStore(), enabled=True)
    sched.start()
    try:
        for _ in range(100):
            if "check:t9" in engine.done:
                break
            time.sleep(0.05)
        assert "check:t9" in engine.done
        status = sched.status()
        assert status["running"] and status["enabled"] and set(status["lanes"]) == {"checks", "sweeps", "windows", "alerts"}
        assert status["lanes"]["checks"].keys() == {"queue", "current"} and status["last_tick_ts"] is not None
        assert status["jobs_done"] >= 1 and status["queue"] >= 0
    finally:
        sched.stop()


def test_a_paused_scheduler_queues_nothing_but_manual_runs_still_work():
    class DueStore(NoStore):
        def due_targets(self, now, limit=30):
            return [{"id": "t1"}]

    engine = SlowEngine()
    sched = Scheduler(engine, DueStore(), paused=lambda: True)
    sched.start()
    try:
        time.sleep(0.3)
        assert engine.done == [] and sched.status()["paused"] is True
        assert sched.run_now("check", "t2", timeout=5) == {"state": "IN_STOCK"} and engine.done == ["check:t2"]
    finally:
        sched.stop()


def test_open_window_check_has_its_own_lane_and_never_waits_behind_checks():
    class SlowChecks(SlowEngine):
        def check_target(self, ref):
            if ref == "slow":
                self.release.wait(5)
            self.done.append(f"check:{ref}")
            return {"state": "IN_STOCK", "ref": ref}

    class WindowStore(NoStore):
        def target(self, ref):
            return {"id": ref, "fetch_tier": "open_window" if ref == "win" else "auto"}

        def due_window_targets(self, now, limit=20):
            return []

    engine = SlowChecks()
    sched = Scheduler(engine, WindowStore())
    sched.start()
    try:
        sched.submit("check", "slow")
        time.sleep(0.2)
        assert sched.status()["lanes"]["checks"]["current"]["ref"] == "slow"
        result = sched.run_now("check", "win", timeout=3)          # would time out if it queued behind "slow"
        assert result["ref"] == "win" and engine.done == ["check:win"]
    finally:
        engine.release.set()
        sched.stop()


def test_alert_jobs_never_wait_behind_a_busy_checks_lane():
    """The tick that queues due alert jobs must not sit in the ``checks`` lane: a long product check would hold back
    the X tips, the mailbox scan and the radar although their own ``alerts`` lane is idle."""

    class SlowChecks(SlowEngine):
        def check_target(self, ref):
            self.release.wait(5)
            self.done.append(f"check:{ref}")
            return {"state": "IN_STOCK"}

    engine = SlowChecks()
    ran: list[str] = []
    tips_ran = threading.Event()

    def run_tips(ref):
        ran.append(f"x_tips:{ref}")
        tips_ran.set()

    sched = Scheduler(engine, NoStore(), extra={"x_tips": (lambda now: not ran, run_tips)})
    sched.submit("check", "slow")          # queued before the workers start: the checks worker picks it first
    sched.start()
    try:
        assert tips_ran.wait(3), "x_tips stayed queued behind a running product check"
        assert engine.done == []           # the slow check is still running
    finally:
        engine.release.set()
        sched.stop()


def test_a_failed_read_of_the_pause_setting_does_not_kill_the_ticker():
    """``paused`` reads a setting from SQLite; one failed read used to end the ticker thread while health kept saying running."""

    class DueStore(NoStore):
        def due_targets(self, now, limit=30):
            return [{"id": "t9"}]

    reads = []

    def paused():
        reads.append(1)
        if len(reads) == 1:
            raise RuntimeError("database is locked")
        return False

    engine = SlowEngine()
    sched = Scheduler(engine, DueStore(), paused=paused)
    sched.start()
    try:
        for _ in range(100):
            if "check:t9" in engine.done:
                break
            time.sleep(0.05)
        assert "check:t9" in engine.done
        assert any(t.name.endswith("-tick") and t.is_alive() for t in sched.lanes._threads)
    finally:
        sched.stop()


def test_an_automatic_check_that_is_no_longer_due_is_skipped_but_check_now_runs():
    class Store(NoStore):
        def target(self, ref):
            return {"id": ref, "next_check_ts": 2000.0, "fetch_tier": "auto"}

    engine = SlowEngine()
    sched = Scheduler(engine, Store(), clock=lambda: 1000.0)
    assert sched.lanes.run_now(sched._job("check", "t1", "schedule"))["skipped"] == "no longer due"
    assert engine.done == []
    assert sched.run_now("check", "t1") == {"state": "IN_STOCK"} and engine.done == ["check:t1"]
