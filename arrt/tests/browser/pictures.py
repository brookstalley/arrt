"""Works with pictures of a chosen shape, and the pictures, for tests of the shared pieces.

`core/room.js`, `core/hang.js` and `core/looking.js` are about shapes and colours nobody's
seeded library has: three to one, one to two and a fifth, white, black. A work here is
the API's own (`payloads.a_catalogue_work`) with the size and the mat asked for, and
`serve_pictures` answers its copies in real JPEGs of that shape.
"""

import io
import re

from page_ui import Ui
from payloads import a_catalogue_work
from PIL import Image

from arrt.http.models import ImageOut

#: The longest edge of the two smaller copies the server makes.
SMALL, LARGE = 480, 1536


def a_pictured_work(work_id: str, width: int = 1600, height: int = 1200, *, mat: str | None = "#3b4a3f", **facts) -> dict:
    """One work, its picture `width` by `height`, set on `mat`."""
    held = {"title": f"Study {work_id}", "image": ImageOut(available=True, note=None), **facts}
    work = a_catalogue_work(artwork_id=work_id, **held).model_dump(mode="json")
    return {**work, "picture": {"width": width, "height": height}, "mat": mat}


def a_jpeg(width: int, height: int, longest: int | None = None) -> bytes:
    scale = min(1, longest / max(width, height)) if longest else 1
    buffer = io.BytesIO()
    Image.new("RGB", (max(1, round(width * scale)), max(1, round(height * scale))), (120, 98, 74)).save(
        buffer, format="JPEG", quality=30
    )
    return buffer.getvalue()


def answering(works: list[dict], *, full: int = 200):
    """A route handler with every copy of these works' pictures; `full` is the status of the full one."""
    sizes = {work["artwork_id"]: work["picture"] for work in works}

    def copy(route) -> None:
        work_id, which = re.search(r"/api/works/([^/]+)/(thumbnail|picture)", route.request.url).groups()
        if which == "picture" and full != 200:
            route.fulfill(status=full, content_type="application/json", body='{"error": "There is no such copy."}')
            return
        longest = None if which == "picture" else LARGE if "size=large" in route.request.url else SMALL
        route.fulfill(status=200, content_type="image/jpeg", body=a_jpeg(**sizes[work_id], longest=longest))

    return copy


def serve_pictures(ui: Ui, works: list[dict], *, full: int = 200) -> None:
    ui.page.route(re.compile(r"/api/works/[^/]+/(thumbnail|picture)"), answering(works, full=full))


def on_a_page(ui: Ui, script: str, given: object) -> None:
    """Draw a piece in the page's own view, from the client's own modules.

    On Settings, whose page never repaints itself, in place of what it drew. `script`
    is the body of a function of `given` answering the nodes.
    """
    ui.open("#settings")
    ui.page.wait_for_selector("ul.settings-index")
    ui.page.evaluate(
        "async (given) => { const nodes = await (async (given) => {" + script + "})(given);"
        " document.querySelector('#view').replaceChildren(...nodes); }",
        given,
    )
