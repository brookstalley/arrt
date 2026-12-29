"""The clock and the random names langgraph and langchain use when Ask's agent runs, answered from `arrt.clock` in a test.

Ask's agent runs on langgraph, which stamps each checkpoint by the machine's clock and names it
with a random id, and on langchain, which names each message with another as it is made (since
langchain-core 1.9; langgraph still names one that reaches it without). Every test that runs the agent would
then depend on when it ran, and the test runner could reuse none of them. Answered by the
owner the suite pins, as `serving.servers_ambient_reads` does for uvicorn's, they are the
test's own.

Only the wall clock and the random draws are replaced. The monotonic clock and `sleep` stay
the machine's: they are how long a test waits and say nothing of what it returns. Each patch
names an attribute of langgraph's and fails, by `mock`'s own refusal, when a release no
longer carries it, so the harness is told to look again rather than left reading the machine.
langgraph reads the machine in other places too, which the agent does not reach today; one it
starts to reach shows as a cause in testament's cache advice. langchain-core draws its run ids
inside a compiled extension, which nothing here can answer, and no test asserts one.
"""

import itertools
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, tzinfo
from typing import Any, Self
from unittest import mock

from langchain_core.utils import utils as message_ids
from langgraph.checkpoint.base import id as checkpoint_id
from langgraph.graph import message
from langgraph.pregel import _checkpoint, _retry

from arrt import clock as ambient


class _OwnersTime:
    """`time`, with the wall clock the owner's and the rest the module's own."""

    def __getattr__(self, name: str) -> Any:
        return getattr(time, name)

    @staticmethod
    def time() -> float:
        return ambient.wall_seconds()

    @staticmethod
    def time_ns() -> int:
        return int(ambient.wall_seconds() * 1_000_000_000)


class _OwnersDatetime(datetime):
    """`datetime`, whose `now` is the owner's moment. langgraph calls only `now`, and always with a zone."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self | datetime:  # type: ignore[override]
        moment = ambient.now()
        return moment.astimezone(tz) if tz is not None else moment


class _OwnersUuid:
    """`uuid`, whose `uuid4` is the owner's next identity."""

    def __getattr__(self, name: str) -> Any:
        return getattr(uuid, name)

    @staticmethod
    def uuid4() -> uuid.UUID:
        return uuid.UUID(ambient.new_id())


class _CountedBits:
    """`random`, as langgraph's checkpoint ids use it: the next number, within the bits asked for."""

    def __init__(self) -> None:
        self._numbers = itertools.count(1)

    def getrandbits(self, bits: int) -> int:
        return next(self._numbers) & ((1 << bits) - 1)


@contextmanager
def langgraphs_ambient_reads() -> Iterator[None]:
    """Answer langgraph's reads from the owner until the block ends.

    `uuid6` keeps the last stamp it gave in its module and never gives one at or below it, so
    it is started over too: an id then depends on the test and not on those before it.
    """
    with (
        mock.patch.object(checkpoint_id, "time", _OwnersTime()),
        mock.patch.object(checkpoint_id, "random", _CountedBits()),
        mock.patch.object(checkpoint_id, "_last_v6_timestamp", None),
        mock.patch.object(_checkpoint, "datetime", _OwnersDatetime),
        mock.patch.object(_retry, "time", _OwnersTime()),
        mock.patch.object(_retry, "datetime", _OwnersDatetime),
        mock.patch.object(message, "uuid", _OwnersUuid()),
        mock.patch.object(message_ids, "uuid4", _OwnersUuid.uuid4),
    ):
        yield
