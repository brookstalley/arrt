"""Several slow questions asked at once, and whatever answered by a deadline.

A registry answers one question in a tenth of a second and the next in twenty. A
page that needs several should show what came back and not wait for the last, so
this asks them side by side, waits until a deadline, and returns the answers
there are. **A question that outlives its deadline is not abandoned**: it runs
to its end and its answer is kept by the service it asked, so the next opening
of the page has it.

The threads are daemons, so a question still running never holds the process
open. At most `at_once` questions are asked of the registry together, and at most
`waiting` more stand in line: past that a question is not asked at all, so
someone walking quickly from picture to picture does not leave a queue of
hundreds behind them.
"""

import logging
import threading
import time
from collections.abc import Callable, Hashable, Mapping
from concurrent.futures import Future
from concurrent.futures import wait as wait_for
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Answers[K: Hashable, V]:
    """What came back in time."""

    found: Mapping[K, V] = field(default_factory=dict)
    #: Whether every question was answered: false when one was late, failed or was never asked.
    complete: bool = True


class Asker[K: Hashable, V]:
    """Asks questions side by side, each once however many ask it at the same time."""

    def __init__(self, *, name: str, at_once: int, waiting: int) -> None:
        self._name = name
        self._most = at_once + waiting
        self._places = threading.BoundedSemaphore(at_once)
        self._lock = threading.Lock()
        self._under_way: dict[K, Future[V]] = {}

    def ask(self, questions: Mapping[K, Callable[[], V]], *, until: float) -> Answers[K, V]:
        """Ask them all, and return what answered by `until`, an instant of `time.monotonic`."""
        futures = {key: future for key, question in questions.items() if (future := self._asked(key, question)) is not None}
        wait_for(futures.values(), timeout=max(0.0, until - time.monotonic()))
        found: dict[K, V] = {}
        for key, future in futures.items():
            if not future.done():
                continue
            failure = future.exception()
            if failure is None:
                found[key] = future.result()
            else:
                log.warning("a question about %s failed", key, exc_info=failure, extra={"event": f"{self._name}.failed"})
        return Answers(found=found, complete=len(found) == len(questions))

    def _asked(self, key: K, question: Callable[[], V]) -> Future[V] | None:
        with self._lock:
            under_way = self._under_way.get(key)
            if under_way is not None:
                return under_way
            if len(self._under_way) >= self._most:
                return None
            future: Future[V] = Future()
            self._under_way[key] = future
        threading.Thread(target=self._answer, args=(key, question, future), name=self._name, daemon=True).start()
        return future

    def _answer(self, key: K, question: Callable[[], V], future: Future[V]) -> None:
        try:
            with self._places:
                answer = question()
        except BaseException as exc:  # noqa: BLE001  # prawduct:allow prawduct/broad-except -- the future's
            # As a ThreadPoolExecutor's worker does: the fault is carried to
            # whoever waits, and `ask` says it.
            self._forget(key)
            future.set_exception(exc)
        else:
            self._forget(key)
            future.set_result(answer)

    def _forget(self, key: K) -> None:
        with self._lock:
            del self._under_way[key]
