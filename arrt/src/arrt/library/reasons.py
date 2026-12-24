"""Why a work is offered: a kind and a value, and nothing said in words.

**A reason is a fact about the work it stands beside**, read from the catalogue or
the registry at the moment it is given. Where there is no true one the work is
not offered. The sentence is the surface's to write, so the browser and an agent
can each say it their own way.
"""

import functools
import hashlib
import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from arrt.library import movements, subjects


class ReasonKind(StrEnum):
    """What a reason is about. The value beside each is what it names, as text."""

    # -- what two works share --------------------------------------------------
    #: The artist's name.
    ARTIST = "artist"
    #: The movement's name.
    MOVEMENT = "movement"
    #: What both depict.
    SUBJECT = "subject"
    #: A colour word both are made of.
    PALETTE = "palette"
    #: The offered work's own year, within five of the other's.
    YEAR = "year"
    #: What both are made with.
    MEDIUM = "medium"
    #: The decade both were made in, as "1890s".
    DECADE = "decade"
    #: Nothing of the above is shared, and that is why it is here. No value.
    SURPRISE = "surprise"

    # -- why one work is today's -----------------------------------------------
    #: It is on a wall now; the wall's name.
    ON_WALL = "on_wall"
    #: It was made this many years ago this year.
    ANNIVERSARY = "anniversary"
    #: The oldest, the largest or the smallest held. The date as its source
    #: wrote it, or its height and width as "243.8 × 731.5 cm".
    OLDEST = "oldest"
    LARGEST = "largest"
    SMALLEST = "smallest"
    #: The only work held of this decade, or made of this.
    ONLY_DECADE = "only_decade"
    ONLY_MEDIUM = "only_medium"
    #: The only work held by its artist; the artist's name.
    ONLY_BY = "only_by"
    #: One of several held by its artist; how many, as "3".
    ONE_OF = "one_of"
    #: The household loves or likes this, by its own word; what it named.
    TASTE = "taste"
    #: It arrived within the fortnight; the day it did, as "2026-12-23".
    NEW = "new"
    #: It has never been on a wall. No value.
    NEVER_HUNG = "never_hung"
    #: It has been off the walls a season or longer; the day it was last on one, as "2026-12-23".
    UNSEEN = "unseen"
    #: The date chose it, and there is nothing more to say of it. No value.
    CHOSEN = "chosen"


@dataclass(frozen=True, slots=True)
class Reason:
    """One true thing about a work, and why it is offered."""

    kind: ReasonKind
    value: str | None = None


def worth_saying(kind: ReasonKind, value: str, qid: str | None = None) -> bool:
    """Whether two works sharing this have something in common a person would say they have.

    A subject by `library/subjects.py` and a movement by `library/movements.py`;
    everything else is weighed where it is given, by how much of the library has it.
    """
    if kind is ReasonKind.SUBJECT:
        return subjects.is_what_a_picture_is_of(value, qid)
    if kind is ReasonKind.MOVEMENT:
        return movements.is_a_reason(value, qid)
    return True


def shuffled[T](items: Iterable[T], *, seed: str) -> list[T]:
    """`items` in an order `seed` alone decides: the same seed gives the same order in any process.

    Each item is placed by itself and the seed, so adding or taking one away
    leaves the others in their order. A shuffle would not: one work accepted at
    noon would deal the whole day again.
    """
    placed = chances(seed)
    return sorted(items, key=lambda item: placed(str(item)))


def chance(seed: str, item: str) -> float:
    """A number from 0 up to 1 that `seed` and `item` alone decide, the same in any process."""
    return chances(seed)(item)


def chances(seed: str) -> Callable[[str], float]:
    """`chance` with its seed settled, for placing many items by one seed.

    Each text is digested once and the two are mixed as numbers, so dealing a
    library over many days costs an arithmetic step a work and not a digest.
    """
    start = _digest(seed) * 0x9E3779B97F4A7C15

    def placed(item: str) -> float:
        mixed = (start + _digest(item)) & _64_BITS
        mixed = ((mixed ^ (mixed >> 30)) * 0xBF58476D1CE4E5B9) & _64_BITS
        mixed = ((mixed ^ (mixed >> 27)) * 0x94D049BB133111EB) & _64_BITS
        return (mixed ^ (mixed >> 31)) / 2**64

    return placed


_64_BITS: Final[int] = 2**64 - 1


@functools.lru_cache(maxsize=32_768)
def _digest(text: str) -> int:
    return int.from_bytes(hashlib.blake2b(text.encode(), digest_size=8).digest())


#: The least a shared thing can weigh: what all of the library has still says
#: something of two works of three.
_LEAST: Final[float] = 0.05


def rarity(carrying: int, total: int) -> float:
    """How much sharing a thing says, from 1 (nobody else has it) down: by how few of `total` works carry it.

    Logarithmic, as rarity is felt: two works of fifty holding a pear say almost
    as much as two of a thousand, and twenty of fifty holding grey say little.
    """
    if total <= 1:
        return 1.0
    return max(_LEAST, 1.0 - math.log(max(carrying, 1)) / math.log(total))


def spread[T](items: Sequence[T], key: str) -> list[T]:
    """`items` with no two neighbours alike in `key` while that can be helped, each kind keeping its own order."""
    waiting: dict[object, list[T]] = {}
    for item in items:
        waiting.setdefault(getattr(item, key), []).append(item)
    placed: list[T] = []
    last: object = None
    while waiting:
        # The kind with the most still to place goes first, so the end is not all one kind.
        kinds = [kind for kind in waiting if kind != last] or list(waiting)
        last = max(kinds, key=lambda kind: len(waiting[kind]))
        placed.append(waiting[last].pop(0))
        if not waiting[last]:
            del waiting[last]
    return placed
