---
schema: 1
type: fix
scope: heresay-client-0-12
date: 2026-12-24
title: Arrt moves to Heresay client 0.12.0, and a wait Heresay asks for shows on Status
---
The pin moves from `heresay-client` 0.9.0 (`b000230e`) to 0.12.0 (`dbac254c`, tag `v0.12.0`), under the owner's ruling
of 2026-11-29 that Arrt follows Heresay's current client. Both state contract 1.9, and the requests Arrt makes are byte
for byte the same (every call run on both, in clean interpreters, against a mock transport). No other package moves.
0.12.0 requires Python 3.14, which the server's manifest, lock, image and CI already use.

- **A `Retry-After` is waited out by the sender, not inside the client's call.** The client slept as long as an answer
  asked, before each of its three retries, with no bound before 0.12.0 and up to a day each since. All that time Status
  said sending was on and the task board said a pass was running; the client's own log line was the only sign. The
  client is now given no retries of its own, and the sender waits the longer of its own wait and what Heresay asked
  for. Status says why and when it tries again. A Heresay that asks for longer than a day is asked again each day. A passing 503 now ends the
  pass and waits five seconds, where the client tried again after a fifth of one.
- **A tell whose first attempt Heresay is still answering waits, and is sent again.** Were it refused as the caller's
  mistake (`idempotency_in_flight`), Arrt would have set it aside for good. A budget spent for now (`budget_exhausted`)
  is waited out too, where it would have stopped the sender until a restart.
- **The journal says how long a wait is.** `heresay.unreachable` carries `wait_seconds` and `retry_at`, and is said again
  when Heresay asks for a longer wait.
- **Arrt keeps its own queue for now.** 0.12.0 brings a durable queue and sender, which are to replace Arrt's once they
  can take in what Arrt already sent and hold where the whole product is refused: `architecture.md` § Communication &
  Boundaries.

What 0.10.0 to 0.12.0 add besides (a run on a tell, documents in parts, formal readings, an ask, a page's written date)
Arrt does not use.

## Consumer note

none: Arrt Player does not call Heresay, and the contract package is unchanged. Nothing in a deployment's settings
changes, and the queue's file is untouched. Rolling Heresay back below contract 1.9 still means moving Arrt back to
client 0.8.0 first.
