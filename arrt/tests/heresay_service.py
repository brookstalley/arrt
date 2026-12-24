"""A mock Heresay, answering in the shapes its contract (`api-contract.md`, 1.9) records, for the sender's tests.

Its handshake serves what production served on 2026-12-01 (v0.20.0: contract 1.11 alone). Each data call's
`Heresay-Contract` header is judged as Heresay's `Contracts.stated` judges it (`contract.py`): none is
`contract_missing`, a minor newer than the one served for its major, or a major not served, is
`contract_unsupported`, and an earlier minor is answered, with the stamp stating the version served rather than the
one stated (`ops/reading.py`).

Its refusals are Heresay's own: each code with the status, class and
retryability Heresay's `contract.py` gives it, and an id the store does not hold
answered as `tell.fetch` and `tell.search` answer it (`ops/tell.py`): `not_found`,
with the field it names (`reader`, or a fetch's `search`) in `errors`.

It keeps what a real one keeps that the sender's claims rest on: each reader by
(kind, name, version), each tell by its `Idempotency-Key` with the body it came
with (the same key with another body is `idempotency_key_reused`, the same
body a replay), and every tell in the order it arrived. `failing` scripts what
the next calls to a route meet: an answer's status and code, no answer at all,
or a tell kept and its answer lost. `retry_after` is the wait its refusals ask for.
"""

import json
import re
from dataclasses import dataclass, field
from typing import Any

import httpx
from heresay_client import HeresayClient

from arrt.library.heresay.sender import CLIENT_RETRIES

URL = "https://heresay.test"
KEY = "hk_test_SEEDED-KEY-never-in-a-log-0123456789"
ENVIRONMENT = "production"
PRODUCT = "pd_arrt"

#: The contract minors the handshake serves, as production served them on 2026-12-01.
SERVED_CONTRACTS = ("1.11",)

#: The retryable and refusing codes the contract lists, with their status, as a problem object carries them. Where a row
#: says that its class is not ours to know, it is served as the harder case: refused, and not called retryable.
PROBLEMS = {
    "store_unavailable": (503, "dependency", True),
    "rate_limited": (429, "refusal", True),
    "invalid_field": (422, "caller", False),
    "idempotency_key_reused": (409, "caller", False),
    #: A second attempt under a key whose first is still being answered. Its class is not ours to know.
    "idempotency_in_flight": (409, "caller", False),
    #: The product has used what it may for now. Its class is not ours to know.
    "budget_exhausted": (429, "refusal", False),
    "unauthenticated": (401, "refusal", False),
    "reader_not_allowed": (403, "refusal", False),
    "not_found": (404, "caller", False),
    "audience_not_allowed": (403, "refusal", False),
    "internal": (500, "internal", False),
    "contract_missing": (400, "caller", False),
    "contract_unsupported": (400, "caller", False),
    #: Not one of Heresay's codes: one a later Heresay, or a proxy before it, could answer.
    "product_suspended": (403, "refusal", False),
}


@dataclass
class Told:
    path: str
    key: str
    body: dict[str, Any]


