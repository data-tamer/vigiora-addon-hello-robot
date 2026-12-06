"""Hello Robot: a small, complete Vigiora add-on that reads a Vigiora Robot and sends it commands, through Vigiora.

What it does, for every robot camera assigned to it:
  - every `report_sec` seconds: reads the robot's state and posts a "robot:status" result (the data you can pull);
  - when the robot's Wi-Fi sensor feels someone moving: switches the headlight on for `light_seconds`, saves a
    snapshot to /data and posts a "robot:motion" result (the commands you can send);
  - optional, off by default: a short look-around turn (`look_around`), and a melody on the robot's Bluetooth piano
    (`melody`), posting "robot:melody" when the job is done.
It stops every robot it drove when it stops.

Run it:  hello-robot   (or: python -m hello_robot). Settings come from the environment and the server, see README.md.
"""
import logging
import os
import sys
import time
from pathlib import Path

from vigiora_addon import (AddonError, Client, NotAllowed, RateLimited, RobotBusy, RobotOffline, Transient, Unauthorized)
from vigiora_addon.events import ASSIGNMENT_CHANGED, CONFIG_UPDATED, TICK
from vigiora_addon.robot import JOB_FINISHED, ROBOT_OFFLINE, ROBOT_ONLINE, WIFI_MOTION_STARTED, RobotWatcher

ADDON_ID = "hello-robot"  # the same as "id" in vigiora-addon.yaml
log = logging.getLogger("hello_robot")

DEFAULTS = {"light_seconds": 20, "cooldown_sec": 60, "report_sec": 60, "look_around": False, "melody": ""}


def _bool(v):
    return str(v).strip().lower() in ("1", "true", "yes", "on")


