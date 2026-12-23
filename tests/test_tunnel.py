"""Data through an SSH tunnel (core/tunnel.py): the server name checked (no
options slipped in), the ssh command safe (no prompts, known hosts only,
127.0.0.1 only, no agent or X11 forwarding, no command run), ssh's errors in
words; a tunnel started and stopped with a stand-in ssh; HDF5 file locking
switched (core/data_model.set_file_locking)."""
import os
import stat
import sys
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

from esdtools.core import tunnel as TN  # noqa: E402


def test_host_names_checked():
    assert TN.check_host("me@server.example.org") == ""
    assert TN.check_host("hpc-login") == ""
    for bad in ("", "-oProxyCommand=evil", "me@-x", "a b", "host;rm", "me@host:22",
                "host\n-o"):
        assert TN.check_host(bad), bad
    assert TN.check_port(8080) == "" and TN.check_port(0) and TN.check_port("x")


def test_command_is_safe():
    t = TN.Tunnel("me@server", remote_port=8080, local_port=9001, ssh="/usr/bin/ssh")
    cmd = t.command()
    assert cmd[0] == "/usr/bin/ssh" and "-N" in cmd
    for opt in ("BatchMode=yes", "StrictHostKeyChecking=yes", "ForwardAgent=no",
                "ForwardX11=no", "ExitOnForwardFailure=yes"):
        assert opt in cmd, opt
    assert cmd[cmd.index("-L") + 1] == "127.0.0.1:9001:127.0.0.1:8080"
    assert cmd[-2:] == ["--", "me@server"], "the server after --: never an option"
    assert t.url("/thredds/dodsC/x.nc") == "http://127.0.0.1:9001/thredds/dodsC/x.nc"


def test_ssh_errors_in_words():
    assert "ssh-add" in TN.why("me@server: Permission denied (publickey).")
    assert "fingerprint" in TN.why("Host key verification failed.")
    assert "code" in TN.why("Permission denied (keyboard-interactive).")
    assert "port" in TN.why("bind [127.0.0.1]:8080: Address already in use")
    assert "wasn't found" in TN.why("ssh: Could not resolve hostname nope")


def _fake_ssh(tmp_path, body):
    path = tmp_path / "ssh"
    path.write_text("#!" + sys.executable + "\n" + textwrap.dedent(body))
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


def test_tunnel_up_and_down(tmp_path):
    ssh = _fake_ssh(tmp_path, """
        import socket, sys, time
        spec = sys.argv[sys.argv.index("-L") + 1]
        port = int(spec.split(":")[1])
        s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", port)); s.listen(5)
        while True:
            c, _a = s.accept(); c.close()
        """)
    port = TN.free_port()
    t = TN.Tunnel("me@server", remote_port=8080, local_port=port, ssh=ssh)
    assert t.start(timeout=10) == "", t.error
    assert t.running() and TN.for_address(t.url("x.nc")) is t and t in TN.running()
    t.stop()
    assert not t.running() and TN.for_address(t.url("x.nc")) is None


def test_tunnel_refused(tmp_path):
    ssh = _fake_ssh(tmp_path, """
        import sys
        sys.stderr.write("me@server: Permission denied (publickey).\\n")
        sys.exit(255)
        """)
    t = TN.Tunnel("me@server", local_port=TN.free_port(), ssh=ssh)
    assert "ssh-add" in t.start(timeout=5)
    assert not t.running()
    assert "isn't a" not in TN.Tunnel("-oProxyCommand=x", ssh=ssh).start(), "checked first"
    assert TN.Tunnel("-oProxyCommand=x", ssh=ssh).start().startswith("A server is")


def test_file_locking_switch():
    from esdtools.core import data_model as dm
    os.environ.pop("HDF5_USE_FILE_LOCKING", None)
    dm.set_file_locking(False)
    assert os.environ["HDF5_USE_FILE_LOCKING"] == "FALSE"
    dm.set_file_locking(True)
    assert "HDF5_USE_FILE_LOCKING" not in os.environ
    os.environ["HDF5_USE_FILE_LOCKING"] = "FALSE"        # set before Plot Studio
    dm.set_file_locking(True)
    assert os.environ["HDF5_USE_FILE_LOCKING"] == "FALSE", "left as it was"
    os.environ.pop("HDF5_USE_FILE_LOCKING", None)


def test_does_a_data_server_answer(tmp_path):
    """Connect checks the other end: nothing there (ssh says "connect failed"),
    something that isn't a web server, or a web server (any answer)."""
    nothing = _fake_ssh(tmp_path, """
        import socket, sys
        spec = sys.argv[sys.argv.index("-L") + 1]
        s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", int(spec.split(":")[1]))); s.listen(5)
        while True:
            c, _a = s.accept()
            sys.stderr.write("channel 2: open failed: connect failed: Connection refused\\n")
            sys.stderr.flush()
            c.close()
        """)
    t = TN.Tunnel("me@server", remote_port=8080, local_port=TN.free_port(), ssh=nothing)
    assert t.start(timeout=10) == ""
    try:
        why = t.check_server(timeout=3)
        assert "nothing answers at 127.0.0.1:8080 on me@server" in why, why
        assert "connect failed" in t.messages()
        from esdtools.core import web_data
        assert "nothing answers" in web_data.problem_hint("x", t.url("data/f.nc"))
    finally:
        t.stop()
    web = tmp_path / "web"
    web.mkdir()
    web_ssh = _fake_ssh(web, """
        import http.server, sys
        spec = sys.argv[sys.argv.index("-L") + 1]
        http.server.HTTPServer(("127.0.0.1", int(spec.split(":")[1])),
                               http.server.SimpleHTTPRequestHandler).serve_forever()
        """)
    t = TN.Tunnel("me@server", remote_port=8080, local_port=TN.free_port(), ssh=web_ssh)
    assert t.start(timeout=10) == ""
    try:
        assert t.check_server(timeout=3) == ""
        from esdtools.core import web_data
        assert "thredds/dodsC" in web_data.problem_hint("x", t.url("data/f.nc"))
    finally:
        t.stop()


def test_quiet_web_open(capfd=None):
    """The HDF5 page netCDF prints for a web address is dropped, even when the
    open fails; anything else still shows."""
    import io
    from esdtools.core.quiet_hdf5 import quiet_hdf5
    caught = io.BytesIO()
    import tempfile
    with tempfile.TemporaryFile() as sink:
        saved = os.dup(2)
        os.dup2(sink.fileno(), 2)
        try:
            try:
                with quiet_hdf5(even_on_failure=True):
                    os.write(2, b"HDF5-DIAG: Error detected in HDF5 (1.14.6) thread 1:\n"
                                b"  #000: H5F.c line 496 in H5Fis_accessible(): x\n"
                                b"curl error details: \nkept line\n")
                    raise OSError("no")
            except OSError:
                pass
        finally:
            os.dup2(saved, 2)
            os.close(saved)
        sink.seek(0)
        caught.write(sink.read())
    text = caught.getvalue().decode()
    assert "HDF5-DIAG" not in text and "curl error" not in text and "kept line" in text
