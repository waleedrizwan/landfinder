"""Real Google Chrome, driven through browser-use.

Each Chrome is launched here with its own throwaway profile and a DevTools port, and gets its own browser-use daemon
(browser_harness, named per window) that holds the DevTools connection. Everything else goes through that daemon as
plain CDP commands: navigating, running JavaScript, reading the page, and the Network events the scraper counts bytes
from. Several Chromes can run at once, each with its own daemon.

browser-use needs Python 3.11+. Its telemetry and its page-title marker are switched off here.
"""
import glob, json, os, secrets, shutil, signal, subprocess, tempfile, time

os.environ.setdefault("BH_TELEMETRY", "0")  # browser-harness sends usage pings unless this is off
os.environ.setdefault("BH_TAB_MARKER", "0")  # it also marks the page title, which the bot-check test reads

CHROME_PATHS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    os.path.expanduser("~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
]
CHROME_NAMES = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"]
LAUNCH_ARGS = ["--no-first-run", "--no-default-browser-check", "--disable-default-apps", "--disable-sync",
               "--disable-component-update", "--password-store=basic", "--use-mock-keychain"]


def find_chrome():
    """Path to Google Chrome (or Chromium): $LANDFINDER_CHROME, the usual Mac places, then the PATH."""
    for p in [os.environ.get("LANDFINDER_CHROME")] + CHROME_PATHS:
        if p and os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    for n in CHROME_NAMES:
        if shutil.which(n):
            return shutil.which(n)
    return None


def kill_tree(pid):
    """Kill a process and everything it started (a Chrome and its helper processes, or a daemon)."""
    pids, i = [pid], 0
    while i < len(pids):
        out = subprocess.run(["pgrep", "-P", str(pids[i])], capture_output=True, text=True).stdout
        pids += [int(p) for p in out.split()]
        i += 1
    for p in reversed(pids):
        try:
            os.kill(p, signal.SIGKILL)
        except Exception:
            pass


class JSError(RuntimeError):
    pass


