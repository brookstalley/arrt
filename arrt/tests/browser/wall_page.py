"""The Walls page as its tests read it, and a Player telling the server what its screen does."""

from datetime import timedelta

from arrt import clock as ambient

LANDSCAPE = (3840, 2160)
PORTRAIT = (2160, 3840)


def report(services, wall, state, work=None, *, screen=LANDSCAPE, since=timedelta(minutes=5)):
    """The wall's Player saying what its screen is doing, and how big that screen is."""
    now = ambient.now()
    services.display.record_heartbeat(
        wall.id,
        {
            "reported_at": now.isoformat(timespec="seconds"),
            "current_work_id": work.id if work else None,
            "schema": {"major": 1, "minor": 3},
            "display_state": {
                "state": state,
                "work_id": work.id if work else None,
                "since": (now - since).isoformat(timespec="seconds"),
            },
            "capabilities": {
                "screen": {"width_px": screen[0], "height_px": screen[1]},
                "backend": "framebuffer",
                "label_modes": ["none"],
                "manifest_majors": [2, 1],
            },
        },
    )


def section(ui, name):
    return ui.page.locator("section.wall", has=ui.page.get_by_role("heading", name=name, exact=True))


def open_walls(ui):
    ui.open("#walls")
    ui.page.locator("section.wall .wall-controls").first.wait_for()
