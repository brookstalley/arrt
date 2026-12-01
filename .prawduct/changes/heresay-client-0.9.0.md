---
schema: 1
type: chore
scope: heresay-client-0.9.0
date: 2026-12-01
title: Arrt moves to Heresay client 0.9.0, which states contract 1.9
---
The pin moves from `heresay-client` 0.8.0 (`ed1e3221`, contract 1.7) to 0.9.0 (`b000230e`, contract 1.9), Heresay's
newest published client, under the owner's ruling of 2026-11-29 that Arrt follows Heresay's current client. Heresay's
session confirmed on 2026-12-01 that production runs v0.20.0 serving contract 1.11 alone, which answers a 1.9 client,
and that 0.9.0 is the client to use. Per the client's CHANGELOG the typed methods are unchanged and nothing Arrt sends
changes but the contract header; its additions (a bearer function, `expect_preview`, `curation.load` from the release)
are optional and Arrt uses none of them.

The mock Heresay served only 1.7, which 0.9.0 refuses at start-up (29 sender and status tests went red on the new pin
before it moved). It now serves what production served on 2026-12-01 (1.11), and each stamp states the minor its
request stated. A new sender test pins the rollback hazard the client names: a Heresay serving only 1.8 stops the
sender at the handshake with nothing sent and the queue left waiting. Before rolling Heresay back below 1.9, move
Arrt back to 0.8.0.

## Consumer note
none: Arrt Player does not call Heresay, and the contract package is unchanged.
