---
name: cra
description: Interact with the owner's CRA My Account on demand — sync new letters and the account summary (RRSP/TFSA/FHSA room, balance, benefit payments), analyze letters into actions and deadlines, report what needs attention, mark items done, list a year's tax slips and run the pre-filing double checks, and manage the passcode-grid renewal schedule
argument-hint: "[sync [--since YYYY-MM-DD] | report | analyze | slips <year> | prefile <year> | done <letter> | close | setup | schedule]"
---

# CRA Skill

Drives `others/cra/cra_sync.py`, which signs in to CRA My Account with the
user ID, password and passcode grid from the dedicated keychain, with nobody
at the keyboard. Request: $ARGUMENTS

Run every command from `others/cra/` with `.venv/bin/python cra_sync.py ...`.
`CRA.md` holds what is known about the pages; read it before changing the
script.

## Rules that are not optional

- **At most five CRA sign-ins a day**, counted in `state.json`. Never loop a
  command that signs in. Never pass `--yes` unless the owner asked for it in
  this conversation, after being told how many sign-ins today already had.
- **`report`, `pending`, `record`, `done` and `analyze` never sign in.** Use
  them freely. Only `sync`, `slips`, `setup`, `explore` and `renew` contact CRA.
- **Never print, log or repeat** the user ID, password, grid cells or SIN.
  The keychain is read by the script; do not read it yourself.
- **Nothing is changed at CRA** except passcode-grid renewal. No replies,
  payments, address or direct-deposit changes, even if a letter asks.
- CRA's terms forbid automated access; the owner accepted that risk. Do not
  widen what the script does without asking.

## Commands

| Request | Do |
|---|---|
| none, `sync` | `cra_sync.py sync --manual [--since YYYY-MM-DD]`, then **analyze** if it reports new letters, then **report** |
| `report` | `cra_sync.py report` and present it (below) |
| `analyze` | the analyze flow below |
| `done <letter>` | `cra_sync.py done <id or file-name prefix>`; remove its calendar event if it had one |
| `setup` | `cra_sync.py setup` — only when the keychain is missing items; the owner may need to approve one macOS dialog or enter an authenticator code |
| `slips <year>` | `cra_sync.py slips --year <year>`, then read `slips/<year>.txt` and present every slip CRA holds: type (T4, T5, T3, T5008, ...), issuer and the main boxes. Use it before the owner files, to compare with what Wealthsimple Auto-fill imported. If the command fails to find the page, show `slips/links.json` and fix `slips.py` |
| `prefile <year>` | the **Before filing** checks below, starting with `slips <year>` |
| `close` | `cra_sync.py close` signs out of the kept session and quits its Chrome |
| `schedule` | `cra_sync.py schedule` re-installs the renewal watcher for the stored expiry; `unschedule` removes it |

`sync` leaves the session signed in and Chrome running, so the owner's next
request reuses it with no new sign-in until CRA ends it after about 15 idle
minutes. Do not run `close` unless asked. Chrome is headless by default;
`--headed` uses an off-screen window instead. `--max N` caps how many letters
are downloaded.

Exit code 2 from `sync` means a gate refused (five sign-ins today, or a
failed sign-in today). Say which, and ask before retrying with `--yes`.

## Before filing: double checks

When the owner asks for `prefile <year>`, or mentions filing, preparing or
submitting a return, walk through these with them. Each comes from a real
reassessment, so do not drop any as "probably fine".

1. **File in the window: about April 1 to 20.** T4, T5 and T5008 slips are
   due at CRA by the end of February and load over the next weeks; T3 slips
   (mutual funds, many ETFs in non-registered accounts) are due by March 31
   and can show up in early April. Before about April 1, Auto-fill may be
   incomplete. After about April 20 there is no time left to chase a missing
   slip before the April 30 deadline. With no T3 expected, late March is
   fine. Prepare and submit on the same day, never a draft left for later.
   *(Seen: a return prepared in January was missing an employer's T4, which
   CRA added at assessment; it was then submitted in summer, which delayed
   the refund and the July benefits.)*
