# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Musicians, including hackathon judges trying it live, who want to jam on their own instrument with a backing band shaped by artists or genres they like. Used on a laptop, sitting with an instrument nearby.

## Product Purpose

Pick your instrument, artists and/or genres, plus key, tempo and length; the app generates a backing band (Stable Audio) with your instrument left out. The session page plays it, records your take, and the complete page analyses it. Success: a musician gets from the start page to playing over a band that fits their taste in under a minute.

## Positioning

Artist names never enter the generation prompt. Style comes from WASABI similarity tags (QMUL), so the band is "in the style of" an artist without copying them. Two modes: Play along (the band plays, you improvise) and Call and response (the AI plays a 1, 2 or 4 bar call on your instrument, the band keeps the groove while you reply).

## Operating Context

Hackathon demo (Music Hackspace, London, December 2026), run from a laptop. Flask app: the start page hands everything to `/session` through the query string. A shared top bar (`templates/topbar.html`, "Music Hackspace / My sessions") is included on every page.

## Capabilities and Constraints

- Desktop web only for now.
- Every START press calls Stability and spends credits.
- The `/session` query parameters (prompt, duration, instrument, artists, genres, key, tempo, transitions, length, mode, bars) must not change.
- Stable Audio follows tempo well but key only loosely; the page must stay honest about that.
- WASABI / wsim-tools data is CC BY-NC-SA (non-commercial).
- Artist photos are licensed, with credits in `start-page/CREDITS.md`.

## Brand Commitments

Name: Music Hackspace. No costume themes (fake hardware, vintage props) and no condensed all-caps type: both rejected by the user. Benchmark for "professional": pro music software (Ableton, Splice, Native Instruments).

## Evidence on Hand

31 curated artists with photos and a searchable list of WASABI artists; genre photos; measured accuracy notes (tempo followed in 8/8 test tracks, key in about 6 of 10). No testimonials, user counts or press: do not invent any.

## Product Principles

1. Get the musician playing fast: every choice has a sensible default.
2. Honest about the machine: say what the model follows and what it doesn't.
3. Style, not imitation: artists shape the sound through tags, never by name.
