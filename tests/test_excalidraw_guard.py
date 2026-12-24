"""The whiteboard has no login: whatever starts it, another website open in the browser and another account of the computer get nothing, and
without the guard it does not start."""
import json
import signal
import socket
import subprocess

import pytest
from excalidrawfakes import LINUX, OTHER, ROOT, aside, believed, node, serving  # noqa: F401 (aside is a fixture)


def ask(port: int, text: str = "GET /api/elements HTTP/1.1", *, family=socket.AF_INET, to: str = "127.0.0.1", source=("", 0), **headers) -> bytes:
    """The first line of the answer; b"" when the connection is cut."""
    lines = [text, *(f"{k.replace('_', '-')}: {v}" for k, v in {"Host": f"127.0.0.1:{port}", **headers}.items()), "", ""]
    with socket.socket(family) as s:
        s.settimeout(5)
        if source[0]:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(source)
        s.connect((to, port))
        try:
            s.sendall("\r\n".join(lines).encode())
            return s.recv(200).split(b"\r\n")[0]
        except ConnectionError:
            return b""


def upgrade(port: int, origin: str) -> bytes:
    return ask(port, "GET / HTTP/1.1", Origin=origin, Connection="Upgrade", Upgrade="websocket", Sec_WebSocket_Version=13,
               Sec_WebSocket_Key="dGhlIHNhbXBsZSBub25jZQ==")


@pytest.mark.parametrize("which", ["a stand-in server", "the real board"])
def test_the_board_serves_itself_and_refuses_every_other_site(aside, which):
    import excalidraw_port as answers
    program = aside[which == "the real board"]
    if not program:
        pytest.skip("the locked npm folder is not installed on this machine")
    with serving(program) as (port, _server):
        assert answers.health(port), "the board did not answer"
        own = f"http://127.0.0.1:{port}"
        assert answers.code(port) == 200 and answers.code(port, {"Origin": own}) == 200
        assert upgrade(port, own).split()[1] == b"101"
        assert answers.code(port, {"Origin": OTHER}) == 403 and not answers.unguarded(port)
        assert answers.code(port, {"Host": f"other.example:{port}"}) == 403  # a name that was made to point at 127.0.0.1
        assert upgrade(port, OTHER) == b""


@LINUX
def test_another_account_of_this_computer_gets_no_answer_and_changes_nothing(aside, tmp_path):
    import excalidraw_port as answers
    with serving(aside[0], account="own + 1") as (port, _server):
        assert answers.code(port) == 0 and ask(port, "DELETE /api/elements/clear HTTP/1.1") == b""
        assert upgrade(port, f"http://127.0.0.1:{port}") == b""
    assert not (tmp_path / "seen").exists()


@LINUX
def test_the_port_number_of_an_open_connection_of_the_owner_helps_nobody(aside):
    """Everybody can read which ports the owner's browser uses. From 127.0.0.2 the same number is free, and its row in the table is the owner's."""
    with serving(aside[0]) as (port, _server), socket.create_connection(("127.0.0.1", port), timeout=5) as open_one:
        assert ask(port, source=("127.0.0.2", open_one.getsockname()[1])) == b""
        assert ask(port).endswith(b"200 OK")


@LINUX
def test_a_program_that_reaches_the_board_through_an_ipv6_socket_is_served(aside):
    """Java opens such sockets for IPv4 addresses too; the kernel lists them in another table."""
    try:
        socket.socket(socket.AF_INET6).close()
    except OSError:
        pytest.skip("no IPv6 here")
    with serving(aside[0]) as (port, _server):
        assert ask(port, family=socket.AF_INET6, to="::ffff:127.0.0.1").endswith(b"200 OK")
    with serving(aside[0], account="own + 1") as (port, _server):
        assert ask(port, family=socket.AF_INET6, to="::ffff:127.0.0.1") == b""


@LINUX
def test_a_request_whose_sender_has_gone_counts_for_nobody_also_when_the_board_runs_as_root(aside, tmp_path):
    """The kernel shows a closed socket as one of account 0, which is root's."""
    with serving(aside[0], account="0") as (port, server):
        server.send_signal(signal.SIGSTOP)
        with socket.create_connection(("127.0.0.1", port), timeout=5) as gone:
            gone.sendall(f"DELETE /api/elements/clear HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
        server.send_signal(signal.SIGCONT)
        assert [ask(port) for _ in range(5)] == [b""] * 5  # taken in order, one turn of the server each: the first one is through by then
    assert not (tmp_path / "seen").exists()


@LINUX
@pytest.mark.parametrize("account, said", [("own", "mcp-excalidraw-canvas"), ("own + 1", "no board of this account")])
def test_a_command_or_server_that_is_open_for_days_talks_only_to_a_board_of_its_own_account(aside, tmp_path, account, said):
    """The board may stop meanwhile, and another account takes the port."""
    import excalidraw_run as board
    with serving(aside[0]) as (port, _server):
        environ = board.env(port, tmp_path / "data")
        believed(environ, tmp_path, account)
        script = f"fetch('http://127.0.0.1:{port}/health').then((r) => r.text()).then(console.log, (e) => console.log(e.message))"
        assert said in subprocess.run([node(), "-e", script], env=environ, capture_output=True, text=True, timeout=30).stdout


def test_the_program_is_locked_at_one_version_with_the_server_library_that_has_no_known_holes():
    """@modelcontextprotocol/server 2.0.0, which mcp-excalidraw-server 2.2.0 asks for, has four published advisories."""
    lock = json.loads((ROOT / "installer" / "node" / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    assert lock[""]["dependencies"]["mcp-excalidraw-server"] == "2.2.0" == lock["node_modules/mcp-excalidraw-server"]["version"]
    copies = {p["version"] for name, p in lock.items() if name.endswith("node_modules/@modelcontextprotocol/server")}
    assert copies == {"2.3.1"}


def test_without_the_guard_node_starts_nothing(aside, monkeypatch, tmp_path):
    import excalidraw_run as board
    monkeypatch.setattr(board, "_HERE", tmp_path)  # no local-only.mjs there
    done = subprocess.run([node(), "-e", "console.log('started')"], env=board.env(3000, tmp_path / "data"), capture_output=True, text=True, timeout=30)
    assert done.returncode != 0 and "started" not in done.stdout and "local-only.mjs" in done.stderr
