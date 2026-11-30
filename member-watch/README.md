# USCBC Member Watch

Internal web app for the membership team. Each member company gets a card with sourced news grouped as
big moves, news, China activity, challenges, budget and people/HR, plus a "why it matters" note and a suggested
next step. It refreshes itself every morning. New items are flagged unread; items older than 45 days move to a
per-member archive; a Quarterly review tab summarizes everything logged in a quarter.

No login (by design). Anyone who can open the URL can view and edit. Staff can type their name once
("Set your name") so edits show who made them.

## How sources are checked
Every item must pass all of these or it is dropped and never shown:
1. The link was returned by a real web search in that same research call (the model cannot supply a link of its own).
2. The page opens (404/410 = dropped), and it is a public https address (internal addresses are refused).
3. The page text mentions the company.
4. A second, cheaper model reads the page and confirms it supports the item's title, summary and date.

Badges on each item: **Source checked** (all four passed), **Link from search** (site blocks automatic reading, usually a
paywall; the link is real search output but could not be read; set `STRICT_SOURCES=1` to drop these too),
**Link no longer opens** (a later re-check found it dead; links are re-checked every 30 days).

## Run it
    cp .env.example .env        # put your ANTHROPIC_API_KEY in it
    docker build -t member-watch .
    docker run -d --name member-watch --env-file .env -p 8000:8000 -v mwdata:/data --restart unless-stopped member-watch

Then open http://localhost:8000. On first start it loads the 266-member roster from `seed.json`.
Keep the `/data` volume: it holds the database (edits, read state, history).
On a hosting service (Render, Fly.io, Azure/AWS container apps, an internal server): deploy this folder as a Docker
service, attach a persistent disk at `/data`, set `ANTHROPIC_API_KEY`, and keep it to ONE instance (it also runs the
morning scheduler).

## The morning update
Starts at `SWEEP_TIME` (default 06:30 America/New_York) with the server running. Each morning it researches up to
`DAILY_BATCH` (45) members: At risk / Renewal due / Pending cancellation daily, board-contact companies every 3 days,
everyone else weekly, oldest first. The first full pass over all 266 members takes about a week; press
"Update now" (or run `python sweep.py --limit 300`) to do it sooner.
Cost: web search is $10 per 1,000 searches (max 4 per member, so at most about $1.80/day at 45 members) plus model tokens
at your current rates; check the Claude Console for the exact figure after the first day.

## Your team's fields
Status, owner, renewal date, main contact and notes are edited on each card and are never changed by the update.

## Files
`app.py` server and scheduler · `sweep.py` daily research · `verify.py` source checks · `db.py` storage ·
`static/` the page · `seed.json` starting roster · `test_all.py`, `test_api.py` tests (run `python test_all.py`)

## Protecting it
Because there is no login, ask IT to limit who can reach the URL (VPN, office IP allowlist, or an SSO proxy in front of it).
The roster and the notes your team writes are confidential.
