"""A wall's major 2 manifest: its private feed, built from the wall's schedule.

`player-contract.md` § Major 2 is the definition and `contract/schemas/manifest.v2.schema.json`
the shape. It is the only major this server publishes (§ The cutover).

**The published document is the schedule's state.** Programming reads it back (`read_published`) to keep the slot on the
wall now and to check the household rule against every other wall, and never
keeps a second copy that could drift from what the Players were sent.
"""

import json
import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from arrt.defaults import MANIFEST_V2_FILENAME_TEMPLATE, manifest_v2_path_in
from arrt.library.facade import PlayableWork
from arrt.programming.manifest.builder import media_document
from arrt.programming.schedule import Schedule, Slot

#: Re-exported from `arrt.defaults`, where they are declared: importing them from here gives the same object.
__all__ = ["MANIFEST_V2_FILENAME_TEMPLATE", "manifest_v2_path_in"]

log = logging.getLogger(__name__)

SCHEMA_MAJOR: Final[int] = 2
SCHEMA_MINOR: Final[int] = 0


@dataclass(frozen=True, slots=True)
class SceneEntry:
    """The scene object one wall's feed carries (`player-contract.md` § Scenes): the same `id` on every wall it spans."""

    id: str
    work_id: str
    starts_at: datetime
    #: None holds until released.
    until: datetime | None


@dataclass(frozen=True, slots=True)
class Feed:
    """One wall's major 2 document, before it is spelled as JSON."""

    playlist_id: str
    playlist_name: str
    schedule: Schedule
    #: Each work's entry as the document spells it (`work_document`), keyed by id.
    #: Entries rather than the Library's answers, so a rebuild from the published
    #: document (a horizon rolled forward, a work withdrawn) needs nothing the
    #: Library would have to be asked again. Only the works the schedule names
    #: are written (`player-contract.md` § Settled before wave 4: others are
    #: allowed, but only make a Player fetch less wisely).
    works: Mapping[str, Mapping[str, Any]]
    #: The feed's presentation defaults (§ Presentation settings), each key optional.
    settings: Mapping[str, Any] = field(default_factory=dict)
    #: The control layer (§ Scenes, § Staging): the scene this wall shows over
    #: its schedule, and the works to prepare for one being assembled. Only a
    #: wall's private feed carries them; both are absent when empty.
    scene: SceneEntry | None = None
    staging: tuple[str, ...] = ()

    def named(self) -> set[str]:
        """Every work the document names: the schedule's, the scene's and staging's."""
        scene = {self.scene.work_id} if self.scene is not None else set()
        return {slot.work_id for slot in self.schedule.slots} | set(self.staging) | scene

    def __post_init__(self) -> None:
        if self.scene is not None and self.scene.until is not None and self.scene.until <= self.scene.starts_at:
            # The contract's fifth rule: a Player refuses a scene that ends before it starts.
            raise ValueError(f"Scene {self.scene.id!r} ends before it starts.")
        missing = self.named() - set(self.works)
        if missing:
            # The contract's first rule a schema cannot state. A Player refuses the
            # whole document over one dangling name, so it is refused here first.
            raise ValueError(f"The feed names works it does not carry: {', '.join(sorted(missing))}.")


def as_document(feed: Feed, *, generated_at: datetime) -> dict[str, Any]:
    """The feed as the document a Player reads, stamped with the instant its publisher decided it for.

    The instant is the caller's (`FeedPublisher._now`), so one act's feeds carry
    one `generated_at`, and a clock handed to the publisher is what every feed says.
    """
    document: dict[str, Any] = {
        "schema": {"major": SCHEMA_MAJOR, "minor": SCHEMA_MINOR},
        "generated_at": generated_at.isoformat(),
        "playlist": {"id": feed.playlist_id, "name": feed.playlist_name},
    }
    if feed.settings:
        document["settings"] = dict(feed.settings)
    document["works"] = {work_id: dict(feed.works[work_id]) for work_id in sorted(feed.named())}
    document["schedule"] = {
        "horizon": {"from": _instant(feed.schedule.horizon_from), "until": _instant(feed.schedule.horizon_until)},
        "slots": [{"work_id": s.work_id, "from": _instant(s.start), "until": _instant(s.until)} for s in feed.schedule.slots],
    }
    # Written only when there is something to say: a feed with neither key is
    # a wall with no scene in play, which is how a channel's feed reads too.
    if feed.scene is not None:
        document["scene"] = {
            "id": feed.scene.id,
            "work_id": feed.scene.work_id,
            "from": _instant(feed.scene.starts_at),
            "until": None if feed.scene.until is None else _instant(feed.scene.until),
        }
    if feed.staging:
        document["staging"] = list(feed.staging)
    return document


