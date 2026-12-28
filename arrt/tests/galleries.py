"""Small collections of real-looking works, for the tests of what the Library says about its works together.

`a_picture` puts one work in the catalogue the way acquisition leaves it: its
record, a master on disk, a mat, its colours in the order they were read, and
whatever facets the test names. `statements` counts what a read costs, and
`seconds_here` times one.
"""

import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image

from arrt.library.acquisition.palette import PALETTE_RULE
from arrt.library.services.catalogue import FacetClaim
from arrt.persistence.records import (
    AcquisitionMethod,
    Artwork,
    FacetDerivation,
    FetchStatus,
    MatMethod,
    Original,
    RightsStatus,
    Source,
    SourceClass,
    VocabularyKind,
    WorkFacet,
)
from arrt.services.container import Services


def a_picture(
    services: Services,
    title: str,
    *,
    artist: str | None = None,
    date: str | None = None,
    medium: str | None = None,
    dimensions: str | None = None,
    palette: Sequence[str] = (),
    facets: Mapping[VocabularyKind, Sequence[str]] | None = None,
    mat: str | None = None,
    pixels: tuple[int, int] = (600, 400),
    picture: bool = True,
    draw: Callable[[], Image.Image] | None = None,
    qid: str | None = None,
) -> Artwork:
    """One accepted work, with a master the size it says unless `picture` is false."""
    catalogue = services.catalogue
    artist_id = None
    if artist is not None:
        held = next((each for each in catalogue.list_artists() if each.name == artist), None)
        artist_id = (held or catalogue.add_artist(name=artist)).id
    work = catalogue.add_artwork(
        title=title, artist_id=artist_id, date_created=date, medium=medium, dimensions=dimensions, wikidata_qid=qid
    )
    for kind, values in (facets or {}).items():
        for value in values:
            catalogue.record_facet(artwork_id=work.id, kind=kind, value=value, derivation=FacetDerivation.SOURCED)
    if palette:
        read_as(services, work.id, palette)
    if mat is not None:
        catalogue.record_mat_color(artwork_id=work.id, hex_rgb=mat, method=MatMethod.VISION_MODEL)
    if picture:
        path = Path("raw") / f"{work.id}.jpg"
        # The one art root every service was built over; the container hands it to no caller.
        master = services.thumbnails._settings.art_root / path
        master.parent.mkdir(parents=True, exist_ok=True)
        drawn = Image.new("RGB", (60, 40), "#808080") if draw is None else draw()
        drawn.save(master, format="JPEG", quality=95)
        source = catalogue.add_source(
            artwork_id=work.id,
            url=f"https://museum.example/{work.id}",
            provider="artic",
            source_class=SourceClass.INSTITUTIONAL,
            acquisition_method=AcquisitionMethod.DEZOOMIFY,
            rights_status=RightsStatus.PUBLIC_DOMAIN,
            is_primary=True,
        )
        catalogue.record_original(
            artwork_id=work.id,
            source_id=source.id,
            path=str(path),
            width=pixels[0],
            height=pixels[1],
            byte_size=master.stat().st_size,
            content_hash=f"hash-{work.id}",
            fetch_status=FetchStatus.OK,
        )
    return work


def read_as(services: Services, work_id: str, palette: Sequence[str]) -> None:
    """What reading a work's colours writes: the whole palette, the most present first."""
    services.catalogue.replace_inferred_facets(
        work_id, source_note=PALETTE_RULE, claims=[FacetClaim(kind=VocabularyKind.PALETTE, value=word) for word in palette]
    )


@contextmanager
def statements(catalogue_file, monkeypatch) -> Iterator[list[str]]:
    """Every read the store sends while the block runs, in order: a count is exact where a time would flake."""
    seen: list[str] = []
    with monkeypatch.context() as patched:
        for name in ("select_rows", "scan", "fetch_one", "select_page"):
            issued = getattr(catalogue_file, name)

            def recording(*args, _issued=issued, _name=name, **kwargs):
                seen.append(f"{_name}: {' '.join(str(args[0]).split())}")
                return _issued(*args, **kwargs)

            patched.setattr(catalogue_file, name, recording)
        yield seen


#: What `_a_yard` takes on the machine the pages' times were promised on, a developer's, with nothing else running.
_A_YARD_THERE = 0.010


def seconds_here(work: Callable[[], object]) -> float:
    """The CPU's time for `work`, as it would be on the machine the pages' times were promised on.

    Measured against a fixed piece of work done just before it: a test runner of
    half the speed, or one with every core busy, takes longer over both.
    """
    yard = _cpu_seconds(_a_yard)
    return _cpu_seconds(work) / yard * _A_YARD_THERE


def _cpu_seconds(work: Callable[[], object]) -> float:
    began = time.process_time()
    work()
    return time.process_time() - began


def _a_yard() -> None:
    """Text, dictionaries and a sort by a key: what a page over a whole library is made of."""
    for turn in range(4):
        placed = {str(number): (number * 7919 + turn) % 10_007 for number in range(10_000)}
        sorted(placed.items(), key=lambda each: each[1])


def picture_every(store, works: Sequence[Artwork], master: str) -> None:
    """Give each of these works a master and a palette, straight into the store: a large library in a second.

    Every work names the one file, `master`, and its colours are dealt by its
    place in the list, so the same works always get the same.
    """
    words = ("Grey", "Brown", "Blue", "Green", "Red", "Yellow", "White", "Black", "Orange", "Purple", "Pink")
    characters = ("Dark", "Light", "Muted", "Vivid", None)
    at = datetime(2026, 1, 1, tzinfo=UTC)
    with store.transaction():
        for index, work in enumerate(works):
            source = Source(
                id=f"source-{index}",
                artwork_id=work.id,
                url=f"https://museum.example/{index}",
                provider="artic",
                source_class=SourceClass.INSTITUTIONAL,
                acquisition_method=AcquisitionMethod.DEZOOMIFY,
                rights_status=RightsStatus.PUBLIC_DOMAIN,
                is_primary=True,
            )
            store.add_source(source)
            store.add_original(
                Original(
                    id=f"original-{index}",
                    artwork_id=work.id,
                    source_id=source.id,
                    relative_path=master,
                    width=3000 + index % 700,
                    height=2400,
                    byte_size=1000,
                    content_hash=f"hash-{index}",
                    fetch_status=FetchStatus.OK,
                )
            )
            # Few colours are common and few are rare, as in a real library.
            palette = [words[(index * index) % 5], words[index % len(words)], characters[index % len(characters)]]
            for word in dict.fromkeys(each for each in palette if each is not None):
                store.add_facet(
                    WorkFacet(
                        id=f"palette-{index}-{word}",
                        artwork_id=work.id,
                        kind=VocabularyKind.PALETTE,
                        value=word,
                        derivation=FacetDerivation.INFERRED,
                        created_at=at,
                        source_note=PALETTE_RULE,
                        value_qid=None,
                    )
                )
