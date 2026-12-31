"""Optional integration check. Run alone in a process with gym-pybullet-drones."""

import argparse
import json
from collections import Counter
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pybullet as bullet
from gym_pybullet_drones.envs.CtrlAviary import CtrlAviary
from gym_pybullet_drones.utils.enums import Physics

from audit import audit

STEPS = 20


def collect(drones: int, ctrl_hz: int, capture: bool) -> tuple[np.ndarray, list[dict]]:
    env = CtrlAviary(num_drones=drones, physics=Physics.PYB, pyb_freq=240,
                     ctrl_freq=ctrl_hz, gui=False, user_debug_gui=False)
    physics, advance = env._physics, bullet.stepSimulation
    rows = []
    observations = []
    events = []

    def track_update(rpm, nth_drone):
        result = physics(rpm, nth_drone)
        events.append(int(nth_drone))
        return result

    def track_advance(*args, **kwargs):
        if kwargs.get("physicsClientId") != env.CLIENT:
            raise RuntimeError("unexpected physics client")
        result = advance(*args, **kwargs)
        events.append("advance")
        return result

    try:
        env.reset(seed=0)
        action = np.zeros((drones, 4))
        # 只在独立进程的采集窗口内监听已完成的调用，离开上下文自动恢复。
        with (patch.object(env, "_physics", track_update) if capture else nullcontext(),
              patch.object(bullet, "stepSimulation", track_advance) if capture else nullcontext()):
            for step in range(1, STEPS + 1):
                events = []
                obs, *_ = env.step(action)
                observations.append(obs.copy())
                if capture:
                    rows.append(dict(step=step, events=events))
        if env.step_counter != STEPS * (240 // ctrl_hz):
            raise AssertionError("unexpected final counter")
    finally:
        env.close()
    return np.stack(observations), rows


def check_mutations(trace: list[dict], drones: int, substeps: int) -> None:
    # 对照组按拍统计每个机号和推进次数，不读取子步边界。
    counts = Counter({i: substeps for i in range(drones)})
    counts["advance"] = substeps
    detected = trials = count_hits = 0
    for row in trace[1:]:
        events = row["events"]
        if Counter(events) != counts:
            raise AssertionError("unexpected baseline counts")
        for index, event in enumerate(events):
            if event != "advance" or index == len(events) - 1:
                continue
            # 每份故障样本只提前一次推进，保留每拍每机提交次数。
            events[index - 1], events[index] = events[index], events[index - 1]
            count_hits += Counter(events) != counts
            bad = audit(map(json.dumps, trace))
            events[index - 1], events[index] = events[index], events[index - 1]
            trials += 1
            errors = bad["details"]
            if (bad["issues"] == 2 and [e["code"] for e in errors] == ["early_advance", "duplicate"]
                    and all(e["step"] == row["step"] for e in errors)
                    and errors[0]["event"] == index
                    and errors[0]["missing"] == [errors[1]["drone"]]):
                detected += 1
    if trials:
        print(f"same-total mutations: counts={count_hits}/{trials} audit={detected}/{trials}")
    if count_hits or detected != trials or trials != STEPS * (substeps - 1):
        raise AssertionError("unexpected detection result")


def check_case(drones: int, ctrl_hz: int, output: Path | None) -> None:
    baseline, _ = collect(drones, ctrl_hz, False)
    observed, rows = collect(drones, ctrl_hz, True)
    if not np.isfinite(observed).all() or not np.array_equal(baseline, observed):
        raise AssertionError("observation mismatch")
    header = dict(drones=drones, pyb_hz=240, ctrl_hz=ctrl_hz, steps=STEPS)
    trace = [header, *rows]
    result = audit(map(json.dumps, trace))
    if result["issues"]:
        raise AssertionError(result)
    print(f"{drones=} {ctrl_hz=} observations={observed.shape} identical=True "
          f"updates={result['updates']} advances={result['advances']} issues=0")
    if output:
        with output.open("x", encoding="utf-8") as stream:
            for record in trace:
                print(json.dumps(record), file=stream)

    check_mutations(trace, drones, 240 // ctrl_hz)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", type=Path, help="new file for the 3-drone trace")
    args = parser.parse_args()
    check_case(1, 240, None)
    check_case(3, 48, args.save)
