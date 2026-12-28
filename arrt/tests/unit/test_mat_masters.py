"""`tools/mat_masters.py` runs the mechanical mat over the operator's masters; these hold what it reports.

The tool is the half of the mat check CI cannot hold, run by hand straight after
the mat engine changes, so a defect in it costs an operator's afternoon and
nothing else notices it. **Its catalogue is built here by the server's own store
and migrations**, never written out as SQL in this file: the tool names tables and
columns the store owns, and a copy of them in this test would stay green while
the store moved on. A renamed column fails `test_it_pairs_a_catalogue_the_servers_own_store_built`.
"""

import hashlib
import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fakes import open_catalogue
from PIL import Image

from arrt.library.acquisition.mat import MatChoice
from arrt.persistence.records import (
    AcquisitionMethod,
    Artwork,
    MatMethod,
    Original,
    RightsStatus,
    Source,
    SourceClass,
)
from arrt.persistence.sqlite import SqliteCatalogue

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import mat_masters  # tools/ is not a package; the path is inserted above

MOMENT = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)


def _master(path: Path, colour: tuple[int, int, int] = (20, 20, 40)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 48), colour).save(path, format="JPEG", quality=95)
    return path


def _catalogue(art_root: Path, works: dict[str, str]) -> None:
    """The catalogue file in `art_root`, built by the server's own store: one work per `title -> relative path`.

    The master itself is not written here: a test that wants it on disk writes it,
    and one that wants it missing leaves the row pointing at nothing.
    """
    store = open_catalogue(art_root / mat_masters.CATALOGUE_FILENAME)
    catalogue = SqliteCatalogue(store)
    try:
        for index, (title, relative_path) in enumerate(works.items()):
            catalogue.add_artwork(Artwork(id=f"w{index}", title=title, created_at=MOMENT))
            catalogue.add_source(
                Source(
                    id=f"s{index}",
                    artwork_id=f"w{index}",
                    url=f"https://museum.example/{index}",
                    provider="artic",
                    source_class=SourceClass.INSTITUTIONAL,
                    acquisition_method=AcquisitionMethod.DEZOOMIFY,
                    rights_status=RightsStatus.PUBLIC_DOMAIN,
                )
            )
            catalogue.add_original(
                Original(
                    id=f"o{index}",
                    artwork_id=f"w{index}",
                    source_id=f"s{index}",
                    relative_path=relative_path,
                    width=64,
                    height=48,
                    byte_size=1024,
                    content_hash=f"sha256:{index}",
                )
            )
    finally:
        catalogue.close()


def _corpus(path: Path, mats: dict[str, str]) -> Path:
    """An `all.json` in the shape `read_index` reads, one record per `title -> mat`."""
    records = [
        {
            "url": f"https://www.artic.edu/artworks/{index}",
            "raw_file": f"{index}.jpg",
            "metadata": {"title": title, "artist": "Piet Mondrian"},
            "mat_hexrgb": mat,
        }
        for index, (title, mat) in enumerate(mats.items())
    ]
    path.write_text(json.dumps({"art": records}), encoding="utf-8")
    return path


