"""Whose board answers on the port. The kernel says it: a board that calls itself ours can be made up by any other account. Real sockets, never
the real port."""
import http.server
import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time

import pytest
from excalidrawfakes import LINUX, OTHER, free_port
from winfakes import Runs

POSIX = pytest.mark.skipif(os.name != "posix", reason="POSIX accounts")


@pytest.fixture
def answering():
    """A server of this account that says ``said`` to everybody."""
    said = {"service": "mcp-excalidraw-canvas", "pid": os.getpid()}

    class Answer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps(said).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_a):
            pass
    server = http.server.HTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1], said
    server.shutdown()
    server.server_close()


def test_what_answers_on_the_port_is_told_apart(answering):
    import excalidraw_port as answers
    port, said = answering
    assert answers.health(port) == said
    said["service"] = "something else"
    assert answers.health(port) is False
    assert answers.health(free_port()) is None


def test_a_board_of_ours_that_is_busy_is_waited_for(answering, monkeypatch):
    """On a computer short of memory it took three seconds, passed for another program, and `stop` refused to end it."""
    import excalidraw_port as answers
    port, said = answering
    monkeypatch.setattr(json, "dumps", lambda value, *_a, _real=json.dumps: (time.sleep(0.6), _real(value))[1])
    assert answers.health(port, timeout=0.2) == said and answers.health(port, timeout=0.2, answer=0.2) is False


@POSIX
def test_a_board_of_another_account_is_not_ours_whatever_it_says_about_itself(answering, monkeypatch):
    import excalidraw_port as answers
    port, _said = answering  # it names a process of this account
    monkeypatch.setattr(answers.os, "getuid", lambda: os.stat("/").st_uid + 4242)
    assert answers.listener_is_mine(port) is False and answers.health(port) is False


@LINUX
def test_a_port_that_is_open_on_every_address_is_not_the_board():
    """The board listens on 127.0.0.1 alone. Something of another account that listens everywhere would get what is meant for it."""
    import excalidraw_port as answers
    with socket.socket() as wide:
        wide.bind(("0.0.0.0", 0))
        wide.listen()
        assert answers.listener_is_mine(wide.getsockname()[1]) is False


@POSIX
@pytest.mark.parametrize("said, mine", [("p77\nu{me}\nf12\n", True), ("p77\nu{me}\nf12\np78\nu1{me}\nf3\n", False), ("", False)])
def test_macos_asks_lsof_and_no_answer_is_a_no(monkeypatch, said, mine):
    import excalidraw_port as answers
    monkeypatch.setattr(answers.places, "os_name", lambda: "darwin")
    lsof = Runs(out={"lsof": said.format(me=os.getuid())})
    assert answers.listener_is_mine(3939, lsof) is mine and "-iTCP@127.0.0.1:3939" in lsof.calls[0]


def test_windows_finds_the_process_that_listens_on_the_boards_address():
    import excalidraw_port as answers
    here, everywhere, elsewhere = 0x0100007F, 0, 0x0200007F
    rows = [(2, here, socket.htons(3939), 0, 0, 41), (2, everywhere, socket.htons(3939), 0, 0, 42), (2, here, socket.htons(3940), 0, 0, 43),
            (2, elsewhere, socket.htons(3939), 0, 0, 44)]
    table = struct.pack("<L", len(rows)) + b"".join(struct.pack("<6L", *r) for r in rows) + b"\1" * 48  # behind the rows is anything
    assert answers.windows_listeners(table, 3939) == {41} and answers.windows_listeners(table, 80) == set()


def test_a_board_without_the_guard_is_known_by_what_it_answers_another_website(answering, monkeypatch):
    import excalidraw_port as answers
    assert answers.unguarded(answering[0]) is True  # it answers everybody
    monkeypatch.setattr(answers, "code", lambda _port, headers: 403 if headers == {"Origin": OTHER} else 200)
    assert answers.unguarded() is False


def test_a_command_line_is_read_from_the_system():
    import excalidraw_port as answers
    assert "python" in answers.process_command(os.getpid()).lower()
    done = subprocess.Popen([sys.executable, "-c", ""])
    done.wait()
    assert answers.process_command(done.pid) == ""