def work_document(work: PlayableWork) -> dict[str, Any]:
    """One work as major 2 spells it: the master, its colour and its label."""
    media = {**media_document(work.master.media), "width": work.master.width, "height": work.master.height}
    return {"media": media, "mat_color": work.mat_color, "label": dict(work.label)}


@dataclass(frozen=True, slots=True)
class Published:
    """What a wall's major 2 document says, read back."""

    playlist_id: str
    playlist_name: str
    horizon_from: datetime
    horizon_until: datetime
    slots: tuple[Slot, ...]
    #: The entry of each work the schedule names, keyed by id. The schedule's
    #: works only: a work the scene or staging alone names is not part of the
    #: wall's cycle, nor a work another wall shares with it, and every writer
    #: derives the control layer afresh (`FeedPublisher._control_layer`, `programming/feeds.py`).
    works: Mapping[str, dict[str, Any]]
    #: The feed's presentation defaults as published, so a patch keeps them.
    settings: Mapping[str, Any] = field(default_factory=dict)
    #: The entries of works only the scene or staging names. The scene and
    #: staging themselves are not built on: every writer derives them afresh
    #: from the store, and a malformed one would otherwise hide the whole feed.
    control_works: Mapping[str, dict[str, Any]] = field(default_factory=dict)
    #: The scene as published, read leniently (None for none, or one this
    #: server cannot read), so a roll can tell that the stretch of a scene cut
    #: at a dark start has ended (`FeedPublisher.roll_v2`). Never written back.
    scene: SceneEntry | None = None

    @property
    def carried(self) -> dict[str, dict[str, Any]]:
        """Every work entry the document carries, the scene's and staging's included."""
        return {**self.control_works, **self.works}

    def on_the_wall(self, now: datetime) -> Slot | None:
        """The slot covering `now`, if one does (a gap, or a horizon run out, has none)."""
        return next((slot for slot in self.slots if slot.covers(now)), None)

    def after(self, now: datetime, going: Collection[str]) -> str | None:
        """The work after the wall's place (`schedule.standing`), or None if no slot follows it.

        After the one on the wall now or, while it is dark, after the one it opens
        on. Only a work in `going` is gone on to, or opens a dark wall: a feed can
        still name a work taken out of its theme while the theme hung nowhere.
        """
        coming = [slot.work_id for slot in self.slots if slot.start > now and slot.work_id in going]
        if self.on_the_wall(now) is None:
            coming = coming[1:]
        return coming[0] if coming else None


def _scene_read(scene: object) -> SceneEntry | None:
    """A published scene read back, or None for none or one that does not read as this server writes it."""
    if not isinstance(scene, dict):
        return None
    try:
        until = scene["until"]
        return SceneEntry(
            id=str(scene["id"]),
            work_id=str(scene["work_id"]),
            starts_at=datetime.fromisoformat(scene["from"]),
            until=None if until is None else datetime.fromisoformat(until),
        )
    except KeyError, TypeError, ValueError:
        return None


def read_published(path: Path) -> Published | None:
    """The wall's major 2 document as last published, or None if there is none to build on.

    An unreadable document is logged and treated as absent: the next publish
    replaces it whole, starting the wall fresh.
    """
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("The major 2 manifest at %s cannot be read (%s); the next publish replaces it.", path, exc)
        return None
    return published_from(document, where=path)


def published_from(document: dict[str, Any], *, where: Path | str) -> Published | None:
    """A major 2 document read back, as `read_published` reads one from its file; `where` names it in the log.

    Separate so a feed decided in a transaction that has not yet written it
    (`FeedPublisher.published`, `programming/feeds.py`) is read exactly as the file it becomes.
    """
    try:
        schedule = document["schedule"]
        slots = tuple(
            Slot(slot["work_id"], datetime.fromisoformat(slot["from"]), datetime.fromisoformat(slot["until"]))
            for slot in schedule["slots"]
        )
        scheduled = {slot.work_id for slot in slots}
        return Published(
            playlist_id=document["playlist"]["id"],
            playlist_name=document["playlist"]["name"],
            horizon_from=datetime.fromisoformat(schedule["horizon"]["from"]),
            horizon_until=datetime.fromisoformat(schedule["horizon"]["until"]),
            slots=slots,
            works={work_id: entry for work_id, entry in document["works"].items() if work_id in scheduled},
            settings=dict(document.get("settings") or {}),
            control_works={work_id: entry for work_id, entry in document["works"].items() if work_id not in scheduled},
            scene=_scene_read(document.get("scene")),
        )
    except (KeyError, TypeError, ValueError) as exc:
        log.warning("The major 2 manifest at %s is not one this server wrote (%s); the next publish replaces it.", where, exc)
        return None


def _instant(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()
