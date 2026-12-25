"""The persistence contract over the pre-acceptance pipeline's records.

The counterpart to `catalogue.py`, and a `Protocol` for the same reason: the
service above binds to what the pipeline can be asked, not to how one file
answers. The two contracts are separate because the concerns are, but they are
served by one open file — acceptance promotes a candidate's instances into a
work's sources, and that has to commit as one transaction.

Implementations own persistence and nothing else: no validation, no derived
values, no state-machine opinion. Every rule about what a valid run or candidate
looks like belongs to the service layer, which is the only caller.
"""

from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol

from arrt.persistence.discovery_records import (
    Affinity,
    AffinityDerivation,
    AffinitySentiment,
    CandidateImage,
    CandidateWork,
    DiscoveryRun,
    ResolveRunWork,
    RunKind,
    RunStatus,
    SearchTally,
    Sighting,
    SourceSearch,
    SourceYield,
    SpendRecord,
    StoredSetting,
    Watch,
)
from arrt.persistence.records import VocabularyKind


class DiscoveryStore(Protocol):
    """Everything the pre-acceptance pipeline can be asked of its storage."""

    # -- atomicity ------------------------------------------------------------

    def transaction(self) -> AbstractContextManager[None]:
        """Group several writes so they commit together or not at all.

        The same capability the catalogue store offers, and against the same open
        file: acceptance writes on both sides of the pipeline boundary, and a
        promotion interrupted halfway leaves a candidate marked accepted with no
        work to show for it.
        """
        ...

    def reading(self) -> AbstractContextManager[None]:
        """Group several reads so they answer about one instant, as the catalogue store's `reading` does."""
        ...

    def after_commit(self, callback: Callable[[], None]) -> None:
        """Run `callback` once the writes made so far are committed, as the catalogue store's `after_commit` does."""
        ...

    def close(self) -> None:
        """Release the file. Every store over the same file is closed with it."""
        ...

    # -- runs -----------------------------------------------------------------

    def add_run(self, run: DiscoveryRun) -> None:
        """Persist a run. Raises if the id is already present."""
        ...

    def get_run(self, run_id: str) -> DiscoveryRun | None:
        """Return the run, or None if no such id is stored."""
        ...

    def update_run(self, run: DiscoveryRun) -> None:
        """Overwrite a stored run with this one. Raises if the id is absent."""
        ...

    def list_runs(self, *, status: RunStatus | None = None, kind: RunKind | None = None) -> Sequence[DiscoveryRun]:
        """Return matching runs newest first, which is the order they are read in."""
        ...

    def latest_run_of_watch(self, watch_id: str) -> DiscoveryRun | None:
        """Return the newest run carrying this `watch_id`, or None if the Watch never started one.

        Read from the run rows themselves, because the run is written when it
        starts and the Watch's own note of it is a second write that can fail.
        """
        ...

    # -- candidate works ------------------------------------------------------

    def add_candidate_work(self, work: CandidateWork) -> None:
        """Persist a proposed work. Raises if the id is already present."""
        ...

    def get_candidate_work(self, candidate_work_id: str) -> CandidateWork | None:
        """Return the proposed work, or None if no such id is stored."""
        ...

    def update_candidate_work(self, work: CandidateWork) -> None:
        """Overwrite a stored proposal with this one. Raises if the id is absent."""
        ...

    def list_candidate_works(self, run_id: str) -> Sequence[CandidateWork]:
        """Return a run's proposals in a stable order."""
        ...

    def list_works_of_item(self, qid: str) -> Sequence[CandidateWork]:
        """Every work, across runs, proposed as this Wikidata item, whatever became of it, in a stable order."""
        ...

    def list_works_awaiting_verdict(self) -> Sequence[CandidateWork]:
        """Every work, across runs, that found an image and has no verdict yet.

        The read behind *New arrivals*: what a curator has still to judge, wherever
        it came from. A work with no image has nothing to accept, so it is not
        waiting on a verdict in the same sense and is left out, unless the
        curator asked to keep it: that one was promised, so a search that could
        not keep it (`not_kept_because`) is something they are owed word of.
        """
        ...

    def list_kept_works_pending(self) -> Sequence[CandidateWork]:
        """Every undecided work asked to be kept that no search has settled yet, whatever its run is doing."""
        ...

    def list_wanted_works(self) -> Sequence[CandidateWork]:
        """Every work, across runs, whose verdict is `wanted`.

        The read behind Wanted: what the curator wants and does not yet
        hold a scan of, wherever it came from. Ordered by title; the newest-first
        order a page shows is the service's, since it is decided by the runs.
        """
        ...

    def list_rejected_works(self, limit: int) -> Sequence[CandidateWork]:
        """The works the curator rejected, newest decision first, one per work identity, at most `limit`.

        What discovery's phase 1 is told not to propose again. One per dedup key,
        because a work proposed by two runs and rejected in both is one work the
        curator does not want, and naming it twice spends the prompt on nothing.
        """
        ...

    def list_decided_works(self, key_prefix: str | None = None) -> Sequence[CandidateWork]:
        """Every accepted or rejected work, across runs, or only those whose dedup key begins with `key_prefix`.

        The read behind observed taste: a verdict is the curator's decision about
        a work, and a work's dedup key begins with its artist's key, so one
        artist's verdicts are one prefix (`dedup.artist_prefix`). `wanted` and `pending` are not
        decisions about the work and are left out.
        """
        ...

    def list_candidate_works_by_dedup_key(self, work_dedup_key: str) -> Sequence[CandidateWork]:
        """Return every proposal ever made for this work identity, across runs.

        This is the read behind work-scoped suppression, so it deliberately spans
        runs: a work declined in March must not come back in April.
        """
        ...

    def destinations_of_artworks(self, artwork_ids: Sequence[str]) -> Mapping[str, str]:
        """Each artwork's run's destination theme id, for the artworks whose run named one.

        Joined artwork → the candidate work acceptance minted it from
        (`candidate_works.artwork_id`) → that work's run. An artwork no
        candidate work became, and one whose run named no destination, is
        absent rather than mapped to None: the caller answers every id it asked.
        """
        ...

    def source_yields(self) -> Mapping[str, SourceYield]:
        """What each provider has offered and what the library holds from it, by provider id.

        Read across both sides of the acceptance boundary: a provider's offers
        are its candidate images and the catalogue's sources, and what a work
        holds is its primary source. A provider with nothing recorded is absent.
        One statement, so its answer is bounded by the number of providers and
        not by the number of works.
        """
        ...

    # -- candidate images -----------------------------------------------------

    def add_candidate_image(self, image: CandidateImage) -> None:
        """Persist an image instance. Raises if the id is already present."""
        ...

    def get_candidate_image(self, candidate_image_id: str) -> CandidateImage | None:
        """Return the instance, or None if no such id is stored."""
        ...

    def update_candidate_image(self, image: CandidateImage) -> None:
        """Overwrite a stored instance with this one. Raises if the id is absent."""
        ...

    def list_candidate_images(self, candidate_work_id: str) -> Sequence[CandidateImage]:
        """Return a work's instances in a stable order, the selected one leading.

        Only where a selection exists: a work whose scans are all below the floor
        or all turned down has none, and the leading row is then the
        highest-ranked, which may be one already refused. `is_selected` answers
        which case this is; position does not.
        """
        ...

    # -- affinities -----------------------------------------------------------

    def add_affinity(self, affinity: Affinity) -> None:
        """Persist a judgment. Raises if the id, or the (kind, value) pair, is taken."""
        ...

    def get_affinity(self, affinity_id: str) -> Affinity | None:
        """Return the judgment, or None if no such id is stored."""
        ...

    def find_affinity(self, *, kind: VocabularyKind, value: str) -> Affinity | None:
        """Return the one live judgment about this thing, or None."""
        ...

    def update_affinity(self, affinity: Affinity) -> None:
        """Overwrite a stored judgment with this one. Raises if the id is absent."""
        ...

    def delete_affinity(self, affinity_id: str) -> None:
        """Forget a judgment. One that is not stored is not an error."""
        ...

    def list_affinities(
        self,
        *,
        kind: VocabularyKind | None = None,
        sentiment: AffinitySentiment | None = None,
        derivation: AffinityDerivation | None = None,
    ) -> Sequence[Affinity]:
        """Return matching judgments, grouped by kind and then by name."""
        ...

    # -- spend ----------------------------------------------------------------

    def add_spend_record(self, record: SpendRecord) -> None:
        """Persist a cost. Raises if the id is already present."""
        ...

    def list_spend_records(
        self,
        *,
        run_id: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> Sequence[SpendRecord]:
        """Return matching costs newest first. Bounds are inclusive of `since`, exclusive of `until`."""
        ...

    # -- settings -------------------------------------------------------------

    def get_setting(self, key: str) -> StoredSetting | None:
        """The stored value of one setting, or None when nobody has chosen one."""
        ...

    def put_setting(self, setting: StoredSetting) -> None:
        """Store a setting's value, replacing whatever was stored for its key."""
        ...

    # -- watches --------------------------------------------------------------

    def add_watch(self, watch: Watch) -> None: ...

    def get_watch(self, watch_id: str) -> Watch | None: ...

    def update_watch(self, watch: Watch) -> None: ...

    def delete_watch(self, watch_id: str) -> None:
        """Remove a Watch. Its runs keep their `watch_id`, which then names nothing."""
        ...

    def list_watches(self) -> Sequence[Watch]:
        """Every Watch, oldest first, the order a household wrote them in."""
        ...

    # -- resolve-run coverage -------------------------------------------------

    def add_coverage(self, coverage: ResolveRunWork) -> None:
        """Record that a resolve run covers a work. Raises if the pair is already present."""
        ...

    def list_coverage_by_run(self, resolve_run_id: str) -> Sequence[ResolveRunWork]:
        """Return the works a resolve run covers, which is its scope."""
        ...

    def list_coverage_by_work(self, candidate_work_id: str) -> Sequence[ResolveRunWork]:
        """Return every resolve run that has ever covered this work.

        The read behind the double-spend guard: a work is refused to a new
        resolve run while any run covering it is still live.
        """
        ...

    # -- sightings --------------------------------------------------------------

    def add_sighting(self, sighting: Sighting) -> bool:
        """Record a sighting once. True when it was new; False, and nothing written, when it was already there."""
        ...

    def list_open_sightings(self) -> Sequence[Sighting]:
        """Every sighting of a work still open: wanted, or unresolved with no verdict yet.

        Whether the catalogue holds the work is not this store's to say; the
        caller asks the catalogue.
        """
        ...

    # -- searches ---------------------------------------------------------------

    def record_search(self, search: SourceSearch) -> None:
        """Keep the newest search of one work at one source, replacing the one before it.

        One row per (work, source): a second search of the work at that source
        leaves one row, its own. Raises `StorageError` for a work the file does
        not hold.
        """
        ...

    def searches_of(self, candidate_work_id: str) -> Mapping[str, SourceSearch]:
        """The newest search of this work at each source asked, by source name; empty when none was."""
        ...

    def search_tallies(self, providers: Sequence[str]) -> Mapping[str, SearchTally]:
        """What each named source's newest searches came to, by source name; a source never asked is absent.

        Over its `SEARCHES_COUNTED` most recent searches, read from the search
        record alone, so the cost is bounded by the sources named and not by the
        works ever searched: Status reads it on every page. Its searches, hit
        rate and median latency are counted here (`SearchTally`).
        """
        ...

    # -- citations --------------------------------------------------------------

    def add_run_citations(self, run_id: str, urls: Sequence[str]) -> None:
        """Record the pages a run's phase-1 search read, in the order given.

        A URL already recorded for the run keeps its first position: the search
        read it once, however often it was cited.
        """
        ...

    def list_run_citations(self, run_id: str) -> Sequence[str]:
        """The pages a run's phase-1 search read, in the search's order; empty for a run with none."""
        ...
