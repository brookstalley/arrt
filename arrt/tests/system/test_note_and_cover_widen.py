"""The private note's columns and a theme's cover reach a catalogue every past release left, by widening alone."""

from types import SimpleNamespace

from arrt.persistence.file import open_configured_catalogue
from arrt.persistence.records import WorkNote
from arrt.persistence.sqlite import SqliteCatalogue


def test_a_past_release_s_catalogue_takes_a_note_and_a_cover(tmp_path, load_release, release):
    path = load_release(release, tmp_path / "catalogue.sqlite")
    settings = SimpleNamespace(catalogue_path=path, wall_name="unused", backup_dir=tmp_path / "backups")

    store = open_configured_catalogue(settings)
    try:
        catalogue = SqliteCatalogue(store)
        theme = next(theme for theme in catalogue.list_themes() if theme.name == "Late night")
        assert theme.cover_work_id is None
        assert catalogue.get_work_note("work-nighthawks") is None
        work = catalogue.get_artwork("work-nighthawks")
        from dataclasses import replace

        catalogue.update_theme(replace(theme, cover_work_id="work-nighthawks"))
        catalogue.set_work_note("work-nighthawks", WorkNote(text="Mine.", updated_at=theme.created_at))
    finally:
        store.close()

    store = open_configured_catalogue(settings)
    try:
        catalogue = SqliteCatalogue(store)
        assert next(t for t in catalogue.list_themes() if t.name == "Late night").cover_work_id == "work-nighthawks"
        assert catalogue.get_work_note("work-nighthawks") == WorkNote(text="Mine.", updated_at=theme.created_at)
        assert catalogue.get_artwork("work-nighthawks") == work, "writing the note changed the work"
    finally:
        store.close()
