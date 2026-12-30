import json
import os
import pty
import select
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import bao_env

AWKWARD = 'a$HOME "b" \\c #d'


def fetch_from(entries):
    return lambda path: entries.get(path, {})


@pytest.mark.parametrize("raw, value", [
    ("plain", "plain"),
    ("plain # note", "plain"),
    ("has#hash", "has#hash"),
    ("'a$b #c'", "a$b #c"),
    ('"a \\"b\\" \\$c"', 'a "b" $c'),
    ("", ""),
    ("abc==", "abc=="),
])
def test_reads_each_way_a_value_is_written(raw, value):
    assert bao_env.read_value(raw) == value


def test_plain_values_and_references_are_resolved():
    template = "# site\nURL=https://example.com\nA=bao:general/x#B\n"
    assert bao_env.resolve(template, fetch_from({"general/x": {"B": AWKWARD}})) == {"URL": "https://example.com", "A": AWKWARD}


def test_missing_entries_are_named():
    with pytest.raises(bao_env.SecretError, match="general/x#A, tax/y#B"):
        bao_env.resolve("A=bao:general/x#A\nB=bao:tax/y#B\n", fetch_from({}))


def test_a_malformed_reference_is_refused():
    with pytest.raises(bao_env.SecretError, match="A must look like"):
        bao_env.resolve("A=bao:general#A\n", fetch_from({}))


def test_a_name_used_twice_is_refused():
    with pytest.raises(bao_env.SecretError, match="more than once.*A"):
        bao_env.resolve("A=1\nA=2\n", fetch_from({}))


def test_differences_name_variables_without_values():
    found = bao_env.differences({"A": "new", "B": "same", "C": "1"}, {"A": "old", "B": "same", "D": "2"})
    assert found == ["A: different", "C: only in the template", "D: only in .env"]


def test_where_used_lists_every_template(tmp_path):
    for folder, text in {
        "kj": "KEY=bao:general/gemini#GEMINI_API_KEY\n",
        "agent": "OTHER=bao:general/gemini#GEMINI_API_KEY\n",
        "tax": "X=bao:general/gemini-pro#GEMINI_API_KEY\n",
        "kj/node_modules/a": "KEY=bao:general/gemini#GEMINI_API_KEY\n",
    }.items():
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / ".env.template").write_text(text)
    found = subprocess.run([HERE / "where-used.sh", "general/gemini"], env={**os.environ, "WS_ROOT": str(tmp_path)}, capture_output=True, text=True)
    assert found.stdout.splitlines() == ["agent/.env.template: OTHER", "kj/.env.template: KEY"]


def docker_context():
    if not shutil.which("docker"):
        return None
    name = subprocess.run(["docker", "context", "show"], capture_output=True, text=True).stdout.strip()
    if name == "mini2" or subprocess.run(["docker", "--context", name, "info"], capture_output=True).returncode != 0:
        return None
    return name


class Server:
    def __init__(self, context, container, folder):
        self.folder = folder
        self.env = {
            **os.environ,
            "DOCKER_CONTEXT_NAME": context,
            "BAO_CONTAINER": container,
            "BAO_TOKEN_FILE": str(folder / "token"),
        }
        self.env.pop("BAO_TOKEN", None)

    def run(self, script, *arguments, token=None):
        env = {**self.env, **({"BAO_TOKEN": token} if token else {})}
        return subprocess.run([HERE / script, *map(str, arguments)], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)

    def bao(self, *arguments, token="root", stdin=""):
        command = ["docker", "--context", self.env["DOCKER_CONTEXT_NAME"], "exec", "-i", "-e", "BAO_TOKEN", self.env["BAO_CONTAINER"], "bao", *arguments]
        return subprocess.run(command, env={**self.env, "BAO_TOKEN": token}, input=stdin, capture_output=True, text=True)

    def in_terminal(self, script, answers, *arguments):
        pid, terminal = pty.fork()
        if pid == 0:
            os.execve(HERE / script, [script, *arguments], self.env)
        output, seen, waiting, deadline = b"", 0, list(answers), time.time() + 60
        while time.time() < deadline:
            if select.select([terminal], [], [], 1)[0]:
                try:
                    chunk = os.read(terminal, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                output += chunk
            if waiting and output[seen:].endswith(b": "):
                seen = len(output)
                time.sleep(0.3)
                os.write(terminal, waiting.pop(0).encode() + b"\n")
        return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), output.decode()

    def project_token(self, project):
        role = self.bao("read", "-field=role_id", f"auth/approle/role/{project}/role-id").stdout
        secret = self.bao("write", "-f", "-field=secret_id", f"auth/approle/role/{project}/secret-id").stdout
        return self.bao("write", "-field=token", "auth/approle/login", f"role_id={role}", f"secret_id={secret}").stdout


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    context = docker_context()
    if not context:
        pytest.skip("needs a local Docker, never mini2")
    container = f"openbao-test-{os.getpid()}"
    subprocess.run([
        "docker", "--context", context, "run", "-d", "--rm", "--name", container,
        "-e", "BAO_DEV_ROOT_TOKEN_ID=root", "-e", "BAO_ADDR=http://127.0.0.1:8200",
        "openbao/openbao:2.7.4", "server", "-dev",
    ], check=True, capture_output=True)
    try:
        running = Server(context, container, tmp_path_factory.mktemp("openbao"))
        for _ in range(30):
            if running.bao("token", "lookup").returncode == 0:
                break
            time.sleep(1)
        code, output = running.in_terminal("create-owner.sh", ["root", "owner password", "owner password"])
        assert code == 0, output
        code, output = running.in_terminal("login.sh", ["owner password"])
        assert code == 0, output
        yield running
    finally:
        subprocess.run(["docker", "--context", context, "stop", container], capture_output=True)


