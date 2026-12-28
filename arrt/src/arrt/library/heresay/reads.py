"""What one page's read asked its museum, and what was told of each answer, so the backfill can say whether it is done.

A page's record is told document by document as the reader asks for each
(`arrt.library.heresay.tap`), and a reader that fails says only that it did: a
museum answering with an outage page and one whose image service is down raise the
same `ImageSearchFailure`. What tells them apart is where the reader stopped, and
only the tap sees that. A reader asks for the next thing once it has understood
what it was given, so a record it went on from has been read, and a record that
was the last thing it asked for has not.

A context variable, for the reason `arrt.library.heresay.calls` gives, and a
module of its own beside that one so the tap can write here and the backfill read
without either importing the other. Outside `watching` a request is noted nowhere.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from enum import StrEnum


class Telling(StrEnum):
    """What Heresay's queue holds of one answer, or of one page."""

    #: Nothing: not marked, not answered, answered with nothing the tap tells, or not kept by the queue.
    NOTHING = "nothing"
    #: A document, as the museum gave it.
    READ = "read"
    #: That the museum says it is not there.
    GONE = "gone"
    #: Of a page alone: a document, and the reader asked for nothing after it.
    STOPPED = "stopped"


@dataclass(slots=True)
class Request:
    """One request, noted by the tap as it goes out and again when its answer is told."""

    #: The plugin's label marks it: a record, or a search for one. An image service's is not marked.
    marked: bool = False
    told: Telling = Telling.NOTHING

    def answered(self, telling: Telling, *, kept: bool) -> None:
        """The tap offered the queue its answer: told as `telling` if the queue kept it."""
        if kept:
            self.told = telling


@dataclass(slots=True)
class PageRead:
    """The requests of one page's read, in the order they went out."""

    requests: list[Request] = field(default_factory=list)

    def record(self) -> Telling:
        """What was told of the page's own record, for a read that failed.

        Judged by the last request the label marks. `GONE` when the museum said
        that one is not there. `READ` when it was told and the reader went on to
        ask for something no label marks, which is an image service: what failed
        came after the record. `STOPPED` when it was told and the reader stopped
        there: at an outage page under a 200, or at a record that names an image
        the reader will not take. Nothing here can tell those two apart. `NOTHING`
        otherwise: that request had no answer to tell, or the queue did not keep it.
        """
        marked = [place for place, request in enumerate(self.requests) if request.marked]
        if not marked:
            return Telling.NOTHING
        told = self.requests[marked[-1]].told
        return Telling.STOPPED if told is Telling.READ and marked[-1] == len(self.requests) - 1 else told


_PAGE: ContextVar[PageRead | None] = ContextVar("arrt_heresay_page_read", default=None)


@contextmanager
def watching() -> Iterator[PageRead]:
    """The requests every tap carries for this call, while the block runs."""
    page = PageRead()
    token = _PAGE.set(page)
    try:
        yield page
    finally:
        _PAGE.reset(token)


def asking() -> Request:
    """A request is going out: the note of it, for the tap to fill in."""
    request = Request()
    page = _PAGE.get()
    if page is not None:
        page.requests.append(request)
    return request
