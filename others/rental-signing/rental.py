import argparse
import hashlib
import json
import logging
import re
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path

import docuseal
import forms
from rules import RentalError, address, problems, tenant_name, warnings

logger = logging.getLogger("rental")
KINDS = ("application", "lease")


def digest(*parts):
    total = hashlib.sha256()
    for part in parts:
        total.update(hashlib.sha256(part).digest())
    return total.hexdigest()


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RentalError(f"missing {path}")
    except json.JSONDecodeError as error:
        raise RentalError(f"{path.name} is not valid JSON: {error}")


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def outside_git(folder):
    parents = [folder.resolve(), *folder.resolve().parents]
    if any((parent / ".git").exists() for parent in parents):
        raise RentalError(f"{folder} is inside a git repository: keep rentals out of it, they hold personal data")


def signers(details, kind, boxes, tenant_index=0):
    tenants = details["tenants"]
    if kind == "application":
        return [{"role": "Tenant", "email": tenants[tenant_index]["email"], "order": 0}]
    found = []
    if any(box.role == forms.DETAILS_ROLE for box in boxes):
        found.append({"role": forms.DETAILS_ROLE, "email": details["landlords"][0]["email"], "name": details["landlords"][0]["name"], "order": 0})
    for index, tenant in enumerate(tenants):
        name = tenant_name(tenant)
        found.append({"role": forms.numbered("Tenant", index), "email": tenant["email"], "order": 1, **({"name": name} if name else {})})
    for index, landlord in enumerate(details["landlords"]):
        found.append({"role": forms.numbered("Landlord", index), "email": landlord["email"], "name": landlord["name"], "order": 2})
    return found


def new(options):
    folder = Path(options.folder)
    outside_git(folder)
    target = folder / "details.json"
    if target.exists():
        raise RentalError(f"{target} already exists")
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    target.write_bytes((forms.TEMPLATES / "details.json").read_bytes())
    logger.info("fill in %s", target)


def document_name(options):
    if options.kind == "application" and options.tenant > 1:
        return f"application-{options.tenant}"
    return options.kind


def build(options):
    folder = Path(options.folder)
    outside_git(folder)
    source = folder / "details.json"
    details = read_json(source)
    found = problems(details)
    if found:
        raise RentalError("fix details.json first:\n- " + "\n- ".join(found))
    if not 1 <= options.tenant <= len(details["tenants"]):
        raise RentalError(f"there is no tenant {options.tenant}")
    terms = forms.terms_text(details, folder)
    if options.kind == "lease":
        doc, boxes = forms.build_lease(details, terms)
    else:
        doc, boxes = forms.build_application(details, details["tenants"][options.tenant - 1])
    pdf = doc.tobytes(garbage=4, deflate=True)
    title = f"{'Residential Tenancy Agreement' if options.kind == 'lease' else 'Rental Application'} - {address(details)}"
    plan = {
        "title": title, "details": digest(source.read_bytes(), terms.encode()), "boxes": [asdict(box) for box in boxes],
        "signers": signers(details, options.kind, boxes, options.tenant - 1),
    }
    name = document_name(options)
    (folder / f"{name}.pdf").write_bytes(pdf)
    (folder / f"{name}-preview.pdf").write_bytes(forms.preview(pdf, boxes))
    write_json(folder / f"{name}.plan.json", plan)
    logger.info("%s", folder / f"{name}-preview.pdf")
    for signer in plan["signers"]:
        asked = list(dict.fromkeys(box.name for box in boxes if box.role == signer["role"]))
        logger.info("%d. %s <%s>: %s", signer["order"] + 1, signer["role"], signer["email"], "; ".join(asked))
    if options.kind == "lease":
        for warning in warnings(details, terms, date.today()):
            logger.info("note: %s", warning)
    logger.info("approval code: %s", approval_code(folder, name))


def approval_code(folder, name):
    return digest((folder / f"{name}.pdf").read_bytes(), (folder / f"{name}.plan.json").read_bytes())[:8]


def sent_file(folder):
    path = folder / "sent.json"
    return path, read_json(path) if path.exists() else {}


def sent_id(folder, name):
    _, sent = sent_file(folder)
    if name not in sent:
        raise RentalError(f"the {name} was not sent")
    return sent[name]