def test_login_keeps_a_private_token_that_manages_credentials(server):
    token_file = server.folder / "token"
    assert stat.S_IMODE(token_file.stat().st_mode) == 0o600
    token = token_file.read_text()
    assert json.loads(server.bao("token", "lookup", "-format=json", token=token).stdout)["data"]["ttl"] > 49 * 24 * 3600
    assert server.bao("kv", "put", "-mount=kv", "general/login-test", "-", token=token, stdin='{"A": "1"}').returncode == 0
    assert server.bao("kv", "get", "-mount=kv", "-field=A", "general/login-test", token=token).stdout == "1"


def test_a_wrong_password_keeps_the_old_token(server):
    before = (server.folder / "token").read_text()
    code, _ = server.in_terminal("login.sh", ["wrong"])
    assert code == 1
    assert (server.folder / "token").read_text() == before


def test_a_project_reads_general_and_its_own_section_only(server):
    for section in ("general", "tax", "noblesee"):
        server.bao("kv", "put", "-mount=kv", f"{section}/entry", "-", stdin='{"A": "1"}')
    assert server.run("add-project.sh", "tax", token="root").returncode == 0
    token = server.project_token("tax")

    def reads(path):
        return server.bao("kv", "get", "-mount=kv", "-field=A", path, token=token)

    def writes(path):
        return server.bao("kv", "put", "-mount=kv", path, "-", token=token, stdin='{"A": "2"}')

    assert (reads("general/entry").stdout, reads("tax/entry").stdout) == ("1", "1")
    assert "permission denied" in reads("noblesee/entry").stderr
    assert "permission denied" in writes("general/entry").stderr
    assert "permission denied" in writes("tax/entry").stderr


@pytest.mark.parametrize("name", ["general", "owner", "vault-backup"])
def test_reserved_names_cannot_be_projects(server, name):
    before = server.bao("policy", "read", name).stdout
    assert server.run("add-project.sh", name, token="root").returncode == 1
    assert server.bao("policy", "read", name).stdout == before


def test_put_keeps_other_fields_and_awkward_values(server, tmp_path):
    source = tmp_path / "old.env"
    source.write_text(f"FIRST=1\nQUOTED=\"two words\"\nOLD_NAME='{AWKWARD}'\n")
    assert server.run("put-secret.sh", "general/put", source, "FIRST").returncode == 0
    result = server.run("put-secret.sh", "general/put", source, "QUOTED", "RENAMED=OLD_NAME")
    assert result.returncode == 0, result.stderr
    assert AWKWARD not in result.stdout
    stored = json.loads(server.bao("kv", "get", "-mount=kv", "-format=json", "general/put").stdout)["data"]["data"]
    assert stored == {"FIRST": "1", "QUOTED": "two words", "RENAMED": AWKWARD}


