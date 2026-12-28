"""A small art world for a fake registry: artists and topics with works that have, or lack, a picture.

What *Beyond* a work and Today's finds are both tested over, with `a_proposal`,
what the household has done about one of them.
"""

from collections.abc import Sequence

from arrt.library.discovery.dedup import work_dedup_key
from arrt.library.forms import WorkForm
from arrt.library.registry import (
    CommonsFile,
    ItemId,
    RegistryArtist,
    RegistryCreator,
    RegistryText,
    RegistryTopic,
    RegistryTopicRef,
    RegistryTopicWork,
    RegistryWorkEntry,
    TopicKind,
)
from arrt.persistence.discovery_records import CandidateWork, ResolutionStatus, Verdict


def commons(name: str) -> CommonsFile:
    return CommonsFile(f"https://commons.wikimedia.org/wiki/Special:FilePath/{name}.jpg")


def an_artist(qid: str, name: str, works: Sequence[RegistryWorkEntry]) -> RegistryArtist:
    return RegistryArtist(qid=ItemId(qid), name=RegistryText(name), works=tuple(works), works_total=len(works))


def an_entry(
    qid: str, title: str, *, year: int | None = None, picture: bool = True, form: WorkForm = WorkForm.PICTURE
) -> RegistryWorkEntry:
    """A work an artist's page lists: a painting, unless `form` says it is something else."""
    return RegistryWorkEntry(
        qid=ItemId(qid), title=RegistryText(title), sitelinks=10, year=year, image=commons(qid) if picture else None, form=form
    )


def entries(prefix: str, count: int) -> list[RegistryWorkEntry]:
    """`count` works with pictures, `Q<prefix>0` and on, titled after them."""
    return [an_entry(f"Q{prefix}{number}", f"Work {prefix}-{number}", year=1800 + number) for number in range(count)]


def in_a_topic(
    qid: str,
    title: str,
    *,
    maker: tuple[str, str] | None = None,
    year: int | None = None,
    picture: bool = True,
    form: WorkForm = WorkForm.PICTURE,
) -> RegistryTopicWork:
    """A work a topic's page lists: a painting, unless `form` says it is something else."""
    return RegistryTopicWork(
        qid=ItemId(qid),
        title=RegistryText(title),
        sitelinks=10,
        year=year,
        image=commons(qid) if picture else None,
        creators=() if maker is None else (RegistryCreator(qid=ItemId(maker[0]), name=RegistryText(maker[1])),),
        form=form,
    )


def a_topic(qid: str, label: str, kind: TopicKind) -> RegistryTopic:
    return RegistryTopic(qid=ItemId(qid), label=RegistryText(label), kinds=(kind,))


def a_ref(qid: str, label: str, kind: TopicKind) -> RegistryTopicRef:
    return RegistryTopicRef(qid=ItemId(qid), label=RegistryText(label), kind=kind)


def a_proposal(
    discovery_store,
    run,
    title: str,
    artist: str | None,
    *,
    qid: str | None,
    verdict: Verdict,
    status: ResolutionStatus = ResolutionStatus.PENDING,
) -> CandidateWork:
    """A work a run proposed, decided as `verdict` says; matched to an item where `qid` names one.

    New arrivals holds it where the verdict is pending and `status` says its image was found.
    """
    work = CandidateWork(
        id=f"proposal-{title}",
        discovery_run_id=run.id,
        proposed_title=title,
        proposed_artist=artist,
        rationale="Asked for.",
        work_dedup_key=work_dedup_key(title=title, artist=artist),
        wikidata_qid=qid,
        verdict=verdict,
        resolution_status=status,
    )
    discovery_store.add_candidate_work(work)
    return work
