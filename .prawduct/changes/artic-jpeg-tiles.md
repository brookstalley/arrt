---
schema: 1
type: fix
scope: artic-jpeg-tiles
date: 2026-11-30
title: An Art Institute work's full-size image can be fetched again
---
The owner's "Yes please fix and correct" of 2026-11-30 (#109). The Art Institute's image host refuses two kinds of
request, and every full-size fetch made one or both: PNG tiles, which dezoomify-rs asks for wherever an `info.json`
allows it, and a User-Agent containing `github.com`, which Arrt's default does, unless the museum's `AIC-User-Agent`
header comes with it. The museum's reader now describes its tiles as JPEG and sends that header, which carries
`ARTIC_USER_AGENT`, with each tile. Every other source is fetched as before. The plugin interface is 1.8.

The drift alarm: the binary's own probes ask a host that serves what it lists, a known-blocked row may say
`intermittent` (a green run then passes, until the row expires), and #109's three rows are gone.

## Consumer note

A deployment changes nothing. A plugin written for 1.7 loads unchanged. A work whose Art Institute fetch failed is
fetched by retrying it. The Player contract and the API are unchanged.

`AIC-User-Agent`, with the contact address a deployment puts in `ARTIC_USER_AGENT`, follows a redirect if the museum's
image host ever answers one (`security-model.md`).