def test_put_changes_a_value_only_when_told(server, tmp_path):
    source = tmp_path / "old.env"
    source.write_text("KEY=one\n")
    server.run("put-secret.sh", "general/replace", source, "KEY")
    source.write_text("KEY=two\n")
    refused = server.run("put-secret.sh", "general/replace", source, "KEY")
    assert refused.returncode == 1 and "--replace" in refused.stderr
    assert server.run("put-secret.sh", "--replace", "general/replace", source, "KEY").returncode == 0
    assert server.bao("kv", "get", "-mount=kv", "-field=KEY", "general/replace").stdout == "two"


def test_put_takes_a_typed_value(server):
    code, output = server.in_terminal("put-secret.sh", ["typed-secret"], "general/typed", "-", "KEY")
    assert code == 0 and "typed-secret" not in output
    assert server.bao("kv", "get", "-mount=kv", "-field=KEY", "general/typed").stdout == "typed-secret"


def test_a_command_gets_the_values_and_no_file_is_written(server, tmp_path):
    server.bao("kv", "put", "-mount=kv", "general/start", "-", stdin=json.dumps({"KEY": AWKWARD}))
    (tmp_path / ".env.template").write_text("URL=https://example.com\nKEY=bao:general/start#KEY\n")
    show = "import json, os; print(json.dumps([os.environ.get(name) for name in ('URL', 'KEY', 'BAO_TOKEN')]))"
    result = server.run("with-env.sh", tmp_path, sys.executable, "-c", show, token="root")
    assert json.loads(result.stdout) == ["https://example.com", AWKWARD, None]
    assert [path.name for path in tmp_path.iterdir()] == [".env.template"]


def test_the_exit_code_of_the_command_is_kept(server, tmp_path):
    (tmp_path / ".env.template").write_text("A=1\n")
    assert server.run("with-env.sh", tmp_path, "sh", "-c", "exit 7").returncode == 7


def test_a_missing_entry_stops_the_command_from_starting(server, tmp_path):
    (tmp_path / ".env.template").write_text("KEY=bao:general/absent#KEY\n")
    result = server.run("with-env.sh", tmp_path, "touch", tmp_path / "started")
    assert result.returncode == 1 and "general/absent#KEY" in result.stderr
    assert not (tmp_path / "started").exists()


def test_check_names_what_differs_without_values(server, tmp_path):
    server.bao("kv", "put", "-mount=kv", "general/check", "-", stdin='{"KEY": "new-value"}')
    (tmp_path / ".env.template").write_text("KEY=bao:general/check#KEY\n")
    (tmp_path / ".env").write_text("KEY=old-value\n")
    different = server.run("check-env.sh", tmp_path)
    assert different.returncode == 1 and different.stderr == "KEY: different\n"
    (tmp_path / ".env").write_text("KEY=new-value\n")
    assert server.run("check-env.sh", tmp_path).stdout == "no differences\n"


def test_signing_out_cancels_the_token_and_removes_the_file(server, tmp_path):
    token_file = tmp_path / "token"
    server.in_terminal("login.sh", ["owner password"])
    (server.folder / "token").rename(token_file)
    token = token_file.read_text()
    env = {**server.env, "BAO_TOKEN_FILE": str(token_file)}
    unreachable = subprocess.run([HERE / "logout.sh"], env={**env, "BAO_CONTAINER": "absent"}, capture_output=True, text=True)
    assert unreachable.returncode == 1 and token_file.exists()
    assert subprocess.run([HERE / "logout.sh"], env=env, capture_output=True, text=True).stdout == "signed out\n"
    assert not token_file.exists()
    assert server.bao("token", "lookup", token=token).returncode != 0
    token_file.write_text(token)
    assert subprocess.run([HERE / "logout.sh"], env=env, capture_output=True, text=True).returncode == 0
    assert not token_file.exists()


def test_setup_adds_every_project_and_signs_in(server):
    code, output = server.in_terminal("setup-projects.sh", ["root", "owner password"])
    assert code == 0, output
    assert "owner password" not in output
    roles = server.bao("list", "auth/approle/role").stdout.split()
    assert {"noblesee", "kj", "tax", "agent-vault", "uberx"} <= set(roles)
    assert "signed in as owner for 50 days" in output


def test_setup_with_a_wrong_token_changes_nothing(server):
    before = server.bao("list", "auth/approle/role").stdout
    code, output = server.in_terminal("setup-projects.sh", ["wrong"])
    assert code == 1 and "nothing was changed" in output
    assert server.bao("list", "auth/approle/role").stdout == before
