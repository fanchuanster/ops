---
name: gemini-bill
description: Check Gemini API spend for the wwwdddd3434 Google account — daily cost for the last N days, 28-day total, spend cap, credit warnings and token usage, read from AI Studio
argument-hint: "[days, default 10, max 28]"
---

# Gemini Bill

Reads the Gemini API bill for the **wwwdddd3434** Google account (project "Default
Gemini Project", billing account "My Billing Account") from AI Studio's own
Spend and Usage pages. Request: $ARGUMENTS

## Run

```bash
node ~/ws/ops/others/gemini-billing/gemini_bill.mjs --days <N>
```

No installs: plain Node (built-in WebSocket) driving Chrome over the DevTools
protocol. It reuses a Chrome window on port 9333 with its own profile at
`~/.cache/claude-chrome-gemini`, launching one if none is open.

## Relay

Give the user the per-day table and the N-day total, then the 28-day total,
the spend cap, and any `WARNING:` line verbatim — "Prepay credits depleted"
means Gemini calls on this key are failing until credits are bought. Note the
current day is partial: costs take hours to appear.

The amounts are almost certainly **CAD**: the page prints a bare `$` but the
spend cap is shown in `CA$`.

## Exit codes

- `0` — done.
- `3` / `LOGIN_REQUIRED` — the session expired. Tell the user to sign in as
  wwwdddd3434 in the Chrome window that just opened, never ask for the
  password, then rerun.
- `1` — anything else; report the error.

## Why it is built this way

- **No API exists for this.** A Gemini API key (the `AQ.…` one in
  `~/ws/kj/cloud/console/.env`) can only call models; Google exposes no usage or
  cost endpoint for it, and the Cloud Billing API has no cost data without a
  BigQuery export, which only records from the day it is enabled.
- **Daily figures come from the network, not the DOM.** The spend chart's
  accessible data table stays empty when clicked, so the script reads the
  `BillingSduiService/GetSdui` response instead: a 13-digit epoch-ms
  timestamp followed by a decimal is that day's cost; a timestamp with no
  decimal after it is a zero day. The first occurrence of each timestamp wins,
  because the chart's range endpoints and maximum are repeated at the end. The
  `daily rows sum` printed beside the page total is the self-check — if they
  disagree, Google changed the format.
- **The page defaults to 28 days**, so `--days` above 28 is refused.
- **Chrome is launched normally, then attached to** — Google refuses sign-in
  in browsers started by an automation framework.