class Chrome:
    """One Chrome window and the browser-use daemon that drives it."""

    def __init__(self, args=(), headless=False, timeout=30):
        exe = find_chrome()
        if not exe:
            raise RuntimeError("Google Chrome not found (install it, or set LANDFINDER_CHROME to its path)")
        self.dir = tempfile.mkdtemp(prefix="landfinder-chrome-")
        cmd = [exe, "--remote-debugging-port=0", "--user-data-dir=" + self.dir] + LAUNCH_ARGS + list(args)
        if headless:
            cmd.append("--headless=new")
        self.proc = subprocess.Popen(cmd + ["about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     start_new_session=True)
        self.name = "landfinder-%d-%s" % (os.getpid(), secrets.token_hex(3))
        self.daemon_pid = None
        try:
            port = self._devtools_port(timeout)
            from browser_harness import admin
            admin.ensure_daemon(name=self.name, env={"BU_CDP_URL": "http://127.0.0.1:%d" % port,
                                                     "BH_TAB_MARKER": "0", "BH_TELEMETRY": "0"})
            self.daemon_pid = self._send({"meta": "ping"}, 5).get("pid")
        except Exception:
            self.close()
            raise

    def _devtools_port(self, timeout):
        """Chrome writes the port it picked to DevToolsActivePort in its profile once it is listening."""
        path, end = os.path.join(self.dir, "DevToolsActivePort"), time.time() + timeout
        while time.time() < end:
            if self.proc.poll() is not None:
                raise RuntimeError("Chrome quit on launch (exit code %s)" % self.proc.returncode)
            try:
                with open(path) as f:
                    first = f.readline().strip()
                if first.isdigit():
                    return int(first)
            except OSError:
                pass
            time.sleep(0.1)
        raise RuntimeError("Chrome didn't open its DevTools port within %ds" % timeout)

    @property
    def pids(self):
        """Chrome's and the daemon's process ids, for killing them if this Chrome is never closed properly."""
        return [p for p in (self.proc.pid, self.daemon_pid) if p]

    # ---- talking to the daemon

    def _send(self, req, timeout=30):
        from browser_harness import _ipc as ipc
        c, token = ipc.connect(self.name, timeout=5)
        try:
            c.settimeout(timeout)
            r = ipc.request(c, token, req)
        finally:
            c.close()
        if "error" in r:
            raise RuntimeError(r["error"])
        return r

    def cdp(self, method, timeout=30, **params):
        """One CDP command on the page (Target.* and Browser.* go to the browser itself)."""
        return self._send({"method": method, "params": params}, timeout).get("result", {})

    def events(self):
        """CDP events since the last call (the daemon keeps the latest 500)."""
        return self._send({"meta": "drain_events"}, 10)["events"]

    # ---- the page

    def evaluate(self, expression, timeout=30):
        """The value of a JavaScript expression (promises are awaited)."""
        r = self.cdp("Runtime.evaluate", timeout, expression=expression, returnByValue=True, awaitPromise=True)
        if r.get("exceptionDetails"):
            d = r["exceptionDetails"]
            raise JSError((d.get("exception") or {}).get("description") or d.get("text") or "JavaScript error")
        return r.get("result", {}).get("value")

    def call(self, fn, *args, timeout=30):
        """Call a JavaScript function given as source, e.g. call("(a, b) => a + b", 1, 2)."""
        return self.evaluate("(%s)(%s)" % (fn, ", ".join(json.dumps(a) for a in args)), timeout)

    def goto(self, url, timeout=60):
        """Open url and return once its HTML has been parsed (DOMContentLoaded)."""
        end = time.time() + timeout
        r = self.cdp("Page.navigate", timeout, url=url)
        if r.get("errorText"):
            raise RuntimeError("%s at %s" % (r["errorText"], url))
        while time.time() < end:
            try:
                if self.evaluate("document.readyState", 10) != "loading":
                    return
            except Exception:
                pass  # the new document isn't ready to run scripts yet
            time.sleep(0.1)
        raise TimeoutError("%s didn't load within %ds" % (url, timeout))

    def wait_load(self, timeout=20):
        """Wait for the page's load event (images, scripts and frames done). True if it came."""
        end = time.time() + timeout
        while time.time() < end:
            try:
                if self.evaluate("document.readyState", 10) == "complete":
                    return True
            except Exception:
                pass
            time.sleep(0.2)
        return False

    def wait_for(self, expression, timeout=15, poll=0.1):
        """Wait until a JavaScript expression is truthy; raise TimeoutError if it never is."""
        end = time.time() + timeout
        while True:
            try:
                if self.evaluate(expression, 10):
                    return
            except Exception:
                pass
            if time.time() > end:
                raise TimeoutError("timed out waiting for: %s" % expression[:120])
            time.sleep(poll)

    def title(self):
        return self.evaluate("document.title") or ""

    def url(self):
        return self.evaluate("location.href") or ""

    def html(self):
        """The page's current HTML, as the DOM holds it now (after its scripts ran)."""
        return self.evaluate("(document.doctype ? '<!DOCTYPE html>' : '') + "
                             "(document.documentElement ? document.documentElement.outerHTML : '')", 60) or ""

    def set_viewport(self, width, height, scale=1, mobile=False):
        self.cdp("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=scale,
                 mobile=mobile)
        if mobile:
            self.cdp("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)

    def add_init_script(self, source):
        """Run source in every page before the page's own scripts."""
        self.cdp("Page.addScriptToEvaluateOnNewDocument", source=source)

    def press(self, key):
        """Press and release a named key ("Escape", "Enter") on the focused page."""
        codes = {"Escape": 27, "Enter": 13, "Tab": 9}
        for kind in ("rawKeyDown", "keyUp"):  # as Chrome sends a key that types no text
            self.cdp("Input.dispatchKeyEvent", type=kind, key=key, code=key, windowsVirtualKeyCode=codes.get(key, 0),
                     nativeVirtualKeyCode=codes.get(key, 0))

    def screenshot(self, path):
        import base64
        data = self.cdp("Page.captureScreenshot", 60, format="png")["data"]
        with open(path, "wb") as f:
            f.write(base64.b64decode(data))

    # ---- closing

    def close(self, timeout=10):
        """Stop the daemon, then Chrome (killed if it hasn't quit within timeout), and delete its profile."""
        try:
            self._send({"meta": "shutdown"}, 5)
        except Exception:
            pass
        try:
            self.proc.terminate()
            self.proc.wait(timeout)
        except Exception:
            kill_tree(self.proc.pid)
        if self.daemon_pid:
            try:
                os.kill(self.daemon_pid, 0)  # still there after its shutdown request
                kill_tree(self.daemon_pid)
            except OSError:
                pass
        shutil.rmtree(self.dir, ignore_errors=True)
        try:
            from browser_harness import _ipc as ipc
            ipc.cleanup_endpoint(self.name)
            for f in glob.glob(str(ipc.log_path(self.name))):
                os.remove(f)
        except Exception:
            pass
