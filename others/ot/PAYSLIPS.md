# Payslips — what is known

Automated by `fetch_payslips.py` (skill `payslips`).

- Canada payroll is **ADP Global Payroll** at
  `https://portal.people.adp.com/oneux/ui/#/pay`. Central's "View my pay
  statement" page lists a different portal per country (Immedis, ADP,
  SuccessFactors and others); the Canadian link leads here, via the
  SuccessFactors menu entry "Pay Statements and Tax Slips". Payslips are not
  emailed: the portal is the only source.
- Sign-in is single sign-on, shared with Central through `others\ot\.profile`,
  so the portal opens straight on the Pay page. When the session has lapsed
  the script signs in with `OT_USERNAME`; `--headed` shows the browser if
  that needs a person.
- The Pay page lists every pay date as a list item (`Nov 30, 2026`) with the
  amounts masked until "Show" is clicked; the PDF is unmasked regardless.
- Download path per pay date: click its list item, "View statement", "View
  current statement", then the "Download PDF" button of the inline viewer,
  and "Back" to return to the list.
- Pay is semi-monthly, so a pay date falls around the 15th and the end of the
  month. The statement is a text PDF, so it reads with PyMuPDF.
