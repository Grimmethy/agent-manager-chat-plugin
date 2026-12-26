'''Event-driven down tracker for Cletus.

mark_down() is the event: it arms ONE one-shot timer (DEFAULT_DOWN_AFTER_SECONDS,
5 minutes) if none is armed. When the timer fires it sends exactly one down
alert and files exactly one friction task, then sends nothing more for that
outage. mark_up() cancels a pending timer, and sends exactly one "back" alert
only if a down alert was actually sent.

There is no polling and nothing re-arms the timer. The clock, timer factory,
alert sender and friction-task callback are all injectable. State is in memory.
'''
import logging
import threading

log = logging.getLogger(__name__)

DEFAULT_DOWN_AFTER_SECONDS = 300


def _default_timer_factory(interval, fn):
    timer = threading.Timer(interval, fn)
    timer.daemon = True
    return timer


class DownWatch:
    def __init__(self, clock, send_alert, file_task,
                 timer_factory=_default_timer_factory,
                 down_after_seconds=DEFAULT_DOWN_AFTER_SECONDS):
        self._clock = clock
        self._send_alert = send_alert
        self._file_task = file_task
        self._timer_factory = timer_factory
        self._down_after = down_after_seconds
        self._lock = threading.Lock()
        self._timer = None
        self._alert_sent = False
        self._down_since = None

    def mark_down(self, now=None):
        with self._lock:
            if self._timer is not None or self._alert_sent:
                return
            self._down_since = self._clock() if now is None else now
            timer = self._timer_factory(self._down_after, self._fire)
            self._timer = timer
            timer.start()

    def _fire(self):
        with self._lock:
            if self._alert_sent or self._timer is None:
                return
            self._alert_sent = True
            self._timer = None
            since = self._down_since
        minutes = self._down_after / 60
        text = 'Cletus has been down for %g minutes (since %s).' % (minutes, since)
        try:
            self._send_alert(text)
        except Exception:
            log.exception('down alert failed')
        try:
            self._file_task(
                description='Cletus was down for %g minutes (since %s)' % (minutes, since),
                due_date=None,
            )
        except Exception:
            log.exception('down friction task failed')

    def mark_up(self):
        with self._lock:
            timer = self._timer
            self._timer = None
            was_alerted = self._alert_sent
            self._alert_sent = False
            self._down_since = None
        if timer is not None:
            timer.cancel()
        if was_alerted:
            try:
                self._send_alert('Cletus is back up.')
            except Exception:
                log.exception('back alert failed')


# Module-level entry points for callers (the Discord gateway) that must not own a DownWatch.
# Until configure() is called they do nothing.
_watch = None


def configure(watch):
    '''Set (or, with None, clear) the DownWatch that mark_down() and mark_up() act on.'''
    global _watch
    _watch = watch


def mark_down():
    watch = _watch
    if watch is not None:
        watch.mark_down()


def mark_up():
    watch = _watch
    if watch is not None:
        watch.mark_up()
