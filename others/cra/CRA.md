# CRA My Account — what is known

Automated by `cra_sync.py` (skill `cra`). Planned in
`openspec/changes/add-cra-companion-skill/`.

## Accepted risk

CRA's *Authentication terms and conditions of use* (footer of My Account)
forbid "any script, robot, spider, web crawler, screen scraper, automated query
program or other automated device ... to monitor or copy the content", and let
CRA suspend or revoke access without notice "for operational reasons ...
including ... the use of scripts, web crawlers or screen scrapers". The owner
read this and chose maximum automation on 2026-12-04. A suspension would also
stop Wealthsimple Auto-fill. The authenticator app stays registered as the way
back in.

Everything the script does is shaped by that: at most one automatic sign-in a
day, human pacing, only new letters opened, a real headed Chrome, no retry of a
rejected sign-in the same day, no writes except passcode grid renewal.

## Sign-in screens (seen 2026-12-04)

| Screen ID | What | Controls |
|---|---|---|
| — | canada.ca "Sign in to your CRA account" | link "CRA user ID and password" → `ams-sga.cra-arc.gc.ca/gol-ged/awsc/amss/entry?target=login&lang=en&program=spoe&idp=cms` |
| — | browser check, "Please wait" | none; redirects by itself after a few seconds |
| CMS.30 | CRA Sign-in on `cms-sgj.cra-arc.gc.ca` | `#userid`, `#password`, `#submitButton`; invisible hCaptcha iframe (passed silently in headed Chrome) |
| CMS.31 | CRA sign-in information, last sign-in time | `#submitBtn` "Next" |
| AMS.tfa0b | MFA passcode options | radios `#totp` (authenticator app), `#gridID` (passcode grid); `#submitButton` |
| AMS.tfa2c | authenticator passcode entry | `#otp`; radios `#doNotAcceptCookie` (ask every time), `#doAcceptCookie` (skip for 8 hours on this device); `#submitButton` |
| WEL.01 | Welcome, Angular app at `apps1.ams-sga.cra-arc.gc.ca/gol-ged/mima/ngbeta/#/spoe` | "Security settings", "Individual Account" card with unread mail count, "Sign out" |

Grid challenge (seen 2026-12-04): `/gol-ged/awsc/amss/2fa/grid/challenge/show`.
It asks for three cells per sign-in, different each time (C1, B1, D4 / A2, C1,
B3 / ...); each input's label names its cell, and `signin.grid_inputs` reads
the cell from the label. A fresh Chrome profile is asked every time.

## My Account navigation

Reaching a page by changing the address, even only the `#` route, sends the
app back to Welcome. Navigation must click the app's own links: the
"Individual" card on Welcome, then `a[href="#/ind/..."]` links, going through
`#/ind/overview` when a page (mail, a letter) hides the sidebar, and the
browser's Back button from a letter.

| Page | Route | What is read |
|---|---|---|
| Overview | `#/ind/overview` | sidebar links to everything below |
| Mail | `#/ind/communications/home` | `app-com-list-item` rows: `.com-item-title`, `.com-item-date`, `.com-item-reference-left` ("Reference number: ..."), `.com-item.unread`; virtual scroll, newest first; notices of assessment also appear as "(HTML version)" copies, which are skipped |
| Letter | `#/ind/communications/openLetter` | reached by clicking a row then "Open"; the "PDF" button downloads a real PDF, named like `Available_Payments_Summary_<timestamp>.pdf`. Opening a letter marks it read at CRA |
| Savings and pension plans | `#/ind/savings/savings-plan-summary` | "RRSP deduction limit for YYYY:", "RRSP contribution room for YYYY:", "TFSA contribution room:" with "As of January 1, YYYY", "FHSA participation room:" (may say "not available") |
| Accounts and payments | `#/ind/accounting/accounting-summary` | "Income tax balance:", available payments "Balance: $x Credit" |
| Benefits and credits | `#/ind/benefits/benefits-summary` | one "Payments" link per program: `#/ind/benefits/payments/GSISS` (Groceries and Essentials), `CIISS` (Carbon Rebate), `OTISS` (Ontario trillium); each a table of date, amount, Issued/Expected |

## Sign-in budget

At most five sign-ins a day (the owner's limit), counted in `state.json` (`sign_ins`), manual runs
included; `--yes` overrides. On 2026-12-04 development signed in about nine
times in an hour; the owner asked that this never happen again because it
could trigger CRA account-security checks.

## Passcode grid

Security settings → "Continue to Multi-factor authentication"
(`#/ams/mfa/entry`, A-AMS.tfa0c) → link "Passcode grid"
(`#/ams/mfa/passcode-grid/manage`, A-AMS.tfa6).

- One HTML `<table>`: header row `'' A B C D E`, row labels `1`–`5`, 25 `TD`
  cells of 3 characters.
- Expiry in the page text: "it will expire on July 14, 2027". A grid lasts 18
  months; renewal is due from 2027-04-15.
- Buttons: "Print/Save PDF", "Delete grid", "Delete and generate new grid".

## Keychain

A dedicated keychain, `~/Library/Keychains/cra-companion.keychain-db`, not in
the search list and not synchronizable, holds generic passwords under service
`cra-companion`:

| Account | Secret |
|---|---|
| `user-id` | CRA user ID |
| `password` | CRA password |
| `grid` | JSON `{"cells": {"A1": "...", ..., "E5": "..."}, "expires": "YYYY-MM-DD"}` |

Its unlock key is the login-keychain item `cra-companion/vault-key`, which the
script only reads. Each run unlocks the dedicated keychain and locks it again.

Why not the login keychain alone: from 2026-12-04, any write to it from
`security` raised "security wants to use the login keychain" on every call,
while reads stayed silent, and an unattended grid renewal must write. Writes
to a keychain the script unlocks itself never prompt. Items are replaced by
delete-then-add, because `add-generic-password -U` prompts even there. Every
`security` call has a 30-second limit, so a locked keychain fails the run
instead of hanging it.

Any process running as the owner can read the vault key and therefore the
secrets while the Mac is unlocked; the owner accepted that for unattended
renewal.

## Not yet seen

- Whether `claude -p` under launchd reaches the Gmail and Calendar connectors.

## Browser mode

Runs default to headless Chrome (`--headless=new`), at the owner's
preference, started as a plain process like the windowed mode. A
normal-Chrome user agent and a 1440x900 screen replace headless's
`HeadlessChrome` user agent and 800x600 screen. `navigator.webdriver` is
false either way. `sync --headed` keeps the earlier off-screen window, which
CRA accepted throughout 2026-12-04.

If a headless sign-in fails, `state.json` gets `headless_rejected` and later
runs use the window automatically. Deleting that key, or `sync --headless`,
tries headless again. `headless_ok` records the last day it worked. First
headless sign-in on 2026-12-04 was accepted with no captcha.

## Kept session

At the owner's request, `sync --manual` stays signed in and leaves Chrome
running on port 9334, so the next command reuses the session without a new
sign-in or counting against the cap. Each run first opens `#/spoe` in the
running Chrome. If the sign-out control is there, the session is live; if CRA
ended it (about 15 idle minutes), the run signs in again. The scheduled
renewal and any run that fails after sign-in sign out and quit Chrome.
`cra_sync.py close` ends a kept session. While one is open, `explore` and
`setup` cannot share the profile.
