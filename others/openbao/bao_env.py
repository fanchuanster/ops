import argparse
import getpass
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger("bao_env")

NAME = r"[A-Za-z_][A-Za-z0-9_]*"
ASSIGNMENT = re.compile(rf"\s*(?:export\s+)?({NAME})\s*=(.*)")
REFERENCE = re.compile(rf"bao:([a-z0-9-]+(?:/[a-z0-9-]+)+)#({NAME})")
ENTRY = re.compile(r"[a-z0-9-]+(?:/[a-z0-9-]+)+")
SKIPPED_FOLDERS = {".git", ".next", ".open-next", ".terraform", ".venv", "node_modules", "tmp", "venv"}


class SecretError(Exception):
    pass


def read_value(raw):
    text = raw.strip()
    if text.startswith("'"):
        return text[1:].partition("'")[0]
    if text.startswith('"'):
        quoted = re.match(r'"((?:\\.|[^"\\])*)"', text)
        return re.sub(r'\\(["\\$`])', r"\1", quoted.group(1)) if quoted else text
    return re.split(r"\s+#", text, maxsplit=1)[0]


def assignments(text):
    found = {}
    for line in text.splitlines():
        match = ASSIGNMENT.match(line)
        if match:
            found[match.group(1)] = match.group(2)
    return found


def read_env(text):
    return {name: read_value(raw) for name, raw in assignments(text).items()}


def references(template):
    found = {}
    for name, raw in assignments(template).items():
        value = read_value(raw)
        if not value.startswith("bao:"):
            continue
        match = REFERENCE.fullmatch(value)
        if not match:
            raise SecretError(f"{name} must look like bao:section/entry#FIELD")
        found[name] = match.groups()
    return found


def repeated_names(text):
    names = [match.group(1) for match in map(ASSIGNMENT.match, text.splitlines()) if match]
    return sorted({name for name in names if names.count(name) > 1})


def resolve(template, fetch):
    repeated = repeated_names(template)
    if repeated:
        raise SecretError(f"named more than once in the template: {', '.join(repeated)}")
    wanted = references(template)
    entries = {path: fetch(path) for path in sorted({path for path, _ in wanted.values()})}
    missing = [f"{path}#{field}" for path, field in wanted.values() if field not in entries[path]]
    if missing:
        raise SecretError(f"not in OpenBao: {', '.join(missing)}")
    return {**read_env(template), **{name: entries[path][field] for name, (path, field) in wanted.items()}}


def differences(fresh, old):
    return (
        [f"{name}: different" for name in fresh if name in old and fresh[name] != old[name]]
        + [f"{name}: only in the template" for name in fresh if name not in old]
        + [f"{name}: only in .env" for name in old if name not in fresh]
    )


def token():
    if os.environ.get("BAO_TOKEN"):
        return os.environ["BAO_TOKEN"]
    token_file = Path(os.environ.get("BAO_TOKEN_FILE") or Path.home() / ".vault-token")
    if not token_file.exists():
        raise SecretError("not signed in: run login.sh")
    return token_file.read_text().strip()


def bao(*args, stdin=""):
    command = [
        "docker", "--context", os.environ.get("DOCKER_CONTEXT_NAME", "mini2"),
        "exec", "-i", "-e", "BAO_TOKEN", os.environ.get("BAO_CONTAINER", "openbao-openbao-1"), "bao", *args,
    ]
    return subprocess.run(command, input=stdin, capture_output=True, text=True, env={**os.environ, "BAO_TOKEN": token()})


def explain(path, result):
    if "permission denied" in result.stderr or "invalid token" in result.stderr:
        return SecretError(f"OpenBao refused {path}: run login.sh, or this login has no access to it")
    return SecretError(f"OpenBao did not answer for {path}: is it running and reachable?")


def read_entry(path):
    result = bao("kv", "get", "-mount=kv", "-format=json", path)
    if result.returncode != 0 and "No value found" in result.stderr:
        return {}, 0
    if result.returncode != 0 and not result.stdout.strip():
        raise explain(path, result)
    content = json.loads(result.stdout)["data"]
    return content.get("data") or {}, content["metadata"]["version"]


