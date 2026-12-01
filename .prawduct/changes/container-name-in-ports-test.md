---
schema: 1
type: chore
scope: container-name-in-ports-test
date: 2026-11-30
title: A test of the built image's port names its container, so testament can cache it
---
`test_a_container_docker_published_no_loopback_port_of_fails_by_name` let `ArrtContainer` draw a random container name,
which testament reads as an input that changes on every run. It passes `name="a-name"`, as the test beside it does. Its
assertion is unchanged. The owner's rulings 8 and 9 of 2026-11-30 (the deploy of v0.12.1) travel with it.

## Consumer note
none: test-only, and the owner's rulings.
