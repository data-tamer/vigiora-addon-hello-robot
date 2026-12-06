"""Runs the add-on against the kit's fake Vigiora server with a fake robot (fixtures from vigiora-addon-kit)."""
import threading

import pytest

from hello_robot.__main__ import run

ROBOT = 7


@pytest.fixture
def running(fake_vigiora, addon_client, tmp_path):
    """A robot (camera 7) next to the two plain cameras, and the add-on polling every 50 ms."""
    fake_vigiora.add_robot(ROBOT)
    fake_vigiora.set_config(report_sec=1, cooldown_sec=0)
    t = threading.Thread(target=run, args=(addon_client, 0.05, tmp_path), daemon=True)
    t.start()
    yield addon_client
    addon_client.stop()
    t.join(timeout=5)
    assert not t.is_alive()


def labels(fake, label):
    return [e["body"] for e in fake.events if e["body"]["label"] == label]


def commands(fake, action):
    return [c for c in fake.robot_log if c["action"] == action]


def test_reports_the_robot_state(fake_vigiora, running):
    assert fake_vigiora.wait_for(lambda f: labels(f, "robot:status"))
    st = labels(fake_vigiora, "robot:status")[0]
    assert st["monitor_id"] == ROBOT and st["payload"]["online"] and st["payload"]["firmware"] == "0.4.0"
    assert fake_vigiora.wait_for(lambda f: any("robots" in (m["body"].get("extra") or {}) for m in f.metrics))


def test_says_what_it_is_doing(fake_vigiora, running):
    """The status report on the add-on's card: working, with its one robot online."""
    assert fake_vigiora.wait_for(lambda f: any("status" in (m["body"].get("extra") or {}) for m in f.metrics))
    s = next(m["body"]["extra"]["status"] for m in fake_vigiora.metrics if "status" in (m["body"].get("extra") or {}))
    assert s == {"state": "working", "cameras": 1}


def test_only_robots_get_status(fake_vigiora, running):
    assert fake_vigiora.wait_for(lambda f: len(labels(f, "robot:status")) >= 2, timeout=4)
    assert {e["monitor_id"] for e in labels(fake_vigiora, "robot:status")} == {ROBOT}


def test_motion_turns_the_light_on_and_saves_a_snapshot(fake_vigiora, running, tmp_path):
    assert fake_vigiora.wait_for(lambda f: labels(f, "robot:status"))
    fake_vigiora.set_wifi_motion(ROBOT, True)
    assert fake_vigiora.wait_for(lambda f: labels(f, "robot:motion"))
    assert fake_vigiora.robot(ROBOT)["light"]["on"]
    assert commands(fake_vigiora, "robot/actions/light")[0]["body"] == {"on": True, "ttl_s": 20}
    assert (tmp_path / f"motion-{ROBOT}.jpg").read_bytes()[:2] == b"\xff\xd8"
    assert not commands(fake_vigiora, "ptz/actions/move")          # look_around is off by default


def test_look_around_turns_and_stops(fake_vigiora, running):
    fake_vigiora.set_config(look_around="true")
    assert fake_vigiora.wait_for(lambda f: labels(f, "robot:status"))
    fake_vigiora.set_wifi_motion(ROBOT, True)
    assert fake_vigiora.wait_for(lambda f: commands(f, "robot/actions/stop"), timeout=8)
    moves = [c["body"]["pan"] for c in commands(fake_vigiora, "ptz/actions/move")]
    assert moves == [0.6, -0.6, -0.6, 0.6]


def test_melody_job(fake_vigiora, running):
    fake_vigiora.set_config(melody="C4:300 E4:300")
    assert fake_vigiora.wait_for(lambda f: labels(f, "robot:status"))
    fake_vigiora.set_wifi_motion(ROBOT, True)
    assert fake_vigiora.wait_for(lambda f: labels(f, "robot:melody"), timeout=8)
    assert labels(fake_vigiora, "robot:melody")[0]["payload"]["status"] == "done"


def test_without_robot_access_it_does_nothing(fake_vigiora, running):
    fake_vigiora.allow_robot(False)
    fake_vigiora.set_wifi_motion(ROBOT, True)
    fake_vigiora.wait_for(lambda f: False, timeout=0.5)
    assert not labels(fake_vigiora, "robot:motion")
    assert not commands(fake_vigiora, "robot/actions/light")


def test_look_around_gives_way_to_a_person_pressing_stop(fake_vigiora, running):
    fake_vigiora.set_config(look_around="true")
    assert fake_vigiora.wait_for(lambda f: labels(f, "robot:status"))
    fake_vigiora.press_stop(ROBOT)
    fake_vigiora.set_wifi_motion(ROBOT, True)
    assert fake_vigiora.wait_for(lambda f: any(c["status"] == 409 for c in commands(f, "ptz/actions/move")), timeout=5)
    fake_vigiora.wait_for(lambda f: False, timeout=1.5)
    assert [c["status"] for c in commands(fake_vigiora, "ptz/actions/move")] == [409]
