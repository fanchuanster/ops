---
name: payslips
description: Fetch the latest OpenText payslips from UKG One View (Immedis) and summarise the last pay against the one before
argument-hint: "[how many recent payslips]"
---

# Payslips Skill

Downloads recent payslips through `others/ot/fetch_payslips.py`. Request: $ARGUMENTS

## Flow

1. Run, with `--count` only if the user asked for more than the last two:

   ```powershell
   python others\ot\fetch_payslips.py [--count <n>]
   ```

   It logs one line per payslip, newest first: its pay date and the PDF path
   under `others\ot\.payslips\`.
2. **Read the PDFs yourself.** Summarise the newest: pay date and period,
   gross pay with its earnings lines, each deduction (income tax, CPP, EI,
   benefits, pension or RRSP, other), net pay, and year-to-date gross, tax
   and net where shown.
3. Compare it with the previous payslip and call out every line that changed,
   with both amounts and the difference. Explain likely causes plainly: CPP
   or EI stopping once the annual maximum is reached, a bonus or retro pay, a
   benefits change. Say when a cause is a guess.

## Behaviour

- Payslips are kept in `others\ot\.payslips\` (gitignored) as
  `payslip_<yyyymmdd>.pdf`. One already there is not downloaded again.
- Fails with exit code 1 when sign-in does not reach the portal, the payslips
  page has no download control, or a click delivers no file. It then saves
  `tmp\ot_payslips_page.png` and `tmp\ot_payslips_page.txt`. Read both and
  fix the selectors in `fetch_payslips.py`, recording what you learn in
  `others\ot\PAYSLIPS.md`.
- Sign-in is single sign-on with `OT_USERNAME`, in the shared
  `others\ot\.profile`. `--headed` shows the browser if sign-in needs a person.
- Payslips are personal financial data: relay figures in the conversation and
  never copy a payslip or its figures into a commit, an artifact or a doc
  unless the user asks.
- `python -m pytest others\ot` runs the pay-date tests.
