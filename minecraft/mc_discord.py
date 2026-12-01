"""Optional local Discord IPC; no bot token, account names or server addresses."""
import threading
import time

APPLICATION_ID = "1577412927840067724"


def activity(state, started):
    running = [i for i in state.get("instances", []) if i.get("running")]
    if running:
        i = max(running, key=lambda x: x.get("last", 0))
        return dict(details="Minecraft " + str(i["mc"]), state="%s | %s mods" % (i["loader"], i["mods"]),
                    start=int(i.get("last") or started), large_image="torchlight", large_text="Torchlight")
    return dict(details="In the launcher", state="Minecraft Launcher", start=started,
                large_image="torchlight", large_text="Torchlight")


class Presence:
    def __init__(self, app):
        self.app = app
        self.done = threading.Event()
        self.thread = None
        self.started = int(time.time())

    def start(self):
        if not self.thread:
            self.thread = threading.Thread(target=self.run, daemon=True)
            self.thread.start()

    def stop(self):
        self.done.set()
        if self.thread:
            self.thread.join(timeout=2)

    def run(self):
        rpc = None
        previous = None
        try:
            while not self.done.is_set():
                try:
                    if not self.app.cfg.get("discord_presence", False):
                        if rpc:
                            try:
                                rpc.clear()
                            finally:
                                rpc.close()
                                rpc = None
                        previous = None
                    else:
                        if rpc is None:
                            from pypresence import Presence as RPC
                            candidate = RPC(APPLICATION_ID)
                            candidate.connect()
                            rpc = candidate
                        current = activity(self.app.state(), self.started)
                        if current != previous:
                            rpc.update(**current)
                            previous = current
                except Exception:
                    if rpc:
                        try:
                            rpc.close()
                        except Exception:
                            pass
                    rpc, previous = None, None
                self.done.wait(15 if self.app.cfg.get("discord_presence", False) else 1)
        finally:
            if rpc:
                try:
                    rpc.clear()
                    rpc.close()
                except Exception:
                    pass