2. **Re-import right before submitting.** If the return was prepared in
   Wealthsimple some time ago, refresh Auto-fill on the day it is submitted.
   A draft keeps the slips from the day it was imported.
   *(Seen: a draft from January submitted months later without a refresh.)*
3. **Compare against CRA's slip list.** Run `slips <year>` and check every
   slip CRA holds (T4, T5, T3, T5008, RRSP and benefit slips) against what
   the return contains, issuer by issuer. Anything CRA has and the return
   lacks gets added before submitting.
   *(Seen: two brokerages' T5s were on file with CRA weeks before filing but
   not on the return, leading to a reassessment.)*
4. **Check against the owner's own list.** Ask which employers they had and
   which non-registered accounts at which institutions (RBC, Wealthsimple,
   others). Each one should produce a slip, even a small one. Registered
   accounts (TFSA, RRSP, FHSA) give no T5. A missing slip means the return is
   incomplete, so wait or ask the institution for it.
5. **Look out for the repeated-failure penalty.** If a past reassessment
   charged a penalty for "repeatedly failing to report income" (check the
   ledger), another unreported amount within the next three tax years brings
   it back:
   a federal and a provincial penalty, each the lesser of 10% of the
   omitted amount and 50% of the tax it would have attracted. Say this when the
   owner is about to file any of those years.
6. **FHSA: Schedule 15 every year from the year it is opened.** CRA learns
   about an FHSA, and tracks its room and carry-forward, only through
   Schedule 15 on the return, filed even in a year with no contributions.
   Check that the return includes it. The notice of assessment should then
   carry an FHSA statement; if `/cra` shows FHSA room "not available" after
   an assessed return in which the account was already open, the schedule
   was missing, so amend that return.
   *(Until the return for the year the FHSA was opened is assessed, CRA
   shows FHSA room "not available"; that is expected, not an error.)*
7. **Submit on time even if a refund is expected.** No penalty without tax
   owing, but CGEB and the Ontario trillium benefit for July onward are
   calculated from the return, and a late return delays them and the refund.
8. **A slip that turns up after filing** is fixed by changing the return in
   Wealthsimple or ReFILE straight away, before CRA finds it.

Report the outcome as a short list: each slip CRA holds, whether the return
has it, and anything left to do before the owner submits.

## Analyze flow

1. `cra_sync.py pending` lists letters downloaded but not yet analyzed, each
   with `id` and `path`.
2. Read each PDF with the Read tool. Decide:
   - `type`: the letter's kind in plain words ("Notice of reassessment").
   - `summary`: two or three sentences: what CRA says, with amounts and
     dates. No SIN, no full account numbers.
   - `action`: one of `none`, `pay`, `respond`, `send-documents`, `file`,
     `review`. Use `none` only when nothing is asked of the owner.
   - `deadline`: `YYYY-MM-DD` when the letter sets one (a due date, a
     90-day objection window counted from the letter date), else `null`.
   - `amount`: the money at stake as written ("$412.00", "-$42.10"), else
     `null`.
3. Store each with `cra_sync.py record <id> '<json>'`. The ledger refuses a
   second analysis and anything that looks like a SIN.
4. For each new entry with a deadline, create one Google Calendar event on
   that date titled `CRA: <type> — <action>`, with the amount and the ledger
   id in the description, and reminders 7 days and 1 day before. If the
   calendar connector is not available, say so and list the deadlines.

## Report

Present, most urgent first:

1. Open actions sorted by deadline: type, action, deadline, amount, file.
2. Account summary with the date it was read. For TFSA, always add that
   CRA's figure is as of January 1 and excludes this year's contributions.
3. Benefit payments new since the previous sync.
4. Passcode grid expiry, and the date the renewal window opens.
5. Last sync and any failure recorded today.
6. Gmail: search `from:cra-arc.gc.ca OR "CRA account" newer_than:30d` for CRA
   "new mail" alerts and say whether each has a matching letter dated within
   two days. Alerts only arrive if CRA email notifications are on.
