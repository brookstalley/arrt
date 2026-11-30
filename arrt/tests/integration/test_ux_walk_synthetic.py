"""`tools/ux_walk.py --synthetic`: a throwaway Arrt over the suite's corpus, booted and stopped.

It is the first of the walk's two scales (`docs/ux-walkthrough.md`), and it
reaches into the suite for its corpus (`conftest._open_seeded_catalogue`) and
into the config for the catalogue's filename. Either can move under it while
every other suite stays green, so this boots the real entry point on a small
corpus and asks it what it holds.
"""

import http.server
import json
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import ux_walk  # tools/ is not a package; the path is inserted above


@pytest.mark.uncacheable(
    "starts the synthetic server's own launcher as a process and asks it over a socket, which is what is tested"
)
def test_it_boots_on_the_seeded_corpus_serves_it_and_cleans_up():
    server, base_url, root = ux_walk.boot_synthetic(24)
    try:
        works = httpx.get(f"{base_url}/api/works", params={"limit": 1}).json()
        shell = httpx.get(f"{base_url}/")
    finally:
        ux_walk.stop_synthetic(server, root)

    assert works["total"] == 24
    assert shell.status_code == 200
    assert server.returncode is not None
    assert not root.exists()


@contextmanager
def _another_server():
    """A port another process could hold: it answers 200 to anything, so a start that only asked would take it for its own."""

    class Answers(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_args):
            pass

    other = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answers)
    thread = threading.Thread(target=other.serve_forever)
    thread.start()
    try:
        yield other.server_port
    finally:
        other.shutdown()
        thread.join()
        other.server_close()


@pytest.mark.uncacheable(
    "starts the synthetic server's own launcher as a process and asks it over a socket, which is what is tested"
)
def test_a_start_that_loses_its_port_takes_another_and_never_the_winners_answer():
    with _another_server() as taken:
        offered = iter([taken])
        server, base_url, root = ux_walk.boot_synthetic(24, ports=lambda: next(offered, None) or ux_walk.free_port())
        try:
            works = httpx.get(f"{base_url}/api/works", params={"limit": 1}).json()
        finally:
            ux_walk.stop_synthetic(server, root)

    assert base_url != f"http://127.0.0.1:{taken}"
    assert works["total"] == 24
    assert not root.exists()


@pytest.mark.uncacheable(
    "starts the synthetic server's own launcher as a process and asks it over a socket, which is what is tested"
)
def test_a_start_that_loses_every_port_says_so_and_leaves_nothing_behind(tmp_path, monkeypatch):
    monkeypatch.setattr(ux_walk.tempfile, "mkdtemp", lambda prefix: str(_made(tmp_path / f"{prefix}x")))

    with _another_server() as taken, pytest.raises(RuntimeError, match="lost the race for 3 ports in a row"):
        ux_walk.boot_synthetic(24, ports=lambda: taken)

    assert list(tmp_path.iterdir()) == []


def _made(path: Path) -> Path:
    path.mkdir()
    return path


def test_a_lost_port_before_it_does_not_explain_a_start_that_exited_for_another_reason(tmp_path):
    """Each start is judged by its own output: the log is one file, and an earlier attempt's lost port is still in it."""
    root = _made(tmp_path / "root")
    log = root / "server.log"
    log.write_text(json.dumps({"message": f"[Errno 98] {ux_walk.BIND_LOST} ('127.0.0.1', 1)"}) + "\n", encoding="utf-8")
    since = log.stat().st_size
    with log.open("a", encoding="utf-8") as output:
        output.write(json.dumps({"message": "the catalogue could not be opened"}) + "\n")

    class Exited:
        returncode = 3

        def poll(self):
            return 3

    with pytest.raises(RuntimeError, match=r"exited with 3 before it answered:[\s\S]*could not be opened"):
        ux_walk._answers(Exited(), root, log, 1, since)

    assert not root.exists()