class HelloRobot:
    def __init__(self, client, data_dir=None):
        self.client = client
        self.data_dir = Path(data_dir or client.settings.data_dir)
        self.robots = []            # assigned cameras that are robots this add-on may control
        self.watcher = RobotWatcher(client, [])
        self.settings = dict(DEFAULTS)
        self.running = True         # the admin can stop the add-on from the server
        self.last_action = {}       # camera id -> monotonic time of the last motion reaction
        self.last_report = 0.0
        self.driven = set()         # robots we sent a move to: stopped when the add-on stops

    # ---- what the server tells us --------------------------------------------------------

    def handle(self, ev):
        if ev.type == ASSIGNMENT_CHANGED:
            self.robots = self.client.robots()
            self.watcher.camera_ids = list(self.robots)
            log.info("robots assigned to me: %s (of cameras %s)", self.robots, ev.data["monitors"])
        elif ev.type == CONFIG_UPDATED:
            cfg = ev.data["server"]["config"]
            s = dict(DEFAULTS)
            for k in ("light_seconds", "cooldown_sec", "report_sec"):
                if cfg.get(k, "").strip():
                    s[k] = int(float(cfg[k]))
            if k := cfg.get("look_around"):
                s["look_around"] = _bool(k)
            s["melody"] = cfg.get("melody", "").strip()
            self.settings = s
            self.running = ev.data["server"]["desired_state"] != "stopped"
            log.info("settings: %s, running=%s", s, self.running)
        elif ev.type == TICK and self.running:
            self.tick()

    # ---- every poll ----------------------------------------------------------------------

    def tick(self):
        for ev in self.watcher.poll_once():           # robot.* events, made by polling the robot's state
            self.on_robot_event(ev)
        if time.monotonic() - self.last_report >= self.settings["report_sec"]:
            self.last_report = time.monotonic()
            self.report()

    def report(self):
        """Pulling data: one state read per robot, posted as a result and in the heartbeat."""
        self.robots = self.client.robots()            # picks up robot access the owner turned on since
        self.watcher.camera_ids = list(self.robots)
        states = {}
        for cid in self.robots:
            try:
                s = self.client.robot(cid).state()
            except RobotOffline:
                states[str(cid)] = {"online": False}
                continue
            states[str(cid)] = {"online": s.online, "firmware": s.firmware, "moving": s.moving, "light": s.light_on,
                                "wifi_motion": s.wifi_motion, "score": s.wifi_motion_score, "low_battery": s.low_battery,
                                "battery_pct": s.battery_pct, "driven_by": s.driven_by}
            self.client.post_event("robot:status", monitor_id=cid, payload=states[str(cid)])
        self.client.heartbeat(extra={"robots": states, "status": self.status(states)})

    def status(self, states):
        """What the add-on is doing, shown on its card in Vigiora ("Working · Cameras: 1"). Optional; Vigiora
        Server 1.19 and later show it, older ones ignore it. At most 4 KB; never about processor or memory
        (Vigiora measures those itself)."""
        online = sum(1 for st in states.values() if st.get("online"))
        return {"state": "working" if online else "waiting_for_cameras", "cameras": online}

    def on_robot_event(self, ev):
        cid = ev.data["camera_id"]
        if ev.type == WIFI_MOTION_STARTED:
            self.on_motion(cid, ev.data.get("score"))
        elif ev.type == JOB_FINISHED:
            job = ev.data["job"]
            log.info("robot %s: %s %s", cid, job.get("kind"), job.get("status"))
            self.client.post_event("robot:melody", monitor_id=cid,
                                   payload={"status": job.get("status"), "result": job.get("result"), "error": job.get("error")})
        elif ev.type in (ROBOT_ONLINE, ROBOT_OFFLINE):
            log.info("robot %s is %s", cid, "back online" if ev.type == ROBOT_ONLINE else "offline")

    # ---- sending commands ----------------------------------------------------------------

    def on_motion(self, cid, score):
        now = time.monotonic()
        if now - self.last_action.get(cid, -1e9) < self.settings["cooldown_sec"]:
            return
        self.last_action[cid] = now
        robot = self.client.robot(cid)
        s = self.settings
        try:
            state = robot.state()
            if state.driven_by and state.driven_by != self.client.settings.service_name:
                log.info("robot %s is driven by %s: leaving it alone", cid, state.driven_by)
                return
            robot.light(True, seconds=s["light_seconds"])
            if s["look_around"]:
                self.look_around(robot)
            jpeg = robot.snapshot()
            path = self.data_dir / f"motion-{cid}.jpg"
            path.write_bytes(jpeg)
            self.client.post_event("robot:motion", monitor_id=cid,
                                   payload={"score": score, "light_seconds": s["light_seconds"], "snapshot_bytes": len(jpeg)})
            log.info("robot %s: someone is moving (score %s): light on, snapshot saved", cid, score)
            if s["melody"]:
                job = robot.play_melody(s["melody"])
                self.watcher.watch_job(cid, job)
                log.info("robot %s: playing %r (job %s, away ~%s s)", cid, s["melody"], job.job_id, job.ready_after_s)
        except NotAllowed as e:
            log.warning("robot %s: not allowed (%s). The owner can turn robot access on in Vigiora.", cid, e.reason or e)
        except RobotBusy as e:
            log.info("robot %s: busy (%s), not now", cid, e.reason or e)
        except RobotOffline:
            log.info("robot %s: offline, not now", cid)
        except AddonError as e:
            log.warning("robot %s: %s", cid, e)

    def look_around(self, robot):
        """Short turns right, then back: one look each side. Short moves, a pause between them, stop at the end."""
        self.driven.add(robot.camera_id)
        try:
            for amount in (0.6, -0.6, -0.6, 0.6):
                try:
                    robot.turn(amount, ms=350)
                except RateLimited as e:
                    self.client.sleep(e.retry_after)
                except RobotBusy as e:
                    if e.reason == "stopped":       # someone pressed Stop: they win, stop looking around
                        log.info("robot %s: stopped by someone else, not driving", robot.camera_id)
                        return
                    raise
                if self.client.sleep(0.6):
                    break
        finally:
            robot.stop()

    def stop_all(self):
        for cid in self.driven:
            try:
                self.client.robot(cid).stop()
            except AddonError:
                pass


def run(client, interval, data_dir=None):
    """Runs until client.stop() is called (the container's SIGTERM does that). Returns an exit code."""
    app = HelloRobot(client, data_dir)
    try:
        for ev in client.events(poll_interval=interval, tick=True):
            app.handle(ev)
    except Unauthorized:
        log.error("the server no longer accepts my token (revoked?). Stopping.")
        return 3
    finally:
        app.stop_all()
    return 0


def main():
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    client = Client.from_env(ADDON_ID)
    client.install_signal_handlers()
    log.info("server %s, data in %s", client.settings.url, client.settings.data_dir)
    while not client.stopping.is_set():  # the server may still be starting: keep trying
        try:
            client.ensure_enrolled()
            break
        except Transient as e:
            log.warning("cannot enrol yet: %s", e)
            client.sleep(10)
        except Unauthorized as e:
            log.error("enrolment refused: %s. Check the enrolment key.", e)
            return 2
    return run(client, float(os.environ.get("HELLO_ROBOT_POLL_SEC", "2")))


if __name__ == "__main__":
    sys.exit(main())
