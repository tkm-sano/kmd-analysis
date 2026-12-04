"""A three-trial wave using the exact registered Q-v7 branch and publication entry points."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures import wait, FIRST_COMPLETED
from functools import partial
from multiprocessing import get_context
from pathlib import Path
from time import monotonic_ns
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (ROOT, OUT, Q, Q_SHA, SCALES, children_cpu_ns, check_runtime,
                    cpu_topology, dump, existing_worker_samples, pins, read, require, sample, sha, snapshot)

QAOA = None


def worker(out, arm, case, b, cpu):
    name = f"{case['scale']}_T000"
    prefix = out/"observer"/f"{name}_b{b}"
    os.sched_setaffinity(0, {cpu})
    dump(prefix.with_suffix(".pid.json"), {"pid": os.getpid(), "cpu": cpu})
    details = None
    if arm == "measured":
        from probes import q_hooks, Meter
        details = Meter()
        q_hooks(QAOA, details)
    started = snapshot()
    if details is None:
        QAOA.worker(out, case, b, cpu)
    else:
        with details.span("unclassified", "registered_branch"):
            QAOA.worker(out, case, b, cpu)
    finished = snapshot()
    dump(prefix.with_suffix(".process.json"), dict(pid=os.getpid(), cpu=cpu, start_ns=started[0],
         end_ns=finished[0], cpu_ns=finished[1]-started[1], start_cpu_ns=started[1], end_cpu_ns=finished[1]))
    if details is not None:
        details.save(prefix.with_suffix(".events.json"))
    return name, b


def q_wave(arm):
    global QAOA
    check_runtime("3.12.11")
    _, design = pins()
    sys.path.insert(0, str(ROOT/"scripts/qaoa_postrouting_20261201"))
    import formal_v7_common_reception as q
    QAOA = q
    prior = q.v6.checked_sources()
    require(q.formal.registration(prior)["configuration"] == design["configuration"], "registered branch search")
    out = OUT / f"Q-{arm}"
    out.mkdir()
    observer = out/"observer"
    observer.mkdir()
    plan = read(OUT/"experiment_manifest.json")["Q"]
    policy = design["policy"]
    cpus = plan["worker_cpu_by_scale"]
    require(plan["policy"] == policy and plan["design_sha256"] == Q_SHA, "Q pilot lock")
    cases = {c["scale"]: c for c in design["configuration"]["cases"] if c["ordinal"] == 0}
    require(tuple(cases) == SCALES and cases == plan["cases"], "registered cases")
    received, complete, pids, memory = {}, {}, {}, []
    stop_cpu = None
    meter = None
    with q.batch.resources.acquire(OUT, sha(OUT/"experiment_manifest.json"), policy,
                                   "stage2-resource-pilot", f"Q-{arm}", python_flags=("-I", "-B")):
        if arm == "measured":
            from probes import Meter, q_parent_hooks
            meter = Meter()
            q_parent_hooks(q, meter)
        before_child = children_cpu_ns()
        wave_start = snapshot()
        with ProcessPoolExecutor(max_workers=12, mp_context=get_context("fork")) as pool:
            futures = {}
            for scale, case in cases.items():
                name = f"{scale}_T000"
                q.batch.path_for(out, 2, case).mkdir(parents=True)
                received[name] = snapshot()[0]
                for b, cpu in enumerate(cpus[scale]):
                    futures[pool.submit(worker, out, arm, case, b, cpu)] = name, b, scale
            pending = set(futures)
            while pending:
                tick = monotonic_ns()
                alive = {}
                for future in pending:
                    name, b, _ = futures[future]
                    slot = name, b
                    if slot not in pids and (marker := observer/f"{name}_b{b}.pid.json").exists():
                        pids[slot] = read(marker)["pid"]
                    alive[slot] = pids.get(slot)
                # Keep the common active set in slots and include retained idle pool workers
                # in measured wave-tree RSS, with a separate scope from baseline.
                observed_pids = pids.values() if arm == "measured" else (p for p in alive.values() if p is not None)
                rec = sample([os.getpid(), *observed_pids])
                rec["slots"] = [{"trial": name, "branch": b, "pid": pid} for (name,b),pid in alive.items()]
                memory.append(rec)
                done, pending = wait(pending, timeout=max(0, 0.25-(monotonic_ns()-tick)/1e9),
                                     return_when=FIRST_COMPLETED)
                for job in done:
                    name, b = job.result()
                    scale = futures[job][2]
                    complete.setdefault(name, {"completed": []})["completed"].append(b)
                    state = complete[name]
                    if len(state["completed"]) == 4:
                        start = snapshot()
                        if meter is None:
                            selected = q.batch.publish_trial(out, 2, cases[scale])
                        else:
                            with meter.context(name), meter.span("unclassified", "registered_publication"):
                                selected = q.batch.publish_trial(out, 2, cases[scale])
                        end = snapshot()
                        state.update(publish_start_ns=start[0], end_ns=end[0], dedicated_parent_cpu_ns=end[1]-start[1],
                                     selected_branch=selected["branch"], receive_ns=received[name])
                        print(f"{arm} {name} published", flush=True)
        finished = snapshot()
        stop_cpu = children_cpu_ns()
    dump(out/"wave.json", dict(start_ns=wave_start[0], end_ns=finished[0], parent_pid=os.getpid(),
         parent_cpu_ns=finished[1]-wave_start[1], children_cpu_ns=stop_cpu-before_child,
         load_at_end=existing_worker_samples(), complete=complete))
    dump(out/"rss.json", memory)
    if meter is not None:
        meter.save(observer/"parent.events.json")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=("baseline", "measured"))
    q_wave(parser.parse_args().arm)
