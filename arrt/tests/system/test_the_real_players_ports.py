"""How the real-Player test's two processes are given their ports, when another process has taken one.

The real-Player test runs only with Arrt Player fetched from GitHub, and its suite
selects that test alone. What starts its processes is held here, in the default
suite, with a stand-in for the Player and for Docker's client.
"""

import socketserver
import subprocess
import sys
from collections.abc import Callable, Iterator
from typing import Final

import httpx
import pytest
import test_a_real_player as real
from server_process import free_port

_STARTS_A_PROCESS = pytest.mark.uncacheable("starts a process that binds a port, which is what is tested")

#: A Player's outside, for the retry alone: it tries its port, says what the Player says, and waits to be reaped.
_STAND_IN_PLAYER: Final[str] = """#!{python}
import json, os, socket, time
page = socket.socket()
try:
    page.bind(("127.0.0.1", int(os.environ["UI_PORT"])))
    page.listen()
except OSError:
    print(json.dumps({{"level": "ERROR", "event": "settings_page.unavailable"}}), flush=True)
print(json.dumps({{"event": "client.wall_started"}}), flush=True)
time.sleep(600)
"""


@pytest.fixture
def stand_in(tmp_path) -> Iterator[tuple[Callable[[list[int]], Callable[[], real.PlayerProcess]], list[real.PlayerProcess]]]:
    """Makes attempts of a stand-in Player over the ports given, then any free one; and the ones made."""
    program = tmp_path / "player"
    program.write_text(_STAND_IN_PLAYER.format(python=sys.executable), encoding="utf-8")
    program.chmod(0o755)
    made: list[real.PlayerProcess] = []

    def over(ports: list[int]) -> Callable[[], real.PlayerProcess]:
        offered = iter(ports)

        def attempt() -> real.PlayerProcess:
            directory = tmp_path / f"player-{len(made)}"
            directory.mkdir()
            made.append(real.PlayerProcess(program, directory, "", "", ports=lambda: next(offered, None) or free_port()))
            return made[-1]

        return attempt

    yield over, made
    for player in made:
        player.reap()


@pytest.fixture
def taken() -> Iterator[int]:
    with socketserver.TCPServer(("127.0.0.1", 0), socketserver.BaseRequestHandler) as holder:
        yield holder.server_address[1]


@_STARTS_A_PROCESS
def test_a_player_that_lost_its_port_is_reaped_and_another_is_started(stand_in, taken):
    over, made = stand_in
    forgotten: list[str] = []

    player = real.start_holding_its_port(over([taken]), forget=lambda: forgotten.append("once"))

    assert made == [made[0], player]
    assert (made[0].exited() is not None, player.exited()) == (True, None)
    assert player.directory != made[0].directory
    assert forgotten == ["once"]


@_STARTS_A_PROCESS
def test_a_player_that_holds_its_port_is_started_once(stand_in):
    over, made = stand_in

    player = real.start_holding_its_port(over([]), forget=lambda: pytest.fail("nothing was lost"))

    assert made == [player]


@_STARTS_A_PROCESS
def test_a_player_that_loses_every_port_fails_by_name_and_leaves_none_running(stand_in, taken):
    over, made = stand_in

    with pytest.raises(pytest.fail.Exception, match="lost the race for 3 ports in a row"):
        real.start_holding_its_port(over([taken] * 9), forget=lambda: None)

    assert [player.exited() is not None for player in made] == [True] * 3


@pytest.mark.parametrize(
    ("printed", "port"),
    [("127.0.0.1:49153\n", 49153), ("[::1]:49152\n127.0.0.1:49153\n", 49153)],
)
def test_the_containers_port_is_the_one_docker_says_it_published(tmp_path, monkeypatch, printed, port):
    asked: list[tuple[str, ...]] = []

    def docker(*arguments: str) -> subprocess.CompletedProcess[str]:
        asked.append(arguments)
        said = {"port": printed, "inspect": "true\n"}.get(arguments[0], "")
        return subprocess.CompletedProcess(arguments, 0, said, "")

    monkeypatch.setattr(real, "_docker", docker)
    monkeypatch.setattr(httpx, "get", lambda url, timeout: httpx.Response(200))

    container = real.ArrtContainer(art_root=tmp_path, image="an-image", name="a-name")

    assert container.start() == f"http://127.0.0.1:{port}"
    assert "127.0.0.1::8770" in asked[0]
    assert ("port", "a-name", "8770/tcp") in asked


@pytest.mark.parametrize("printed", ["", "0.0.0.0:49153\n", "127.0.0.1:\n"])
def test_a_container_docker_published_no_loopback_port_of_fails_by_name(tmp_path, monkeypatch, printed):
    monkeypatch.setattr(real, "_docker", lambda *arguments: subprocess.CompletedProcess(arguments, 0, printed, ""))

    with pytest.raises(pytest.fail.Exception, match=r"published no port of an-image on 127\.0\.0\.1"):
        real.ArrtContainer(art_root=tmp_path, image="an-image", name="a-name").start()
