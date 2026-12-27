import unittest

import test_000_sandbox_home  # noqa: F401  (must run before any Cletus import)
from cletus_down_watch import DownWatch


class FakeClock:
    def __init__(self):
        self.t = 0

    def __call__(self):
        return self.t


class FakeTimer:
    def __init__(self, factory, interval, fn):
        self.factory = factory
        self.interval = interval
        self.fn = fn
        self.started_at = None
        self.cancelled = False
        self.fired = False

    def start(self):
        self.started_at = self.factory.clock.t

    def cancel(self):
        self.cancelled = True


class FakeTimerFactory:
    def __init__(self, clock):
        self.clock = clock
        self.timers = []

    def __call__(self, interval, fn):
        t = FakeTimer(self, interval, fn)
        self.timers.append(t)
        return t

    def advance(self, seconds):
        self.clock.t += seconds
        for t in list(self.timers):
            if (t.started_at is not None and not t.cancelled and not t.fired
                    and self.clock.t >= t.started_at + t.interval):
                t.fired = True
                t.fn()


class Base(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.factory = FakeTimerFactory(self.clock)
        self.alerts = []
        self.tasks = []
        self.watch = DownWatch(
            clock=self.clock,
            send_alert=self.alerts.append,
            file_task=lambda **kw: self.tasks.append(kw),
            timer_factory=self.factory,
        )


class DownWatchTests(Base):
    def test_five_minutes_one_alert_one_task(self):
        self.watch.mark_down()
        self.factory.advance(299)
        self.assertEqual(self.alerts, [])
        self.factory.advance(1)
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(len(self.tasks), 1)
        self.assertEqual(self.factory.timers[0].interval, 300)

    def test_further_time_and_mark_down_send_nothing(self):
        self.watch.mark_down()
        self.factory.advance(300)
        self.factory.advance(1000)
        self.watch.mark_down()
        self.factory.advance(1000)
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(len(self.tasks), 1)
        self.assertEqual(len(self.factory.timers), 1)

    def test_repeated_mark_down_arms_one_timer(self):
        for _ in range(5):
            self.watch.mark_down()
        self.assertEqual(len(self.factory.timers), 1)

    def test_recovery_after_alert_sends_one_back(self):
        self.watch.mark_down()
        self.factory.advance(300)
        self.watch.mark_up()
        self.assertEqual(len(self.alerts), 2)
        self.assertIn('back', self.alerts[1])
        self.watch.mark_up()
        self.assertEqual(len(self.alerts), 2)

    def test_recovery_before_five_minutes_cancels(self):
        self.watch.mark_down()
        self.factory.advance(240)
        self.watch.mark_up()
        self.assertTrue(self.factory.timers[0].cancelled)
        self.factory.advance(1000)
        self.assertEqual(self.alerts, [])
        self.assertEqual(self.tasks, [])

    def test_second_outage_alerts_again(self):
        self.watch.mark_down()
        self.factory.advance(300)
        self.watch.mark_up()
        self.watch.mark_down()
        self.assertEqual(len(self.factory.timers), 2)
        self.factory.advance(300)
        self.assertEqual(len(self.tasks), 2)
        self.assertEqual(len(self.alerts), 3)

    def test_failing_alert_still_files_task(self):
        def boom(text):
            raise RuntimeError('x')
        self.watch._send_alert = boom
        self.watch.mark_down()
        with self.assertLogs('cletus_down_watch', level='ERROR'):
            self.factory.advance(300)
        self.assertEqual(len(self.tasks), 1)


if __name__ == '__main__':
    unittest.main()