def write_entry(path, data, version):
    result = bao("kv", "put", "-mount=kv", f"-cas={version}", path, "-", stdin=json.dumps(data))
    if "check-and-set" in result.stderr:
        raise SecretError(f"{path} was changed by someone else meanwhile; run it again")
    if result.returncode != 0:
        raise explain(path, result)


def values_to_store(source, pairs):
    if source == "-":
        return {field: getpass.getpass(f"{field}: ") for field, _ in pairs}
    known = read_env(Path(source).read_text())
    absent = [name for _, name in pairs if name not in known]
    if absent:
        raise SecretError(f"not in {source}: {', '.join(absent)}")
    return {field: known[name] for field, name in pairs}


def put(options):
    if not ENTRY.fullmatch(options.entry):
        raise SecretError("name the entry as section/entry, such as general/resend")
    pairs = [(field, name or field) for field, _, name in (text.partition("=") for text in options.names)]
    fresh = values_to_store(options.source, pairs)
    empty = [field for field, value in fresh.items() if not value]
    if empty:
        raise SecretError(f"empty: {', '.join(empty)}")
    stored, version = read_entry(options.entry)
    changed = [field for field, value in fresh.items() if stored.get(field, value) != value]
    if changed and not options.replace:
        raise SecretError(f"{options.entry} already holds another value for {', '.join(changed)}; add --replace to change it")
    if any(field not in stored for field in fresh) or changed:
        write_entry(options.entry, {**stored, **fresh}, version)
    read_back, _ = read_entry(options.entry)
    if read_back != {**stored, **fresh}:
        raise SecretError(f"{options.entry} does not read back as it was written")
    for field in fresh:
        logger.info("%s#%s stored and read back", options.entry, field)


def folder_values(folder):
    return resolve((Path(folder) / ".env.template").read_text(), lambda path: read_entry(path)[0])


def check(options):
    current = Path(options.folder) / ".env"
    found = differences(folder_values(options.folder), read_env(current.read_text()))
    if found:
        raise SecretError("\n".join(found))
    logger.info("no differences")


def run_with_values(options):
    values = folder_values(options.folder)
    inherited = {name: value for name, value in os.environ.items() if name != "BAO_TOKEN"}
    os.execvpe(options.command[0], options.command, {**inherited, **values})


def templates(root):
    for folder, folders, files in os.walk(root):
        folders[:] = sorted(name for name in folders if name not in SKIPPED_FOLDERS)
        if ".env.template" in files:
            yield Path(folder) / ".env.template"


def where_used(options):
    path, _, field = options.entry.partition("#")
    root = Path(os.environ.get("WS_ROOT") or Path.home() / "ws")
    uses = [
        f"{template.relative_to(root)}: {name}"
        for template in templates(root)
        for name, reference in references(template.read_text()).items()
        if reference[0] == path and field in ("", reference[1])
    ]
    for use in uses or [f"no template under {root} names {options.entry}"]:
        logger.info(use)


def parse(arguments):
    parser = argparse.ArgumentParser(prog="bao_env.py")
    commands = parser.add_subparsers(required=True)
    store = commands.add_parser("put", prog="put-secret.sh", description="Copy variables from an env file into an OpenBao entry.")
    store.add_argument("--replace", action="store_true", help="change a value the entry already holds")
    store.add_argument("entry", help="such as general/resend")
    store.add_argument("source", help="an env file, or - to type each value")
    store.add_argument("names", nargs="+", metavar="FIELD[=NAME_IN_FILE]")
    store.set_defaults(run=put)
    start = commands.add_parser("run", prog="with-env.sh", description="Run a command with the values a folder's .env.template names. Nothing is written to disk.")
    start.add_argument("folder")
    start.add_argument("command", nargs=argparse.REMAINDER)
    start.set_defaults(run=run_with_values)
    compare = commands.add_parser("check", prog="check-env.sh", description="List the names that differ between a folder's .env.template and its old .env.")
    compare.add_argument("folder")
    compare.set_defaults(run=check)
    where = commands.add_parser("where", prog="where-used.sh", description="List the templates that name an entry.")
    where.add_argument("entry", help="such as general/resend or general/resend#RESEND_API_KEY")
    where.set_defaults(run=where_used)
    options = parser.parse_args(arguments)
    if getattr(options, "command", None) == []:
        parser.error("name the command to run after the folder")
    return options


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    options = parse(sys.argv[1:])
    try:
        options.run(options)
    except (SecretError, OSError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
