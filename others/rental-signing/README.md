# rental-signing — Ontario leases signed online

Fills Ontario's standard lease from a `details.json`, adds the additional terms, and
sends it through DocuSeal for tenant and landlord to sign. Also sends a rental
application form. Separate from NobleSee: its rules don't apply here.

- `rules.py`: pure rules. Required details, deposit limits, doubtful terms.
- `forms.py`: fills the PDFs and works out the boxes each person fills in.
- `docuseal.py`: the DocuSeal calls.
- `rental.py`: the command line, run through the `rental` launcher.
- `templates/`: blank forms and a blank `details.json`.
- `skills/rental/`: the Claude skill, which explains the workflow.

## Setup (once)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
ln -s ~/ws/ops/others/rental-signing/rental ~/.local/bin/rental
ln -s ~/ws/ops/others/rental-signing/skills/rental ~/.claude/skills/rental
```

The key is `general/docuseal` in OpenBao. Real signing needs a production key, which
needs DocuSeal Pro ($20 a month plus $0.20 per completed document in December 2026).
A sandbox key is free but its signatures are only tests.

Tests: `.venv/bin/python -m pytest -q`. They never call DocuSeal, but
download the standard lease when it is missing.

## Why it is built this way

- **Rentals live in `~/Documents/Rentals`, never here.** They hold names, addresses and
  signatures, and this repository is public. `new` and `build` refuse a
  folder inside a git repository.
- **Unknown means blank.** A `null` choice becomes a box for the landlord, a missing
  tenant name a box for the tenant. Nothing is guessed into a contract.
- **The landlord can have two steps.** Open choices must be settled before the tenant
  signs, and the landlord signs last, so the same person is two DocuSeal roles.
- **The approval code ties sending to the reviewed build.** It is a hash of the PDF and
  the signing plan, and `send` also refuses when the details changed since.
- **`send` checks for a sandbox key first.** The API looks the same for both; only the
  signing page shows the banner. The check creates and archives a blank document.
- **The form's own fields are removed and values drawn in.** The official PDF is an XFA
  form, which signing services and most viewers can't show.
- **The application never asks for a SIN, an ID number or a bank account**, though the
  form has optional places for them. Its credit questions are
  left out too, by the owner's choice. We add a required upload for proof of income
  and an optional one for photo ID, which the tenant may show instead.
- **A room shared with the owner is refused.** It is outside the Residential Tenancies
  Act and needs its own contract, which nobody has written yet.

## Forms

Neither PDF is in git. Copies of both are on mini2:

```bash
scp "mini2:ws/ops/others/rental-signing/templates/*.pdf" templates/
```

- `ontario-standard-lease-2229e.pdf`: form 2229E (2020/12), the "static" PDF from
  [Ontario's forms site](https://forms.mgcs.gov.on.ca/en/dataset/047-2229). When it is
  missing, the tool downloads it once and checks that it is the version its field names
  were written for. Look there now and then for a newer version.
- `rental-application-form-ontario.pdf`: from
  [The Great Renter](https://thegreatrenter.com/forms/rental-application-form-ontario);
  its republishing terms are unchecked. Only the optional application form needs it.