def send(options):
    folder, name = Path(options.folder), document_name(options)
    path, sent = sent_file(folder)
    if name in sent:
        raise RentalError(f"the {name} was already sent as submission {sent[name]}: cancel it first to send it again")
    plan = read_json(folder / f"{name}.plan.json")
    details = read_json(folder / "details.json")
    if plan["details"] != digest((folder / "details.json").read_bytes(), forms.terms_text(details, folder).encode()):
        raise RentalError("the details changed after the build: build and review it again")
    if options.approved != approval_code(folder, name):
        raise RentalError("the approval code does not match this build: review the preview again")
    if not options.no_email and docuseal.is_sandbox():
        raise RentalError("the DocuSeal key is a sandbox key, for tests only: nothing was sent. Store a production key, or test with --no-email")
    result = docuseal.send(plan, (folder / f"{name}.pdf").read_bytes(), not options.no_email)
    sent[name] = result["id"]
    write_json(path, sent)
    logger.info("sent as submission %s", result["id"])
    if options.no_email:
        for signer in result["submitters"]:
            logger.info("%s <%s>: %s", signer["role"], signer["email"], docuseal.signing_page(signer))


def status(options):
    folder = Path(options.folder)
    result = docuseal.submission(sent_id(folder, document_name(options)))
    logger.info("%s", result["status"])
    for signer in result["submitters"]:
        steps = [f"{label} {signer[key][:16].replace('T', ' ')} UTC" for label, key in (
            ("emailed", "sent_at"), ("opened", "opened_at"), ("completed", "completed_at"), ("declined", "declined_at"),
        ) if signer.get(key)]
        logger.info("%s <%s>: %s", signer["role"], signer["email"], ", ".join(steps) or "waiting for their turn")


def uploads(result):
    titles = {title for title, _, _ in forms.UPLOADS}
    found = {}
    for signer in result["submitters"]:
        for answer in signer.get("values") or []:
            if answer["field"] not in titles:
                continue
            urls = answer["value"] if isinstance(answer["value"], list) else [answer["value"]]
            for index, url in enumerate(filter(None, urls)):
                ending = re.search(r"\.[A-Za-z0-9]{1,5}$", url)
                stem = answer["field"].lower().replace(" ", "-")
                found[f"{stem}-{index + 1}{ending.group().lower() if ending else ''}"] = url
    return found


def fetch(options):
    folder, name = Path(options.folder), document_name(options)
    result = docuseal.submission(sent_id(folder, name))
    if result["status"] != "completed":
        raise RentalError(f"not everyone has signed yet: {result['status']}")
    target = folder / ("signed" if options.kind == "lease" else f"{name}-received")
    target.mkdir(exist_ok=True)
    files = {f"{name}-{index + 1}.pdf": document["url"] for index, document in enumerate(result["documents"])}
    if result.get("audit_log_url"):
        files[f"{name}-audit-log.pdf"] = result["audit_log_url"]
    files |= uploads(result)
    for filename, url in files.items():
        (target / filename).write_bytes(docuseal.download(url))
        logger.info("%s", target / filename)


def cancel(options):
    folder, name = Path(options.folder), document_name(options)
    docuseal.cancel(sent_id(folder, name))
    path, sent = sent_file(folder)
    logger.info("cancelled submission %s", sent.pop(name))
    write_json(path, sent)


def parse(arguments):
    parser = argparse.ArgumentParser(prog="rental")
    commands = parser.add_subparsers(required=True)
    create = commands.add_parser("new")
    create.add_argument("folder")
    create.set_defaults(run=new)
    for run in (build, send, status, fetch, cancel):
        command = commands.add_parser(run.__name__)
        command.add_argument("kind", choices=KINDS)
        command.add_argument("folder")
        command.add_argument("--tenant", type=int, default=1)
        command.set_defaults(run=run)
        if run is send:
            command.add_argument("--approved", required=True)
            command.add_argument("--no-email", action="store_true")
    return parser.parse_args(arguments)


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    options = parse(sys.argv[1:])
    try:
        options.run(options)
    except RentalError as error:
        logger.error("%s", re.sub(r"\s+$", "", str(error)))
        sys.exit(2)


if __name__ == "__main__":
    main()
