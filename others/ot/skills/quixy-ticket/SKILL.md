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
2. Collect the ticket content (summary, description, environment/version,
   steps, impact, attachments such as logs or screenshots). Attachments must
   be files on disk. Ask for anything essential that is missing.
3. Fill and preview. This never submits:

   ```powershell
   python others\ot\quixy_ticket.py --team lre --field "Summary=<text>" --field "Description=<text>" [--attach <path>]
   ```

   Field labels are matched against the form after the product Submit. If one
   fails ("no form field labelled"), re-run with `--headed` to read the real
   labels and correct them. Show the user the logged result and
   `tmp\ot_quixy_preview.png`.
4. **Submit only after the user says go**, re-running the same command with
   `--submit`. Relay the URL and `tmp\ot_quixy_submitted.png`, and any ticket
   number visible in it.

## Behaviour

- Sign-in is Microsoft single sign-on with `OT_USERNAME`, reusing the
  persistent `others/ot/.profile` browser profile. The portal is internal, so
  it may need the corporate network or VPN.
- Fails without submitting, exit code 1, when sign-in does not reach Quixy or
  a named field is not on the form.