@dataclass
class Heresay:
    environment: str = ENVIRONMENT
    #: The contract minors its handshake serves.
    served: tuple[str, ...] = SERVED_CONTRACTS
    #: Each reader's id by (kind, name, version).
    readers: dict[tuple[str, str, str], str] = field(default_factory=dict)
    #: Each tell kept, in the order it arrived; a replay adds nothing.
    told: list[Told] = field(default_factory=list)
    #: Every request that reached it, as (method, path).
    asked: list[tuple[str, str]] = field(default_factory=list)
    #: What the next calls to a path meet, in order: a code from `PROBLEMS`,
    #: "unreachable" (no answer), or "lost" (kept, and its answer never arrives).
    failing: dict[str, list[str]] = field(default_factory=dict)
    #: The `Retry-After` its refusals carry, as the header is written, or None for none.
    retry_after: str | None = None
    #: Every wait the client made inside a call, in seconds, none of them waited out.
    slept: list[float] = field(default_factory=list)
    #: The ids it gives start with this, so a reset store's ids differ.
    generation: str = "a"
    _keys: dict[str, tuple[str, str, dict[str, Any]]] = field(default_factory=dict)
    _counter: int = 0

    def reset(self) -> None:
        """A production reset: nothing kept, no reader, no key; and new ids from here on."""
        self.readers.clear()
        self.told.clear()
        self._keys.clear()
        self.generation = chr(ord(self.generation) + 1)

    def client(self, *, key: str = KEY, environment: str = ENVIRONMENT) -> HeresayClient:
        async def no_wait(seconds: float) -> None:
            self.slept.append(seconds)

        return HeresayClient(
            URL,
            key,
            environment=environment,
            http=httpx.AsyncClient(transport=httpx.MockTransport(self.handle)),
            retry=CLIENT_RETRIES,
            sleep=no_wait,
            jitter_draw=lambda: 0.0,
        )

    def tells(self, path: str) -> list[Told]:
        return [each for each in self.told if each.path == path]

    # -- answering ------------------------------------------------------------

    def _id(self, prefix: str) -> str:
        self._counter += 1
        return f"{prefix}_{self.generation}{self._counter}"

    def _stamp(self, contract: str) -> dict[str, Any]:
        state = len(self.told)
        return {
            "policy": None,
            "policy_version": None,
            "store_state": state,
            "latest_store_state": state,
            "behind": False,
            "contract": contract,
            "viewer": PRODUCT,
            "environment": self.environment,
        }

    def _problem(self, code: str, *, path: str | None = None) -> httpx.Response:
        status, kind, retryable = PROBLEMS[code]
        body: dict[str, Any] = {
            "type": f"urn:heresay:error:{code}",
            "title": f"the mock says {code}",
            "status": status,
            "code": code,
            "class": kind,
            "retryable": retryable,
            "request_id": "req_mock",
        }
        if path is not None:
            body["errors"] = [{"path": path, "code": code}]
        headers = {} if self.retry_after is None else {"retry-after": self.retry_after}
        return httpx.Response(status, json=body, headers=headers)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.asked.append((request.method, path))
        scripted = self.failing.get(path)
        failure = scripted.pop(0) if scripted else None
        if failure == "unreachable":
            raise httpx.ConnectError("the mock is not answering", request=request)
        if failure is not None and failure != "lost":
            return self._problem(failure)
        if request.headers.get("authorization") != f"Bearer {KEY}":
            return self._problem("unauthenticated")
        if path == "/contract":
            return self._handshake()
        body = json.loads(request.content)
        contract = self._answering(request.headers.get("heresay-contract"))
        if isinstance(contract, httpx.Response):
            return contract
        if path == "/readers":
            return self._register(body, contract)
        answer = self._tell(path, request.headers["idempotency-key"], body, contract)
        if failure == "lost" and answer.status_code == 200 and not answer.json().get("replayed"):
            raise httpx.ReadTimeout("the answer was lost on its way back", request=request)
        return answer

    def _answering(self, stated: str | None) -> str | httpx.Response:
        """The served version that answers a call stating ``stated``, or Heresay's refusal of it."""
        if stated is None or not stated.strip():
            return self._problem("contract_missing")
        matched = re.fullmatch(r"(\d+)\.(\d+)", stated.strip())
        if matched is None:
            return self._problem("contract_unsupported")
        for served in self.served:
            major, minor = served.split(".")
            if int(major) == int(matched[1]):
                return served if int(matched[2]) <= int(minor) else self._problem("contract_unsupported")
        return self._problem("contract_unsupported")

    def _handshake(self) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "service": "heresay",
                "environment": self.environment,
                "product": PRODUCT,
                "roles": ["consumer"],
                "contracts": [{"version": each, "status": "stable", "sunset": None} for each in self.served],
                "default_policy": None,
                "default_policy_version": None,
                "store_state": len(self.told),
            },
        )

    def _register(self, body: dict[str, Any], contract: str) -> httpx.Response:
        triple = (body["kind"], body["name"], body["version"])
        created = triple not in self.readers
        if created:
            self.readers[triple] = self._id("rd")
        return httpx.Response(200, json={"reader": self.readers[triple], "created": created, "stamp": self._stamp(contract)})

    def _tell(self, path: str, key: str, body: dict[str, Any], contract: str) -> httpx.Response:
        if key in self._keys:
            first_path, first_body, answer = self._keys[key]
            if (first_path, first_body) != (path, body):
                return self._problem("idempotency_key_reused")
            return httpx.Response(200, json={**answer, "replayed": True})
        if body["reader"] not in self.readers.values():
            return self._problem("not_found", path="reader")
        events = {answer.get("event") for _, _, answer in self._keys.values()}
        if path == "/tell/fetch" and body["search"] is not None and body["search"] not in events:
            return self._problem("not_found", path="search")
        if path == "/tell/search":
            answer = {"event": self._id("st"), "stamp": self._stamp(contract)}
        else:
            answer = {
                "request": self._id("st"),
                "document": self._id("doc"),
                "document_new": True,
                "stamp": self._stamp(contract),
            }
        self.told.append(Told(path, key, body))
        self._keys[key] = (path, body, answer)
        return httpx.Response(200, json=answer)
