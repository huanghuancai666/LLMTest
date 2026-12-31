"""Thin paramiko wrapper used by the runner to drive remote test machines.

Kept deliberately small: connect (with retries), run a command, put a file from
bytes, and start a long-running command whose stdout is streamed line by line.
"""
import socket
import threading
import time

import paramiko


class SSHError(RuntimeError):
    pass


class Session:
    """A persistent connection multiplexing channels (reused by a whole run)."""

    def __init__(self, client):
        self._c = client
        self._lock = threading.Lock()

    def _channel(self, timeout=60):
        with self._lock:
            chan = self._c.get_transport().open_session()
        # merge stderr into stdout: run() never drains recv_stderr, so without
        # this the remote command's diagnostics are lost (and pile up in the
        # channel buffer on long-running commands)
        chan.set_combine_stderr(True)
        if timeout:
            chan.settimeout(timeout)
        return chan

    def run(self, cmd, timeout=60):
        chan = self._channel(timeout)
        try:
            chan.exec_command(cmd)
            out = b""
            deadline = time.time() + (timeout or 3600)
            while True:
                if chan.recv_ready():
                    out += chan.recv(65536)
                    continue
                if chan.exit_status_ready():
                    while chan.recv_ready():
                        out += chan.recv(65536)
                    break
                if time.time() > deadline:
                    raise SSHError("远端命令超时")
                time.sleep(0.05)
            return chan.recv_exit_status(), out.decode("utf-8", "replace")
        finally:
            try:
                chan.close()
            except Exception:  # noqa: BLE001
                pass

    def put_text(self, text, remote_path):
        parent = remote_path.rsplit("/", 1)[0]
        if parent:
            self.run(f"mkdir -p {shq(parent)}", 30)
        with self._lock:
            sftp = self._c.open_sftp()
        try:
            with sftp.file(remote_path, "w") as f:
                f.write(text)
        finally:
            try:
                sftp.close()
            except Exception:  # noqa: BLE001
                pass

    def stream(self, cmd, on_line, stop_event=None, idle_timeout=7200):
        chan = self._channel(timeout=0)
        try:
            chan.exec_command(cmd)
            buf = b""
            last = time.time()
            while True:
                got = False
                while chan.recv_ready():
                    data = chan.recv(65536)
                    if not data:
                        break
                    got = True
                    buf += data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        on_line(line.decode("utf-8", "replace"))
                if chan.exit_status_ready() and not chan.recv_ready():
                    if buf:
                        on_line(buf.decode("utf-8", "replace"))
                    break
                if stop_event is not None and stop_event.is_set():
                    break
                if got:
                    last = time.time()
                elif time.time() - last > idle_timeout:
                    raise SSHError("远端命令长时间无输出，已中断读取")
                time.sleep(0.15)
            # only read the exit status when the remote command actually ended;
            # `tail -F` never exits on its own and recv_exit_status() would block forever.
            if chan.exit_status_ready():
                try:
                    return chan.recv_exit_status()
                except Exception:  # noqa: BLE001
                    return -1
            return -1
        finally:
            try:
                chan.close()
            except Exception:  # noqa: BLE001
                pass

    def close(self):
        try:
            self._c.close()
        except Exception:  # noqa: BLE001
            pass


class SSHTarget:
    def __init__(self, host, port=22, user="root", password="", timeout=20):
        self.host = host
        self.port = int(port or 22)
        self.user = user
        self.password = password or ""
        self.timeout = timeout

    def _client(self):
        last = None
        for attempt in range(3):
            try:
                c = paramiko.SSHClient()
                c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                c.connect(
                    self.host, port=self.port, username=self.user,
                    password=self.password, look_for_keys=False, allow_agent=False,
                    timeout=self.timeout, banner_timeout=30, auth_timeout=30,
                )
                c.get_transport().set_keepalive(30)
                return c
            except paramiko.AuthenticationException as e:
                raise SSHError(f"认证失败: {e}")
            except Exception as e:  # noqa: BLE001
                last = e
                time.sleep(2 * (attempt + 1))
        raise SSHError(f"连接 {self.host}:{self.port} 失败: {last}")

    def open_session(self):
        return Session(self._client())

    # ---- one-shot helpers ----
    def run(self, cmd, timeout=60):
        s = self.open_session()
        try:
            return s.run(cmd, timeout)
        finally:
            s.close()

    def put_text(self, text, remote_path):
        s = self.open_session()
        try:
            s.put_text(text, remote_path)
        finally:
            s.close()

    def put_file(self, local_path, remote_path):
        c = self._client()
        try:
            sftp = c.open_sftp()
            sftp.put(local_path, remote_path)
            sftp.close()
        finally:
            c.close()

    def get_text(self, remote_path, timeout=60):
        rc, out = self.run(f"cat {shq(remote_path)}", timeout=timeout)
        if rc != 0:
            return None
        return out

    # ---- streaming ----
    def stream(self, cmd, on_line, stop_event=None, idle_timeout=7200):
        """Run cmd, feed each output line to on_line(line). Returns exit code."""
        s = self.open_session()
        try:
            return s.stream(cmd, on_line, stop_event, idle_timeout)
        finally:
            s.close()


def shq(s):
    """POSIX single-quote a string."""
    return "'" + str(s).replace("'", "'\"'\"'") + "'"


def check_port(host, port=22, timeout=5):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:  # noqa: BLE001
        return False
