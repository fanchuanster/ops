---
name: smax-tickets
description: Draft, file and list SMAX service requests (Domain Management / Infra.mms AD) from the OpenText Service Portal, starting with the legacy @microfocus.com email report for the Windows team
argument-hint: "legacy-email --account <ad-user> --email <legacy-email> [--submit] | list [--state open|closed|all]"
---

# SMAX Tickets Skill

Files requests in the SMAX Employee Self-Service portal through
`tools/smax.py`, which drives the portal with Playwright behind OpenText SSO.
It fills the Domain Management offering and submits it without pausing for
review; `--draft` fills the form and stops instead, for a dry run.

Request: $ARGUMENTS

## Credentials

`SMAX_URL`, `SMAX_USER` and `SMAX_PWD`, read from the process environment and,
failing that, the Windows User store (a session started before they were set
cannot see them). Never print, log or paste their values.

## Legacy-email report to the Windows team

Some Infra.mms AD accounts still carry a legacy `@microfocus.com` email, so
invitations sent by OpenText email fail. File it directly:

```powershell
python tools\smax.py legacy-email --account albert.van-trikt --email albert.van-trikt@microfocus.com
```

Repeat `--account` and `--email` once per affected user (same order). It
submits immediately and prints the request number; report that number and the
portal link to the user. Add `--draft` to fill the form without filing; it
prints the field values and saves `tmp\smax_draft.png`.

Defaults are wdong2's own requester values: urgency "This issue partially
blocks my work", impact "Multiple users", product "ADM ART Support and SaaS
Prod Line", group ADM, function SaaS, datacenter
`AMS/Canada/Toronto/MCC/TMD01/Trade`, domain Infra.mms, action Modify on
Personal Account. Override with `--urgency`, `--impact`, `--product`,
`--product-group`, `--function`, `--datacenter`, `--domain`, `--title`. A value
the form does not offer stops the run and lists the matches.

## List requests

```powershell
python tools\smax.py list --state open
```

`--state` is `open` (default), `closed` or `all`. Prints number, state, kind and
title. Use it to confirm a submission.

## Notes

- The portal is slow; a run takes a few minutes. SSO sign-in is sometimes
  slow, and the script retries it once. On failure it saves
  `tmp\smax_login_failed.png`.
- Deep links to portal pages fail on a fresh session, so the script clicks
  through from the home page.
- Other offerings, comments and approvals are not supported.
