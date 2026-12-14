---
name: quixy-ticket
description: Raise a Quixy CPE Incident to R&D (Performance Engineering / LRE, or QC/ALM) on rdapps.otxlab.net, previewing before submitting
argument-hint: "[team and problem description]"
---

# Quixy Ticket Skill

Raises a CPE Incident to R&D through `others/ot/quixy_ticket.py`. Request: $ARGUMENTS

Portal: https://rdapps.otxlab.net/quixy/#/welcome. Use the "Manual submit"
panel, only when there is no Support case to elevate. With a support case,
tell the user to elevate it by hand (System + ID, e.g. IM00234567 or
SR00345678) since that path is not automated.

## Flow

1. Work out the team. Ask with `ask_user` if unclear:
   - **LRE** (Performance Engineering): Product path
     `Application Delivery Management` > `Performance Engineering` >
     `Enterprise Performance Engineering`. Preset: `--team lre`.
   - **QC/ALM**: path not yet recorded. Run once with `--headed`, pass each
     dropdown value with `--product`, and add the path to `PRODUCT_PRESETS`
     in the script and to this list.
   If a product is missing from the dropdowns, add `--show-all`.
2. For LRE/LRP, find the problem's product area in
   `LRE_CPE_REQUIREMENTS.md` (same folder) and follow it: R&D rejects CPEs
   missing its required logs, screenshots (with F12 where listed) and
   pre-checks. It also says whether the case belongs to LRE (10B) or Core
   (10C), so route first. Do not draft the ticket until each required item
   for that area is attached or reported as done; list what is missing.
3. Collect the ticket content. For LRE/LRP, write the Description with the
   headings in `LRE_CPE_TEMPLATE.md` (actual and expected behaviour,
   how-to-reproduce, what was tried, environment, files attached with the
   exact reproduction time, additional information, business impact, direct
   access option), confirm existing cases, CPEs, KBs and docs were checked,
   and set LRE version, Application module and customer in the form's own
   fields. Attachments must be files on disk. Ask for anything essential
   that is missing.
4. Fill and preview. This never submits:

   ```powershell
   python others\ot\quixy_ticket.py --team lre --field "Summary=<text>" --field "Description=<text>" [--attach <path>]
   ```

   Field labels are matched against the form after the product Submit. If one
   fails ("no form field labelled"), re-run with `--headed` to read the real
   labels and correct them. Show the user the logged result and
   `tmp\ot_quixy_preview.png`.
5. **Submit only after the user says go**, re-running the same command with
   `--submit`. Relay the URL and `tmp\ot_quixy_submitted.png`, and any ticket
   number visible in it.

## Routing: is a CPE the right channel?

Per the LRE product manager (Paul Utiu), relayed on OCTIM17O2380001:

- Product question or defect: elevate to R&D as a CPE.
- Enhancement request that needs planned R&D investment: Idea Exchange portal, not a CPE.
- Internal SaaS topic (site or tenant admin, orchestrator and entitlement control):
  not client visible; email Paul Utiu, who involves the right teams.

An enhancement or SaaS-internal request raised as a CPE is rejected. Check this
before step 1.

## Checking and answering existing tickets

Needs the VPN: `Test-NetConnection rdapps.otxlab.net -Port 443` must succeed.
The script only raises tickets; read and reply with a one-off Playwright script
under `tmp/`, reusing `sign_in` and the persistent profile.

- My Work: `#/myWork`, tabs "Assigned to me", "Submitted by me", "Following".
- A ticket opens at `#/viewEntity/<ID>` (e.g. `OCTIM17O2376643`). Wait for
  "Loading entity" to detach, then about 5 seconds, before reading. The text has
  Fields, Comments, Metrics and Phase Changes; screenshots are `img` elements.
- Reply with "Add Comment": it opens "Add Comment / Change Phase" with Phase
  preset to the current one. Leave it unless the ball is back with support,
  where "New" reads as "Back to CPE". Type into the `contenteditable` with
  `keyboard.insert_text`, press Ok, then confirm the text appears under Comments.
- Print with `PYTHONIOENCODING=utf-8`; page text has full-width characters such
  as `＠` that crash the Windows console encoding.
- Support rates "Support Submittal Quality" on the CPE. Answer their questions
  precisely, and explain screenshots they may misread (a "0/100" load generator
  slot list is not 100 images).

## What an accepted LRE CPE looked like

From OCTIM17O2376643 (raised for the SaaS team, accepted by Support):

- Product (SAT) `Enterprise Performance Engineering`, Application modules such as
  `8. Loadtest\8.11 Testing - LT Execution\8.11.2 Docker LG`, Detected In Release
  and Target Release with the patch level (e.g. `LRE 26.3 Patch 2 (Security)`),
  Environment tags `OS/Linux`, Expectation `Hotfix requested`, Severity.
- Support still rated Submittal Quality "below expectations" because the
  description left open the DB type, the exact hotfix level, and whether existing
  cases, CPEs, KBs and release notes were checked. Fill those in before submitting.
- Support triages first and may change Application modules; expect questions,
  and answer them in the ticket with the orchestrator, image and project
  configuration as screenshots.

## Behaviour

- "Access is denied" / "You are not allowed to submit CPE Incidents in this
  workspace" is a permission block: stop, never tick "Override mandatory or
  warned fields", and have someone with rights raise it (Quixy names the
  SaaS/RnD contacts irus@opentext.com and aregev@opentext.com). The form
  also requires Name, Product (SAT), Application modules, Target Release,
  Expectation and Environment tags, which the script does not fill yet.
- The Workspace tab lists workspaces such as "ADM:LoadRunner Enterprise - 17O";
  the script only automates the Product tab.
- Sign-in is Microsoft single sign-on with `OT_USERNAME`, reusing the
  persistent `others/ot/.profile` browser profile. The portal is internal, so
  it may need the corporate network or VPN.
- Fails without submitting, exit code 1, when sign-in does not reach Quixy or
  a named field is not on the form.
