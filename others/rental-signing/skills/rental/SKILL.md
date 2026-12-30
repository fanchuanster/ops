---
name: rental
description: Prepare an Ontario rental for online signing — fill the standard lease (and the additional terms) from the owner's details, optionally a tenant application form, show it for approval, send it through DocuSeal so tenant and landlord sign, follow who has signed and download the signed copy
argument-hint: "[who, where, dates, rent] | status | fetch"
---

# Rental

Request: $ARGUMENTS

Each rental is a folder `~/Documents/Rentals/<street>-<unit>-<start month>/`.
It holds personal data: never put it, or anything from it, in a git repository.

**Keep it simple but sufficient for both sides.** One email, one link, one PDF, one
signature each. Don't add forms, steps, clauses or questions the law or the owner doesn't
need, and don't repeat in the additional terms what the standard lease already says.

1. The owner gives the details; ask once for what is missing.
2. Build the lease and draft the email. The owner approves both.
3. The tenant sends the documents and signs.
4. The landlord checks the documents, then signs. Both get the signed copy.

## 1. Choose the contract

Ask what is being rented, unless the owner already said:

| `type` | Situation | Contract |
|---|---|---|
| `unit` | whole unit, own kitchen and bathroom | Ontario standard lease; `terms` is `null` or the owner's own file |
| `room` | room, shared only with other tenants | standard lease + `room-additional-terms.md` (one page, covered by the lease signature) |
| `room-with-owner` | kitchen or bathroom shared with the owner, or their spouse, child or parent, who lives there | none yet: say so and stop |

The facts decide, not the choice. Outside Ontario, stop: these forms don't apply.

No application form by default. Draft one email for the landlord to send the tenant,
asking for the documents and giving the lease signing link:

> 1. Please reply with your 2 or 3 most recent pay stubs, or bank statements showing your
>    pay; your photo ID, as a scan or on a quick video call; and your current landlord's
>    name and phone number. You can cover your SIN, bank account number, ID number, and any
>    spending on the statements.
> 2. Please read the lease and sign on page 7: [signing link]
>    The last page has a few house rules for the room.
>
> I'll review your documents and then sign. The lease is final once we have both signed.

Don't mention tenant's insurance in this email, even when the lease requires it.

**Sign every rental email and message "David", never "Wen".** That is the name the user goes
by with tenants, applicants and landlords. The lease itself still carries legal names.

The landlord signs last, only after checking the documents, and takes no deposit and hands
over no keys before that.

Use the application form only when the owner asks, for example to compare several
applicants. It then goes out before the lease.

### Background check

Finish it before the landlord signs: once both sides have signed, a poor check generally
won't undo it. Ask every applicant for the same things.

- **Income:** 2 or 3 pay stubs, or bank
  statements showing the pay, or a job letter, with the SIN and bank numbers covered.
- **Credit:** the owner doesn't check it. Don't ask about it.
- **ID:** matched to the name, in person, on a video call or from an optional upload with
  the ID number covered. Never make the scan a condition. Note "seen, date" and delete it.
- **Rental history:** the landlord calls the current and previous landlords. Keep this
  step: in Ontario income shouldn't be judged on its own. No rental history is not a
  reason to refuse.

With the application form, both documents have an upload box, and
`rental fetch application <folder>` saves the form and the uploads to
`application-received/`. The landlord decides, not you: don't score, rank or recommend an
applicant. Remind the owner to delete these files here and in DocuSeal once they are no
longer needed.

## 2. Collect the details

```bash
rental new ~/Documents/Rentals/<name>      # writes a blank details.json
```

- **Fill in what the owner gave you. Leave everything else `null`**: an open choice
  goes to the landlord to answer, and a missing tenant name to the tenant. Don't guess.
- Must be given: landlord's legal name and email, tenant's email, street address with
  postal code, start date, rent and how it is paid.
- **The owner gives the information first; then prompt for what is missing.** Compare it
  with the list below and ask for all the gaps in one short numbered message, never one
  at a time. Don't ask again for anything already given. State the defaults you will use
  so they can be corrected. If the owner doesn't know an answer, leave it `null`.

  1. Whole unit or room; for a room, does the owner or their close family live there and
     share the kitchen or bathroom?
  2. Landlord: full legal name, email
  3. Tenant: full legal name, email, phone
  4. Address with postal code, and the room or unit; condo or not
  5. Start date, and end date or month to month
  6. Monthly rent, due day, how it is paid (e-transfer address)
  7. Deposit: how much, for last month's rent or keys
  8. Included: electricity, heat, water, gas, internet, laundry
  9. Parking: none, or how many and the price
  10. Smoking rules

  Defaults: due on the first, no parking, notices to the rental address, and those below.
- The owner's defaults are already in the blank file: air conditioning included (always),
  no extra storage, no tenant's insurance required, notices by email. Keep them unless told otherwise.
- `end: null` means month to month. `notice_address: null` means the rental address.
- `smoking` is `null`, `"none"` or the rules as text.
- `application_retention_days`: only a number the landlord chose.
- Check that a year makes sense: a start in the past is usually a slip.

Say these when they apply:

- The only deposits allowed are last month's rent (`rent_deposit`, at most one month)
  and keys (`key_deposit`, at most their replacement cost). Money "to secure the
  contract" or for damage must be recorded as last month's rent, or not taken.
- An end date does not make the tenant leave: the lease continues month to month.
- Email is agreed for notices, but only where the Landlord and Tenant Board's rules allow
  it, and the lease still needs a postal address for the landlord.
- Notices sent to the rental address are missed if the landlord never checks its mail.

This is general information, not legal advice.

## 3. Build and show the lease

```bash
rental build lease <folder>                # or: rental build application <folder> [--tenant 2]
```

Open `lease.pdf` for the owner. Look at the pages yourself first. List who signs in which order, what is left blank, every
`note:` line, and anything you assumed.

There is one PDF, `lease.pdf`: the owner reviews the same file the tenant signs. Never make
a separate preview copy. If anything changes after the review,
send the new `lease.pdf` for review again before signing.

Order: the landlord answers open choices, then the tenants sign, then the landlord signs.

## 4. Send, only after a clear yes

Name the people and email addresses it goes to, and get a yes for this exact build.

```bash
rental send lease <folder> --approved <code printed by build>
```

- Any change to the details needs a new build and a new yes.
- "sandbox key" means nothing was sent. A production key needs DocuSeal Pro. Without
  it, the owner uploads `lease.pdf` at docuseal.com and places the signature and
  date boxes on page 7, on the free plan (10 emails a month).
- `--no-email` prints the signing links instead. In the sandbox use it only with
  made-up people: a sandbox signature is not a real one.
- Never fill in, sign or complete a step for a real landlord or tenant.

## 5. Follow up

```bash
rental status lease <folder>               # who was emailed, opened, signed
rental fetch  lease <folder>               # signed PDF and audit log, once everyone signed
rental cancel lease <folder>               # withdraw it; ask first
```

After `fetch`, remind the owner that the tenant must have a copy within 21 days of
signing, and to check the tenant's name against their ID if the tenant typed it.
