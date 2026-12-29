"""Optional Linux user service. Keep an action listener alive after Weekly exits."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile


def send_action(title, body, uri, timeout):
    """Return None only before handing the banner to a capable service."""
    runner = shutil.which("systemd-run")
    runtime = os.getenv("XDG_RUNTIME_DIR")
    if not runtime or not runner or not Path(runner).is_absolute() or not Path("/usr/bin/python3").is_file():
        return None
    handed_off = False
    try:
        with tempfile.TemporaryDirectory(dir=runtime) as directory, socket.socket(socket.AF_UNIX) as server:
            address = directory + "/alert"
            server.bind(address)
            server.listen(1)
            server.settimeout(3)
            process = subprocess.run(
                [runner, "--user", "--quiet", "--collect", "--property=RuntimeMaxSec=100",
                 "/usr/bin/python3", "-I", str(Path(__file__).resolve()), address],
                capture_output=True, timeout=4)
            if process.returncode:
                return None
            with server.accept()[0] as client:
                client.settimeout(8)
                if client.recv(1) != b"+":
                    return None
                handed_off = True
                client.sendall(json.dumps([title, body, uri, timeout]).encode() + b"\n")
                receipt = client.makefile("rb").readline(32).strip()
                return int(receipt) if receipt.isdigit() else 0
    except (OSError, subprocess.TimeoutExpired):
        return 0 if handed_off else None


def open_card(uri):
    # A transient listener's cgroup is torn down on exit. Start the URI handler
    # in its own unit, without the listener's deadline (Obsidian may be closed).
    if not uri.startswith("obsidian://open?path="):
        return False
    return subprocess.run(
        ["systemd-run", "--user", "--quiet", "--collect", "--property=ExitType=cgroup",
         "--description=Literature Radar open card", "--", "xdg-open", uri],
        capture_output=True, timeout=5).returncode == 0


def listen(address):
    with socket.socket(socket.AF_UNIX) as client:
        client.connect(address)
        client.settimeout(5)
        try:
            from gi.repository import Gio, GLib
        except ImportError:
            return
        try:
            proxy = Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SESSION, Gio.DBusProxyFlags.NONE, None, "org.freedesktop.Notifications",
                "/org/freedesktop/Notifications", "org.freedesktop.Notifications", None)
            proxy.set_default_timeout(4000)
            if ("actions" not in proxy.GetCapabilities() or
                    not shutil.which("xdg-open") or not Gio.AppInfo.get_default_for_uri_scheme("obsidian")):
                return
        except GLib.Error:
            return
        client.sendall(b"+")
        title, body, uri, timeout = json.loads(client.makefile("rb").readline(65536))
        loop = GLib.MainLoop()

        def signal(proxy, sender, name, values):
            args = values.unpack()
            if not args or args[0] != receipt:
                return
            if name == "ActionInvoked" and args[1] == "default":
                try:
                    open_card(uri)
                finally:
                    loop.quit()
            elif name == "NotificationClosed":
                loop.quit()

        proxy.connect("g-signal", signal)
        receipt = proxy.Notify("(susssasa{sv}i)", "Literature Radar", 0, "applications-science",
                               title, body, ["default", "Open"], {}, timeout)
        client.sendall(f"{receipt}\n".encode())
    GLib.timeout_add_seconds(90, loop.quit)
    loop.run()


if __name__ == "__main__":
    listen(sys.argv[1])
