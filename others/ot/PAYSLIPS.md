# Payslips — what is known

Automated by `fetch_payslips.py` (skill `payslips`).

- Payroll is **UKG One View**, formerly Immedis, at `portal.immedis.com`
  (it may redirect to `oneview.ukg.com`). Payslips are not emailed: the
  portal is the only source.
- Sign-in accepts the work email over single sign-on, or a personal email
  with its own password. The automation uses the work email (`OT_USERNAME`)
  so no password is stored.
- **Not yet verified against the live portal.** The selectors were written
  before anyone ran the script: a "Payslips" link or button, then download
  buttons or links, each dated by the nearest enclosing text. The pay date
  is taken as the latest date in that text, and `dd/mm/yyyy` is assumed for
  slash dates (Immedis is Irish). On a first failure, the diagnostics in
  `tmp/` show the real page. Replace this paragraph with what they show.
