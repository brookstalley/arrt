"""The persistence contract over Programming's tables.

Themes, what each holds, walls, what hangs on each, the work last asked
for by name on each, the clients that show walls, their displays and label
outputs, the works kept off every wall, what each wall has shown, and scenes.
Programming reaches its storage only through this protocol and never through
`persistence.catalogue.CatalogueStore`, which is the Library's. Today one SQLite
file serves both and one object implements both protocols. The split is
`architecture.md` § Direction's rule 3: when Programming's tables move to a file
of their own, a second implementation of this protocol replaces the first and no
caller changes.

Implementations own persistence and nothing else, for the reason the Library's
contract gives: every rule about what a valid arrangement looks like belongs to
the service, which is the only caller.
"""

from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol

from arrt.persistence.records import (
    AskedWork,
    Client,
    Display,
    LabelOutput,
    Scene,
    ScenePin,
    SceneStatus,
    Showing,
    Theme,
    ThemeAssignment,
    ThemeMembership,
    Wall,
    WallHangings,
    WorkExclusion,
)


class ProgrammingStore(Protocol):
    """Everything Programming can ask of its storage."""

    # -- atomicity ------------------------------------------------------------

    def transaction(self) -> AbstractContextManager[None]:
        """Group several writes so they commit together or not at all.

        A renumber of a theme's order is several writes, and a partial one is an
        order no curator asked for. Nesting joins the outer group.
        """
        ...

    def reading(self) -> AbstractContextManager[None]:
        """Group several reads so they answer about one instant."""
        ...

    def in_transaction(self) -> bool:
        """Whether a `transaction()` block is open on the calling thread.

        Programming asks it to keep the feeds one act decided (`ActState`), and
        to refuse publishing a feed inside a transaction it did not open
        (`FeedPublisher.publishing`, `programming/feeds.py`), whose feeds would be written before
        that transaction decided anything.
        """
        ...

    # -- themes ---------------------------------------------------------------

    def add_theme(self, theme: Theme) -> None:
        """Persist a theme. Raises if the id or the name is already present."""
        ...

    def get_theme(self, theme_id: str) -> Theme | None:
        """Return the theme, or None if no such id is stored."""
        ...

    def update_theme(self, theme: Theme) -> None:
        """Overwrite a stored theme with this one. Raises if the id is absent."""
        ...

    def list_themes(self) -> Sequence[Theme]:
        """Return every theme in a stable order."""
        ...

    def remove_theme(self, theme_id: str) -> None:
        """Delete a theme. Its membership rows must already be gone."""
        ...

    # -- theme membership -----------------------------------------------------

    def add_membership(self, membership: ThemeMembership) -> None:
        """Place a work in a theme. Raises if it is already in that theme."""
        ...

    def get_membership(self, theme_id: str, artwork_id: str) -> ThemeMembership | None:
        """Return the entry, or None if the work is not in the theme."""
        ...

    def update_membership(self, membership: ThemeMembership) -> None:
        """Overwrite a stored entry with this one. Raises if it is absent."""
        ...

    def remove_membership(self, theme_id: str, artwork_id: str) -> None:
        """Take a work out of a theme. Removing an absent entry is not an error."""
        ...

    def record_removal(self, theme_id: str, artwork_id: str, removed_at: datetime) -> None:
        """Remember that a curator took this work out of a theme that holds the whole collection. Forgotten with the theme."""
        ...

    def removed_work_ids(self, theme_id: str) -> set[str]:
        """Every work a curator took out of this theme, among those `record_removal` was told of."""
        ...

    def list_memberships(self, theme_id: str) -> Sequence[ThemeMembership]:
        """Return a theme's entries in curated order, unordered entries last."""
        ...

    def is_arranged(self, theme_id: str) -> bool:
        """Whether the theme's order is one somebody gave it: its works do not stand in the order they joined."""
        ...

    # -- the default theme ----------------------------------------------------

    def get_default_theme(self) -> Theme | None:
        """Return the theme new works join, or None while no theme is marked."""
        ...

    def mark_default_theme(self, theme_id: str) -> None:
        """Make this theme the default, taking the mark off any other. Raises if it is absent."""
        ...

    def record_offer(self, artwork_id: str, offered_at: datetime) -> None:
        """Record that this work has been offered the theme it was accepted into. Raises if it already has.

        The default theme, or the theme its Get named; the record does not say
        which, because nothing asks and membership says where the work is.
        """
        ...

    def offered_work_ids(self) -> set[str]:
        """Every work that has been offered its theme, whether or not it joined."""
        ...

    # -- walls ----------------------------------------------------------------

    def record_screen(self, display_id: str, width_px: int, height_px: int, reported_at: datetime) -> None:
        """Note that this display's Player reported a screen of this size, now."""
        ...

    def reported_screens(self, display_id: str) -> Sequence[tuple[int, int, datetime]]:
        """Each size this display reported, with when it last did. Unordered."""
        ...

    def forget_screen(self, display_id: str, width_px: int, height_px: int) -> None:
        """Drop one reported size, once it is too old to count."""
        ...

    # -- what each wall has shown ---------------------------------------------

    def save_showing(self, showing: Showing) -> None:
        """Write a showing, replacing the one with the same wall and start."""
        ...

    def latest_showing(self, wall_id: str) -> Showing | None:
        """The wall's showing that started last, ended or not; None if it has shown nothing."""
        ...

    def last_shown_by_work(self) -> Mapping[str, datetime]:
        """Each work any wall has shown, walls since removed included, with the latest report naming it."""
        ...

    def last_shown_before(self, moment: datetime) -> Mapping[str, datetime]:
        """`last_shown_by_work` as it stood at `moment`: a work shown only since is absent, and one up then was last seen then."""
        ...

    def hangings_of(self, work_id: str) -> Sequence[WallHangings]:
        """What each wall has shown of this work, the wall that showed it most often first, walls since removed included."""
        ...

    def first_showing_at(self) -> datetime | None:
        """When the first showing on record began, on any wall; None while no wall has reported one."""
        ...

    def add_wall(self, wall: Wall) -> None:
        """Persist a wall. Raises if the id or the name is already present."""
        ...

    def get_wall(self, wall_id: str) -> Wall | None:
        """Return the wall, or None if no such id is stored."""
        ...

    def update_wall(self, wall: Wall) -> None:
        """Overwrite a stored wall with this one.

        Raises if the id is absent, if `display_id` names no stored display, or
        if another wall already names that display: at most one wall per
        display, which is a partial unique index over the non-null ids.
        """
        ...

    def list_walls(self) -> Sequence[Wall]:
        """Return every wall in a stable order.

        Unpaged: a household has as many walls as it has displays.
        """
        ...

    def remove_wall(self, wall_id: str) -> None:
        """Forget a wall. Raises while a theme assignment or a label output still names it."""
        ...

    # -- clients --------------------------------------------------------------

    def add_client(self, client: Client) -> None:
        """Persist a client. Raises if the id or the name is already present."""
        ...

    def get_client(self, client_id: str) -> Client | None:
        """Return the client, or None if no such id is stored."""
        ...

    def update_client(self, client: Client) -> None:
        """Overwrite a stored client with this one. Raises if the id is absent."""
        ...

    def list_clients(self) -> Sequence[Client]:
        """Return every client in a stable order. Unpaged: a household has a few."""
        ...

    def remove_client(self, client_id: str) -> None:
        """Delete a client. No display or label output may still name it; removing an absent one is not an error."""
        ...

    # -- displays -------------------------------------------------------------

    def add_display(self, display: Display) -> None:
        """Persist a display.

        Raises if the id or the identity is already stored (one display per
        identity), or if a display with a client already sits on that client's
        output (one display per output of a client, among displays whose client
        is not null).
        """
        ...

    def get_display(self, display_id: str) -> Display | None:
        """Return the display, or None if no such id is stored."""
        ...

    def update_display(self, display: Display) -> None:
        """Overwrite a stored display. Raises if the id is absent, or on either uniqueness `add_display` states."""
        ...

    def list_displays(self) -> Sequence[Display]:
        """Every display, in a stable order. Unpaged: a household has a few."""
        ...

    def remove_display(self, display_id: str) -> None:
        """Delete a display. No wall may still name it; removing an absent one is not an error."""
        ...

    # -- label outputs --------------------------------------------------------

    def add_label_output(self, label: LabelOutput) -> None:
        """Persist a label output. Raises if the id is stored, or the client already has one by that name."""
        ...

    def get_label_output(self, label_id: str) -> LabelOutput | None:
        """Return the label output, or None if no such id is stored."""
        ...

    def update_label_output(self, label: LabelOutput) -> None:
        """Overwrite a stored label output. Raises if the id is absent or `wall_id` names no stored wall."""
        ...

    def list_label_outputs(self) -> Sequence[LabelOutput]:
        """Every label output, in a stable order. Unpaged: a household has a few."""
        ...

    def remove_label_output(self, label_id: str) -> None:
        """Delete a label output. Removing an absent one is not an error."""
        ...

    # -- what is hanging ------------------------------------------------------

    def get_assignment(self, wall_id: str) -> ThemeAssignment | None:
        """What is hanging on this wall, or None while nothing is."""
        ...

    def set_assignment(self, assignment: ThemeAssignment) -> None:
        """Hang a theme on a wall, replacing whatever was hanging there.

        There is no second row to displace: `wall_id` is the whole primary key,
        so a wall holding a theme already is an update rather than a conflict to
        resolve.
        """
        ...

    def remove_assignment(self, wall_id: str) -> None:
        """Take down whatever is hanging. Clearing an empty wall is not an error."""
        ...

    def list_assignments(self) -> Sequence[ThemeAssignment]:
        """Every wall that has something hanging on it, in a stable order.

        Walls with nothing hanging have no row and do not appear.
        """
        ...

    # -- the work last asked for by name on a wall ----------------------------

    def get_asked_work(self, wall_id: str) -> AskedWork | None:
        """The work last asked for by name on this wall, or None."""
        ...

    def set_asked_work(self, asked: AskedWork) -> None:
        """Record it, replacing the one the wall had."""
        ...

    def remove_asked_work(self, wall_id: str) -> None:
        """Forget it. Forgetting one that is not there is not an error."""
        ...

    # -- works kept off every wall --------------------------------------------

    def add_exclusion(self, exclusion: WorkExclusion) -> None:
        """Keep a work off every wall. Raises if it is already kept off."""
        ...

    def remove_exclusion(self, artwork_id: str) -> None:
        """Let a work go on walls again. Removing an absent exclusion is not an error."""
        ...

    def list_exclusions(self) -> Sequence[WorkExclusion]:
        """Every work kept off every wall, oldest first."""
        ...

    # -- scenes ---------------------------------------------------------------

    def add_scene(self, scene: Scene) -> None:
        """Persist a scene. Raises if the id is already present."""
        ...

    def get_scene(self, scene_id: str) -> Scene | None:
        """Return the scene, or None if no such id is stored."""
        ...

    def update_scene(self, scene: Scene) -> None:
        """Overwrite a stored scene with this one. Raises if the id is absent."""
        ...

    def list_scenes(self, status: SceneStatus | None = None) -> Sequence[Scene]:
        """Every scene with this stored status, or every scene; oldest first.

        The stored status: a live preview past its `until` is listed as live
        here, and `Scene.status_at` says it has ended.
        """
        ...

    def remove_scene(self, scene_id: str) -> None:
        """Delete a scene. Its pins must already be gone; removing an absent one is not an error."""
        ...

    def set_pin(self, pin: ScenePin) -> None:
        """Pin a work to a wall in a scene, replacing the work that wall had in it.

        At most one work per wall per scene, which is the table's key.
        """
        ...

    def remove_pin(self, scene_id: str, wall_id: str) -> None:
        """Unpin a wall from a scene. Removing an absent pin is not an error."""
        ...

    def list_pins(self, scene_id: str) -> Sequence[ScenePin]:
        """A scene's pins, by wall id."""
        ...
