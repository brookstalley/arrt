"""One small copy of a Commons picture: its own hosts only, a picture only, and never more than so much of it.

The redirects are Commons' own of 2026-12-24. Which file is asked for comes from
Wikidata, which anyone can edit, and where it leads from whatever answers.
"""

import httpx
import pytest

from arrt.library.registry import CommonsFile, RegistryUnavailable
from arrt.library.registry import pictures as pictures_module
from arrt.library.registry.pictures import MAX_BYTES, CommonsPictures, is_file

NIGHT = CommonsFile("https://commons.wikimedia.org/wiki/Special:FilePath/Starry%20Night.jpg")
INSIDE = "https://commons.wikimedia.org/w/index.php?title=Special:Redirect/file/Starry_Night.jpg&width=330"
DRAWN = "https://thumb.wikimedia.org/wikipedia/commons/thumb/e/ea/Starry_Night.jpg/330px-Starry_Night.jpg?utm_source=commons"
PICTURE = b"\xff\xd8 the bytes of a picture"


@pytest.mark.parametrize(
    ("address", "is_it"),
    [
        pytest.param(
            "https://upload.wikimedia.org/wikipedia/commons/e/ea/Starry_Night.jpg", True, id="the file, with underscores"
        ),
        pytest.param("https://upload.wikimedia.org/wikipedia/commons/e/ea/Starry%20Night.jpg", True, id="the file, with spaces"),
        pytest.param(
            "https://upload.wikimedia.org/wikipedia/commons/e/ea/Starry_Night_%28detail%29.jpg", False, id="another file"
        ),
        pytest.param("https://upload.wikimedia.org/wikipedia/commons/thumb/e/ea/Starry_Night.jpg", False, id="a drawn copy"),
        pytest.param("https://museum.example/images/Starry_Night.jpg", False, id="a museum's file of the same name"),
    ],
)
def test_which_address_is_the_file_itself(address, is_it):
    assert is_file(address, NIGHT) is is_it


def _to(address: str) -> httpx.Response:
    return httpx.Response(302, headers={"location": address, "content-type": "text/html"})


def _drawn(body=PICTURE, content_type="image/jpeg", status=200) -> httpx.Response:
    return httpx.Response(status, content=body, headers={"content-type": content_type})


def _client(answers: dict[str, httpx.Response], asked: list[httpx.Request] | None = None) -> CommonsPictures:
    def handler(request):
        if asked is not None:
            asked.append(request)
        return answers[str(request.url)]

    return CommonsPictures(user_agent="arrt test (+https://example.org)", transport=httpx.MockTransport(handler))


def _as_commons_does(last: httpx.Response) -> dict[str, httpx.Response]:
    return {f"{NIGHT}?width=330": _to(INSIDE), INSIDE: _to(DRAWN), DRAWN: last}


def test_it_follows_commons_to_the_small_copy_under_the_deployments_name():
    asked: list[httpx.Request] = []

    assert _client(_as_commons_does(_drawn()), asked).small_copy(NIGHT) == PICTURE

    assert [str(request.url) for request in asked] == [f"{NIGHT}?width=330", INSIDE, DRAWN]
    assert {request.headers["User-Agent"] for request in asked} == {"arrt test (+https://example.org)"}


@pytest.mark.parametrize(
    "elsewhere",
    [
        "https://example.org/picture.jpg",
        "http://thumb.wikimedia.org/picture.jpg",
        "https://thumb.wikimedia.org.example.org/picture.jpg",
        "https://thumb.wikimedia.org:8443/picture.jpg",
        # prawduct:allow prawduct/credential-shape -- made up: an address carrying a user name, which this test refuses
        "https://user:word@thumb.wikimedia.org/picture.jpg",
        "https://127.0.0.1/picture.jpg",
        "https://en.wikipedia.org/picture.jpg",
    ],
)
def test_it_is_led_nowhere_but_to_commons_own_hosts(elsewhere):
    asked: list[httpx.Request] = []
    client = _client({f"{NIGHT}?width=330": _to(elsewhere), elsewhere: _drawn()}, asked)

    with pytest.raises(RegistryUnavailable, match="not one of its hosts"):
        client.small_copy(NIGHT)

    assert len(asked) == 1


def test_it_does_not_go_round_for_ever():
    asked: list[httpx.Request] = []
    client = _client({f"{NIGHT}?width=330": _to(INSIDE), INSIDE: _to(INSIDE)}, asked)

    with pytest.raises(RegistryUnavailable, match="more than 3 times"):
        client.small_copy(NIGHT)

    assert len(asked) == 4


def test_only_a_commons_file_is_asked_for():
    asked: list[httpx.Request] = []

    with pytest.raises(ValueError, match="not a Commons file path"):
        _client({}, asked).small_copy(CommonsFile("https://example.org/wiki/Special:FilePath/x.jpg"))

    assert asked == []


@pytest.mark.parametrize("content_type", ["text/html; charset=UTF-8", "image/svg+xml", "application/octet-stream", ""])
def test_what_is_not_served_as_a_picture_is_none(content_type):
    assert _client(_as_commons_does(_drawn(content_type=content_type))).small_copy(NIGHT) is None


def test_a_copy_past_the_most_it_may_weigh_is_none_and_is_not_read_to_its_end():
    sent = []

    def without_end():
        while True:
            sent.append(1)
            yield b"\0" * 65_536

    assert _client(_as_commons_does(_drawn(body=b"\0" * MAX_BYTES))).small_copy(NIGHT) == b"\0" * MAX_BYTES
    assert _client(_as_commons_does(_drawn(body=without_end()))).small_copy(NIGHT) is None
    assert len(sent) == MAX_BYTES // 65_536 + 1


@pytest.mark.parametrize("status", [404, 429, 500])
def test_an_answer_that_is_not_the_picture_is_unavailable_not_a_picture_without_one(status):
    with pytest.raises(RegistryUnavailable, match=str(status)):
        _client(_as_commons_does(_drawn(status=status))).small_copy(NIGHT)


def test_a_copy_that_dribbles_in_is_given_up_on(monkeypatch):
    """Each chunk is inside the read timeout, and the whole of it is not."""
    clock = iter(range(0, 1000, 4))
    monkeypatch.setattr(pictures_module.time, "monotonic", lambda: next(clock))

    with pytest.raises(RegistryUnavailable, match="longer than 10 seconds"):
        _client(_as_commons_does(_drawn(body=(b"\0" for _ in range(100))))).small_copy(NIGHT)


def test_commons_out_of_reach_is_unavailable():
    def refused(request):
        raise httpx.ConnectError("no route")

    client = CommonsPictures(user_agent="arrt test", transport=httpx.MockTransport(refused))

    with pytest.raises(RegistryUnavailable, match="could not be reached"):
        client.small_copy(NIGHT)
