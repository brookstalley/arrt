"""Small collections of real-looking works, for the tests of what the Library says about its works together.

`a_picture` puts one work in the catalogue the way acquisition leaves it: its
record, a master on disk, a mat, its colours in the order they were read, and
whatever facets the test names. `statements` counts what a read costs.
"""

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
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
    RightsStatus,
    SourceClass,
    VocabularyKind,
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
