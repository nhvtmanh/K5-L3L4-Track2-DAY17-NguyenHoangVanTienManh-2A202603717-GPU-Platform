"""Section 2 · autoscaling policies.  YOU EDIT THIS FILE (policy_queue).

A policy is called every DECIDE_EVERY seconds with an observation and a dict it may use
as memory. It returns the number of workers it wants (the controller clamps to [MIN, MAX]).

    Obs fields:
      t            seconds since start
      waiting      tasks in the queue, not started
      running      tasks being served right now
      ready        workers that finished cold start and take work
      starting     workers still in cold start (they cost money, serve nothing)
      cpu          mean CPU utilisation of ready workers, 0..1
      cold_s       cold start of one worker, seconds (from your Section 1 result)
      capacity     tasks/s one ready worker can serve
"""
from __future__ import annotations

import math
from dataclasses import dataclass

MIN_WORKERS, MAX_WORKERS = 1, 16
DECIDE_EVERY = 5


@dataclass
class Obs:
    t: float
    waiting: int
    running: int
    ready: int
    starting: int
    cpu: float
    cold_s: float
    capacity: float


def policy_cpu(obs: Obs, mem: dict) -> int:
    """Baseline, shaped like the Kubernetes HPA: desired = ceil(current * metric / target),
    tolerance 10 %, scale-down only after the recommendation has stayed lower for 30 s."""
    target, tol, window = 0.60, 0.10, 30
    current = obs.ready + obs.starting
    ratio = obs.cpu / target
    desired = current if abs(ratio - 1) <= tol else math.ceil(current * ratio)
    hist = mem.setdefault("recs", [])
    hist.append((obs.t, desired))
    mem["recs"] = hist = [(t, d) for t, d in hist if obs.t - t <= window]
    if desired < current:
        desired = max(d for _, d in hist)
    return desired


def policy_queue(obs: Obs, mem: dict) -> int:
    current = obs.ready + obs.starting
    capacity = max(obs.capacity, 1e-9)
    backlog = obs.waiting + obs.running

    # Estimate incoming workload.
    previous = mem.get("previous")

    if previous is None:
        arrival_rate = backlog / DECIDE_EVERY
    else:
        dt = max(obs.t - previous["t"], 1e-9)

        served = min(
            previous["backlog"],
            previous["ready"] * capacity * dt,
        )

        estimated_arrivals = max(
            0.0,
            backlog - previous["backlog"] + served,
        )

        arrival_rate = estimated_arrivals / dt

    # Smooth the estimated arrival rate.
    previous_rate = mem.get("arrival_rate", arrival_rate)
    arrival_rate = 0.5 * arrival_rate + 0.5 * previous_rate

    mem["arrival_rate"] = arrival_rate
    mem["previous"] = {
        "t": obs.t,
        "backlog": backlog,
        "ready": obs.ready,
    }

    # Estimate capacity demand.
    horizon = max(float(DECIDE_EVERY), obs.cold_s)

    backlog_at_ready = max(
        0.0,
        obs.waiting
        + (arrival_rate - obs.ready * capacity) * obs.cold_s,
    )

    required_rate = arrival_rate + backlog_at_ready / horizon

    desired = math.ceil(required_rate / capacity)
    desired = max(MIN_WORKERS, min(MAX_WORKERS, desired))

    # Scale up immediately.
    if desired > current:
        mem.pop("down_since", None)
        return desired

    # Delay scale-down to avoid repeated cold starts.
    if desired < current:
        if obs.waiting > 0 or obs.starting > 0:
            mem.pop("down_since", None)
            return current

        down_since = mem.setdefault("down_since", obs.t)
        stabilization = max(15.0, obs.cold_s)

        if obs.t - down_since >= stabilization:
            mem.pop("down_since", None)
            return desired

        return current

    mem.pop("down_since", None)
    return current


POLICIES = {"cpu": policy_cpu, "queue": policy_queue}