def _tree_digest(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def _run(monkeypatch, *arguments: str) -> int:
    monkeypatch.setattr(sys, "argv", ["mat_masters.py", *arguments])
    return mat_masters.main()


@pytest.fixture
def library(tmp_path):
    """A catalogue of three works and a corpus naming two of them: one master on disk, one missing, one unmatched."""
    art_root = tmp_path / "art"
    art_root.mkdir()
    _master(art_root / "raw/composition.jpg")
    _master(art_root / "raw/newer.jpg")
    _catalogue(
        art_root,
        {
            "Composition": "raw/composition.jpg",
            "Added Since 2024": "raw/newer.jpg",
            "Lost Master": "raw/lost.jpg",
        },
    )
    corpus = _corpus(tmp_path / "all.json", {"Composition": "#202020", "Lost Master": "#303030"})
    return art_root, corpus


def test_it_pairs_a_catalogue_the_servers_own_store_built(library):
    art_root, corpus = library

    paired, no_master, no_hand_tuned = mat_masters._pairs(art_root, corpus)

    assert paired == [("Composition", art_root / "raw/composition.jpg", "#202020")]
    assert no_master == ["Lost Master"]
    assert no_hand_tuned == ["Added Since 2024"]


def test_it_pairs_by_title_through_case_and_whitespace(tmp_path):
    art_root = tmp_path / "art"
    art_root.mkdir()
    _master(art_root / "raw/a.jpg")
    _catalogue(art_root, {"  the starry NIGHT ": "raw/a.jpg"})
    corpus = _corpus(tmp_path / "all.json", {"The Starry Night": "#101010"})

    paired, no_master, no_hand_tuned = mat_masters._pairs(art_root, corpus)

    assert [(title, human) for title, _, human in paired] == [("  the starry NIGHT ", "#101010")]
    assert (no_master, no_hand_tuned) == ([], [])


def test_a_work_with_neither_a_master_nor_a_hand_tuned_mat_is_counted_as_missing_its_master(tmp_path):
    art_root = tmp_path / "art"
    art_root.mkdir()
    _catalogue(art_root, {"Nowhere": "raw/nowhere.jpg"})
    corpus = _corpus(tmp_path / "all.json", {"Something Else": "#101010"})

    _, no_master, no_hand_tuned = mat_masters._pairs(art_root, corpus)

    assert (no_master, no_hand_tuned) == (["Nowhere"], [])


def test_it_resolves_a_relative_art_root(library, monkeypatch):
    art_root, corpus = library
    monkeypatch.chdir(art_root.parent)

    paired, _, _ = mat_masters._pairs(Path("art"), corpus)

    assert [title for title, _, _ in paired] == ["Composition"]


def test_it_refuses_a_missing_corpus_before_it_opens_the_catalogue(library):
    art_root, _ = library

    with pytest.raises(SystemExit, match="No corpus at"):
        mat_masters._pairs(art_root, art_root.parent / "no-such.json")


def test_it_refuses_a_missing_catalogue_and_creates_nothing(tmp_path):
    art_root = tmp_path / "wrong-root"
    art_root.mkdir()
    corpus = _corpus(tmp_path / "all.json", {"Composition": "#202020"})

    with pytest.raises(SystemExit, match="No catalogue at"):
        mat_masters._pairs(art_root, corpus)

    assert list(art_root.iterdir()) == []


def test_it_opens_the_catalogue_read_only(library, monkeypatch):
    """Nothing in the tool writes to the catalogue today; the open is what keeps it that way."""
    art_root, corpus = library
    opened: list[str] = []
    real_connect = mat_masters.sqlite3.connect

    def spy(database, *args, **kwargs):
        opened.append(str(database))
        return real_connect(database, *args, **kwargs)

    monkeypatch.setattr(mat_masters.sqlite3, "connect", spy)

    mat_masters._pairs(art_root, corpus)

    assert len(opened) == 1
    assert opened[0].endswith("?mode=ro")


class _ByName:
    """A mat engine that answers by the master's file name, so the arithmetic under test is the tool's alone."""

    def __init__(self, answers: dict[str, str]) -> None:
        self._answers = answers

    def choose(self, path: Path) -> MatChoice:
        return MatChoice(hex_rgb=self._answers[path.name], method=MatMethod.DOMINANT_COLOR_FALLBACK, reason="a fixed answer")


def test_the_lightness_report_counts_what_the_machine_did_against_the_human(capsys):
    # Black is L* 0 and white is L* 100 on any Lab scale, so the expected figures
    # are written down rather than computed by the colour code the tool uses.
    paired = [
        ("Dark", Path("dark.jpg"), "#000000"),
        ("Glaring", Path("glaring.jpg"), "#000000"),
    ]
    engine = _ByName({"dark.jpg": "#000000", "glaring.jpg": "#ffffff"})

    mat_masters._lightness_report(paired, engine)  # type: ignore[arg-type]

    report = capsys.readouterr().out
    assert "2 works, each with a hand-tuned mat and a master on disk" in report
    assert "machine lighter than the human chose ..... " in report
    assert " 1 / 2   median +50.0 L*" in report
    assert "REQUIREMENT_MAX_LIGHTNESS = 50 ... " in report
    assert " 1 / 2   (human: 0 / 2)" in report
    assert "median derived lightness ................. 50.0 L*" in report
    assert "OVER THE BAR  Glaring" in report
    assert "OVER THE BAR  Dark" not in report


def test_the_stability_report_separates_a_visible_move_from_a_plain_one_and_lists_the_worst_first(tmp_path, monkeypatch, capsys):
    """A flat picture does not move under a re-encode, so each copy is made to read as the colour a case needs.

    The three distances from the original (20, 20, 40) are 0, 8.5 and 42: under
    the visible threshold of 5, between it and the plain one of 10, and past it.
    """
    names = ["Steady", "Visible", "Plain"]
    paired = [(name, _master(tmp_path / f"{name}.jpg"), "#000000") for name in names]
    scratch = tmp_path / "copies"
    answers = {"0.jpg": (20, 20, 40), "1.jpg": (45, 35, 45), "2.jpg": (200, 40, 40)}

    def derived(path):
        return answers[path.name] if path.parent == scratch else (20, 20, 40)

    monkeypatch.setattr(mat_masters, "dominant_color", derived)

    mat_masters._stability_report(paired, scratch)

    report = capsys.readouterr().out
    assert "re-encode moved the derived colour at all   2 / 3" in report
    assert "... to a plainly different colour ........  1 / 3" in report
    assert "MOVED  Steady" not in report
    assert report.index("MOVED  Plain") < report.index("MOVED  Visible"), "the largest move is listed first"
    assert sorted(p.name for p in scratch.iterdir()) == ["0.jpg", "1.jpg", "2.jpg"]


def test_a_re_encode_keeps_the_pictures_dimensions(tmp_path):
    """The claim under test is that nothing about the image changed, so the copy is the same size."""
    master = _master(tmp_path / "master.jpg")
    scratch = tmp_path / "copies"

    mat_masters._stability_report([("Work", master, "#000000")], scratch)

    with Image.open(master) as original, Image.open(scratch / "0.jpg") as copy:
        assert copy.size == original.size


def test_a_flat_picture_is_not_moved_by_a_re_encode(tmp_path, capsys):
    paired = [("Flat", _master(tmp_path / "flat.jpg"), "#000000")]

    mat_masters._stability_report(paired, tmp_path / "copies")

    report = capsys.readouterr().out
    assert "re-encode moved the derived colour at all   0 / 1" in report
    assert "MOVED" not in report


def test_a_run_reports_both_ways_not_to_pair_with_the_missing_masters_first(library, monkeypatch, capsys):
    art_root, corpus = library

    status = _run(monkeypatch, str(corpus), "--art-root", str(art_root))

    report = capsys.readouterr().out
    assert status == 0
    assert "NO MASTER ON DISK for 1 catalogued work(s)" in report
    assert "missing  Lost Master" in report
    assert "no hand-tuned mat (added since 2024) ..... 1" in report
    assert report.index("NO MASTER ON DISK") < report.index("no hand-tuned mat")
    assert report.index("no hand-tuned mat") < report.index("1 works, each with a hand-tuned mat")
    assert "not paired" not in report


def test_a_run_with_every_master_on_disk_says_so_in_one_quiet_line(tmp_path, monkeypatch, capsys):
    art_root = tmp_path / "art"
    art_root.mkdir()
    _master(art_root / "raw/a.jpg")
    _catalogue(art_root, {"Composition": "raw/a.jpg"})
    corpus = _corpus(tmp_path / "all.json", {"Composition": "#202020"})

    _run(monkeypatch, str(corpus), "--art-root", str(art_root))

    report = capsys.readouterr().out
    assert "no master on disk ........................ 0" in report
    assert "NO MASTER ON DISK" not in report


def test_a_run_that_pairs_nothing_still_says_why_and_exits_non_zero(tmp_path, monkeypatch, capsys):
    art_root = tmp_path / "art"
    art_root.mkdir()
    _catalogue(art_root, {"Composition": "raw/gone.jpg"})
    corpus = _corpus(tmp_path / "all.json", {"Composition": "#202020"})

    status = _run(monkeypatch, str(corpus), "--art-root", str(art_root))

    report = capsys.readouterr().out
    assert status == 1
    assert "NO MASTER ON DISK for 1 catalogued work(s)" in report
    assert "nothing to measure" in report


def test_it_asks_for_an_art_root_when_it_has_none(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ART_ROOT", raising=False)

    with pytest.raises(SystemExit):
        _run(monkeypatch, str(_corpus(tmp_path / "all.json", {"A": "#101010"})))

    assert "ART_ROOT is not set" in capsys.readouterr().err


def test_art_root_comes_from_the_environment_when_the_flag_is_absent(library, monkeypatch, capsys):
    art_root, corpus = library
    monkeypatch.setenv("ART_ROOT", str(art_root))

    assert _run(monkeypatch, str(corpus)) == 0
    assert "NO MASTER ON DISK" in capsys.readouterr().out


def _watch_scratch(monkeypatch, root: Path) -> list[tuple[Path, bool]]:
    """Point the system's temporary directory at `root` and record each scratch the stability half is handed.

    Each entry is the directory and whether the re-encoded copies were in it
    while the report ran.
    """
    monkeypatch.setattr(tempfile, "tempdir", str(root))
    seen: list[tuple[Path, bool]] = []
    real = mat_masters._stability_report

    def watching(paired, scratch):
        real(paired, scratch)
        seen.append((scratch, any(scratch.glob("*.jpg"))))

    monkeypatch.setattr(mat_masters, "_stability_report", watching)
    return seen


def test_the_re_encoded_copies_go_to_a_temporary_directory_that_is_removed(library, monkeypatch, tmp_path):
    art_root, corpus = library
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    seen = _watch_scratch(monkeypatch, temporary)

    _run(monkeypatch, str(corpus), "--art-root", str(art_root))

    assert len(seen) == 1
    scratch, had_copies = seen[0]
    assert scratch.parent == temporary
    assert had_copies, "the copies were never written, so the removal below proves nothing"
    assert list(temporary.iterdir()) == []


def test_the_temporary_directory_is_removed_when_the_report_fails(library, monkeypatch, tmp_path):
    art_root, corpus = library
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))

    handed: list[Path] = []

    def failing(paired, scratch):
        handed.append(scratch)
        (scratch / "half-written.jpg").write_bytes(b"x")
        raise RuntimeError("the report fell over")

    monkeypatch.setattr(mat_masters, "_stability_report", failing)

    with pytest.raises(RuntimeError, match="fell over"):
        _run(monkeypatch, str(corpus), "--art-root", str(art_root))

    assert [scratch.parent for scratch in handed] == [temporary]
    assert list(temporary.iterdir()) == []


