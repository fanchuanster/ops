---
name: gemini-bill
description: Check Gemini API spend for the two Google accounts, dong232026 and wwwdddd3434 — daily cost for the last N days, 28-day total, spend cap, credit warnings and token usage, read from AI Studio
argument-hint: "[days, default 10, max 28] [account, default both]"
---

# Gemini Bill

Reads the Gemini API bill for two Google accounts from AI Studio's own Spend and
Usage pages. Request: $ARGUMENTS

| Account | Chrome profile | Port | Key |
|---|---|---|---|
| `dong232026` | `~/.cache/claude-chrome-gemini-dong232026` | 9334 | `…KKRg`, the kj console's main `GEMINI_API_KEY` |
| `wwwdddd3434` | `~/.cache/claude-chrome-gemini` | 9333 | `…28RY`, the kj console's `GEMINI_API_KEY_FALLBACK` |

Project and billing account names ("Default Gemini Project", "My Billing
Account") are Google's defaults and do not tell the accounts apart.

## Run

```bash
node ~/ws/ops/others/gemini-billing/gemini_bill.mjs --days <N> [--account dong232026|wwwdddd3434]
```

No installs: plain Node (built-in WebSocket) driving Chrome over the DevTools
protocol. Without `--account` it reports both, one after the other. Each account
has its own Chrome window, reused or launched if none is open; a profile signed
in as the wrong account is an error.

## Relay

For each account, give the user the per-day table and the N-day total, then the 28-day total,
the spend cap, and any `WARNING:` line verbatim — "Prepay credits depleted"
means Gemini calls on this key are failing until credits are bought. Note the
current day is partial: costs take hours to appear.

The amounts are almost certainly **CAD**: the page prints a bare `$` but the
spend cap is shown in `CA$`.

## Exit codes

- `0` — done.
- `3` / `LOGIN_REQUIRED` — the session expired. Tell the user to sign in as
  the account named in the message, in that account's Chrome window, never ask
  for the password, then rerun. The other account's report is still valid.
- `1` — anything else; report the error.

## Why it is built this way

- **No API exists for this.** A Gemini API key (such as `GEMINI_API_KEY` in
  `~/ws/kj/.env`) can only call models; Google exposes no usage or
  cost endpoint for it, and the Cloud Billing API has no cost data without a
  BigQuery export, which only records from the day it is enabled.
- **Daily figures come from the network, not the DOM.** The spend chart's
  accessible data table stays empty when clicked, so the script reads the
  `BillingSduiService/GetSdui` response instead: a 13-digit epoch-ms
  timestamp followed by a decimal is the cost of the day that **ends** then; a timestamp with no
  decimal after it is a zero day. The first occurrence of each timestamp wins,
  because the chart's range endpoints and maximum are repeated at the end. The
  `daily rows sum` printed beside the page total is the self-check — if they
  disagree, Google changed the format.
- **The page defaults to 28 days**, so `--days` above 28 is refused.
- **Chrome is launched normally, then attached to** — Google refuses sign-in
  in browsers started by an automation framework.