def test_a_named_scratch_keeps_its_copies_and_the_default_is_not_used(library, monkeypatch, tmp_path, capsys):
    art_root, corpus = library
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    seen = _watch_scratch(monkeypatch, temporary)
    kept = tmp_path / "somewhere" / "not-yet" / "kept"

    _run(monkeypatch, str(corpus), "--art-root", str(art_root), "--scratch", str(kept))

    assert [scratch for scratch, _ in seen] == [kept]
    assert [p.name for p in kept.iterdir()] == ["0.jpg"]
    assert list(temporary.iterdir()) == []
    assert f"re-encoded copies kept in {kept}" in capsys.readouterr().out


def test_the_mechanical_producer_is_judged_with_no_model_to_ask(library, monkeypatch):
    """A model client here would spend money on a tool documented as spending nothing, and measure another producer."""
    art_root, corpus = library
    built: list[tuple[tuple, dict]] = []

    class Recording(mat_masters.MatEngine):
        def __init__(self, *args, **kwargs):
            built.append((args, kwargs))
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(mat_masters, "MatEngine", Recording)

    _run(monkeypatch, str(corpus), "--art-root", str(art_root))

    assert built == [((None,), {"image_max_edge": mat_masters.DEFAULT_MAT_IMAGE_MAX_EDGE})]


def test_a_run_changes_nothing_under_the_art_root(library, monkeypatch):
    """The tool's claim is that it writes nothing durable, including the catalogue it opened."""
    art_root, corpus = library
    before = _tree_digest(art_root)

    _run(monkeypatch, str(corpus), "--art-root", str(art_root))

    assert _tree_digest(art_root) == before
