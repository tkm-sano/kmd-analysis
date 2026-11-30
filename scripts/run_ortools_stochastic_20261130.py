#!/usr/bin/env python3
"""Run the added stochastic GLS condition against the exact v7 grouped inputs."""
import argparse
import csv
from fractions import Fraction
import hashlib
import json
import multiprocessing as mp
import os
from pathlib import Path
import resource
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs/ortools_stochastic_20261130"
DEFAULT_V7 = ROOT / "output/iterative_d3/formal_J30_grouped_v7_20261126"
THREADS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
           "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")


def file_hash(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("x") as f:
            json.dump(value, f, indent=2, allow_nan=False)
            f.write("\n")
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def pin(path, sha):
    if file_hash(path) != sha:
        raise ValueError(f"Hash mismatch: {path}")


def seed_rows(cfg):
    seen = set()
    for stage, count in cfg["outer_trials"].items():
        for scale in cfg["scales"]:
            for outer in range(count):
                for branch in range(cfg["branches"]):
                    row = dict(stage=stage, scale=scale, outer=outer, branch=branch)
                    for purpose in ("routing", "operator"):
                        nonce = 0
                        while True:
                            material = f"{cfg['version']}:{stage}:{scale}:{outer}:{branch}:{purpose}:{nonce}"
                            seed = 1 + int.from_bytes(hashlib.sha256(material.encode()).digest()[:8], "big") % 2147483646
                            if seed not in seen:
                                break
                            nonce += 1
                        seen.add(seed)
                        row[f"{purpose}_seed"] = seed
                    yield row


def load_registration(v7, view, cfg):
    source = v7 / "MANIFEST.json"
    pin(source, cfg["formal_v7_manifest_sha256"])
    m = read(source)
    for name, sha in m["registration_hashes"].items():
        pin(v7 / name, sha)
    pins = m["code_hashes"] | read(v7 / "MIRROR_BINDING.json")["additional_dependencies"]
    for name, sha in pins.items():
        pin(view / name, sha)
    # Imports must see exactly the pinned executable sources.
    present = {str(path.relative_to(view)) for path in view.rglob("*") if path.is_file() or path.is_symlink()}
    if present != set(pins) or any((view / path).is_symlink() for path in present):
        raise ValueError("Unexpected files in frozen execution view")
    for name, sha in m["input_hashes"].items():
        pin(name, sha)
    for scale in cfg["scales"]:
        pin(v7 / scale / "B/plan.json", m["fixed_initials"][scale]["plan_sha256"])
    sys.path[:0] = [str(view / "scripts"), str(view / "src")]
    return m


def independent(problem, plan, duty):
    from audit_grouped_loading_v2 import independently_build
    from kmd_toc.grouped_loading_v2 import recheck

    jobs = independently_build(problem, plan)
    berths = {b.berth_id: (b.opening_s, b.closing_s) for b in problem.berths}
    recheck.recheck(plan, jobs, berths, duty, problem.rest_options, problem.depot.depot_id)
    d = sum(job.distance_km for job in jobs.values())
    w = sum(t["load_start_s"] - t["actual_reception_s"] for t in plan["trips"])
    if (Fraction(plan["D_exact"]), Fraction(plan["W_exact"])) != (d, Fraction(w, 60)):
        raise ValueError("Independent distance or wait differs")
    if (plan["active_trips"], plan["active_vehicles"], plan["parcels"]) != (
            len(jobs), len({vehicle for vehicle, _ in jobs}), sum(s.demand for s in problem.stops)):
        raise ValueError("Independent inventory differs")


def native_search(problem, slots, cfg, seeds, limit):
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2
    from kmd_toc.termination_v1.work import CheckBudget

    manager = pywrapcp.RoutingIndexManager(len(problem.stops) + 1, len(slots), 0)
    model_parameters = pywrapcp.DefaultRoutingModelParameters()
    model_parameters.solver_parameters.profile_local_search = True
    routing = pywrapcp.RoutingModel(manager, model_parameters)
    solver = routing.solver()
    idx = manager.IndexToNode
    distance = problem.od.distance_m
    cost = routing.RegisterTransitCallback(lambda a, b: int(round(float(distance[idx(a), idx(b)]) * 10)))
    routing.SetArcCostEvaluatorOfAllVehicles(cost)
    demand = routing.RegisterUnaryTransitCallback(lambda a: int(idx(a) != 0))
    routing.AddDimensionWithVehicleCapacity(demand, 0, [60] * len(slots), True, "Capacity")

    q = pywrapcp.DefaultRoutingSearchParameters()
    q.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    q.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    q.ClearField("time_limit")
    q.ClearField("lns_time_limit")
    q.use_cp_sat = 2
    q.use_generalized_cp_sat = False
    q.fallback_to_cp_sat_size_threshold = 0
    solver.ReSeed(seeds["routing_seed"])
    next_vars = [routing.NextVar(i) for i in range(routing.Size())]
    operators = [solver.Operator(next_vars, getattr(solver, name)) for name in cfg["custom_operator"]]
    randomized = solver.RandomConcatenateOperators(operators, seeds["operator_seed"])
    routing.AddLocalSearchOperator(solver.NeighborhoodLimit(randomized, cfg["custom_neighbors_per_incumbent"]))
    budget = CheckBudget(limit)
    routing.AddSearchMonitor(solver.CustomLimit(budget))

    def unpack(value):
        result = []
        for v in range(len(slots)):
            at = routing.Start(v)
            path = []
            while not routing.IsEnd(at):
                if idx(at):
                    path.append(idx(at))
                at = value(at)
            result.append(tuple(path))
        return tuple(result)

    class Trace(pywrapcp.SearchMonitor):
        def __init__(self):
            super().__init__(solver)
            self.deltas = []
            self.proposed = 0
            self.local_optima = 0

        def AcceptDelta(self, delta, deltadelta):
            self.proposed += 1
            if len(self.deltas) < cfg["native_deltas_recorded_per_branch"]:
                container = delta.IntVarContainer()
                changes = []
                for i in range(container.Size()):
                    item = container.Element(i)
                    changes.append((item.Var().Name(), item.Min(), item.Max(), item.Activated()))
                self.deltas.append(sorted(changes))
            return True

        def LocalOptimum(self):
            self.local_optima += 1
            return False

    monitor = Trace()
    routing.AddSearchMonitor(monitor)
    routing.CloseModelWithParameters(q)
    assignment = routing.ReadAssignmentFromRoutes([list(route) for route in slots], True)
    if assignment is None or unpack(lambda i: assignment.Value(next_vars[i])) != slots:
        raise ValueError("Routing altered or rejected the fixed initial slot assignment")
    accepted = []
    assignments = {}

    def record():
        routes = unpack(lambda i: next_vars[i].Value())
        key = digest(routes)
        accepted.append(dict(route_hash=key, check=budget.checks, routing_cost=routing.CostVar().Value()))
        assignments.setdefault(key, routes)

    routing.AddAtSolutionCallback(record)
    solution = routing.SolveFromAssignmentWithParameters(assignment, q)
    if solution is None or not accepted or accepted[0]["route_hash"] != digest(slots):
        raise ValueError("GLS did not start at the fixed initial slot routes")
    final_routes = unpack(lambda i: solution.Value(next_vars[i]))
    if not budget.reached and routing.status() != routing_enums_pb2.RoutingSearchStatus.ROUTING_OPTIMAL:
        raise ValueError("GLS limits were not reached and native search did not prove an optimum")
    return assignments, final_routes, dict(
        initial_route_hash=digest(slots), returned_route_hash=digest(final_routes),
        checks=budget.checks, check_limit=budget.limit, limit_acknowledgements=budget.acknowledgements,
        stop_reason="check_limit" if budget.reached else "routing_optimal",
        status=routing.status(), native_proposed_deltas=monitor.proposed, local_optima=monitor.local_optima,
        native_accepted_neighbors=solver.AcceptedNeighbors(), native_solutions=solver.Solutions(),
        accepted=accepted, delta_prefix=monitor.deltas, profile=solver.LocalSearchProfile())


def search(problem, base, duty, cfg, seeds, check_limit):
    from kmd_toc.grouped_loading_v2 import methods, model
    from kmd_toc.iterative_v3.io import decode_routes

    base_routes = decode_routes(base["routes"])
    slot_keys = [(v.vehicle_id, trip) for v in problem.vehicles for trip in (1, 2)]
    indices = {node: i for i, node in enumerate(problem.od.ids)}
    slots = tuple(tuple(indices[n] for n in base_routes.get(key, ())) for key in slot_keys)
    start_calls = tuple(base["calls_s"])
    replay = model.evaluate(problem, base_routes, start_calls, duty)
    if replay["physical_hash"] != base["physical_hash"]:
        raise ValueError("Common evaluator does not reproduce the fixed initial plan")
    independent(problem, base, duty)
    assignments, final_routes, native = native_search(problem, slots, cfg, seeds, check_limit)
    best = base
    attempts, seen = [], {(native["initial_route_hash"], start_calls)}
    branch_id = seeds["branch"]

    def evaluate(kind, route_hash, routes, calls):
        nonlocal best
        key = (route_hash, tuple(calls))
        if key in seen:
            return
        seen.add(key)
        row = dict(kind=kind, route_hash=route_hash, calls=list(calls))
        attempts.append(row)
        try:
            plan = model.evaluate(problem, routes, calls, duty)
        except model.ScheduleError as err:
            row.update(status="INFEASIBLE", reason=str(err), adopted=False)
            return
        adopted = model.candidate_key(plan, base, branch_id=branch_id) < model.candidate_key(
            best, base, initial=best is base, branch_id=branch_id)
        row.update(status="FEASIBLE", adopted=adopted, physical_hash=plan["physical_hash"],
                   D_exact=plan["D_exact"], W_exact=plan["W_exact"])
        if adopted:
            best = plan

    for i in range(cfg["reception_moves_per_branch"]):
        calls = methods.call_move(problem, base_routes, best["calls_s"], i)
        evaluate("initial_reception", native["initial_route_hash"], base_routes, calls)
    timing_calls = tuple(best["calls_s"])

    # Use complete native assignments, including the returned best. The
    # remaining slots in the budget are distributed across the observed path.
    route_candidates = {key: rs for key, rs in assignments.items() if rs != slots}
    if final_routes != slots:
        route_candidates.setdefault(digest(final_routes), final_routes)
    native_budget = cfg["max_physical_evaluations_per_branch"] - cfg["reception_moves_per_branch"]
    count = native_budget // 2
    selected = list(route_candidates)
    if len(selected) > count:
        endpoint = digest(final_routes)
        remaining = [key for key in selected if key != endpoint]
        cap = count - int(endpoint in route_candidates)
        selected = [remaining[i * (len(remaining) - 1) // max(1, cap - 1)] for i in range(cap)]
        if endpoint in route_candidates:
            selected.append(endpoint)
    for key in selected:
        routes = {slot: tuple(problem.od.ids[i] for i in rs)
                  for slot, rs in zip(slot_keys, route_candidates[key]) if rs}
        calls = methods.work_calls(problem, routes, duty["loading_s"])
        evaluate("routing_with_initial_calls", key, routes, start_calls)
        evaluate("routing_with_reception", key, routes, timing_calls if calls == start_calls else calls)

    if len(attempts) > cfg["max_physical_evaluations_per_branch"]:
        raise ValueError("Exceeded the registered physical candidate budget")
    independent(problem, best, duty)
    return best, dict(initial_physical_hash=base["physical_hash"], native=native, candidates=attempts,
        completion_attempts=len(attempts), feasible=sum(a["status"] == "FEASIBLE" for a in attempts),
        adopted=sum(a["adopted"] for a in attempts), B_retained=best is base, shots=0,
        D_exact=best["D_exact"], W_exact=best["W_exact"], physical_hash=best["physical_hash"])


def branch_job(v7, target, m, cfg, seeds, cpu):
    os.sched_setaffinity(0, {cpu})
    from kmd_toc.duty_break_v1.policy import load_policy
    from kmd_toc.iterative_v3.io import load_problem

    started, cpu_started = time.monotonic(), time.process_time()
    case = next(case for case in m["cases"] if case["scale"] == seeds["scale"])
    problem = load_problem(case["input"], m["configuration"]["rest_options"])
    if (problem.fingerprint, problem.od.fingerprint) != (case["problem_hash"], case["od_hash"]):
        raise ValueError("Problem or OD fingerprint differs from v7")
    if [len(problem.stops), len(problem.vehicles), len(problem.berths)] != cfg["scales"][seeds["scale"]]:
        raise ValueError("Unexpected problem dimensions")
    duty = load_policy() | {"loading_s": m["grouped_conditions"]["loading_s"]}
    base = read(v7 / seeds["scale"] / "B/plan.json")
    if problem.od.ids[0] != problem.depot.depot_id or any(s.demand != 1 for s in problem.stops):
        raise ValueError("Native model requires the v7 depot and one unit per stop")
    c = m["classical_configuration"]["C"]
    total = max(c["minimum_search_limit_checks"], c["search_limit_checks_per_stop"] * len(problem.stops))
    limit, remainder = divmod(total, cfg["branches"])
    plan, report = search(problem, base, duty, cfg, seeds, limit + int(seeds["branch"] < remainder))
    target.mkdir()
    write(target / "plan.json", plan)
    write(target / "RESULT.json", report | dict(seeds=seeds, cpu=cpu, pid=os.getpid(),
        cpu_affinity=sorted(os.sched_getaffinity(0)), cpu_s=time.process_time() - cpu_started,
        wall_s=time.monotonic() - started, rss_MiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        plan_sha256=file_hash(target / "plan.json")))


def by_trial(rows, stage):
    grouped = {}
    for row in rows:
        if row["stage"] == stage:
            grouped.setdefault((row["scale"], row["outer"]), []).append(row)
    return grouped


def execute(output, v7, m, cfg, rows, stage, cpu_groups):
    from run_grouped_loading_v2 import selected

    trials = by_trial(rows, stage)
    # Interleave scales so each wave exposes the three workload sizes.
    schedule = sorted(trials, key=lambda key: (key[1], key[0]))
    for offset in range(0, len(schedule), len(cpu_groups)):
        wave = []
        for (scale, outer), cpus in zip(schedule[offset:offset + len(cpu_groups)], cpu_groups):
            folder = output / f"{scale}_T{outer:03d}"
            if (folder / "RESULT.json").is_file():
                continue
            folder.mkdir(exist_ok=True)
            started = time.monotonic()
            processes = []
            for seeds, cpu in zip(trials[scale, outer], cpus):
                target = folder / f"branch_{seeds['branch']}"
                if (target / "RESULT.json").is_file():
                    continue
                if target.exists():
                    target.rename(target.with_name(f"{target.name}.interrupted.{time.time_ns()}"))
                process = mp.Process(target=branch_job, args=(v7, target, m, cfg, seeds, cpu))
                process.start()
                processes.append(process)
            wave.append((folder, scale, outer, processes, started))
        for folder, scale, outer, processes, started in wave:
            for process in processes:
                process.join()
            errors = [process.exitcode for process in processes if process.exitcode != 0]
            if errors:
                raise RuntimeError(f"Branch failed {folder}: {errors}")
            base = read(v7 / scale / "B/plan.json")
            branches = []
            for seeds in trials[scale, outer]:
                target = folder / f"branch_{seeds['branch']}"
                data = read(target / "RESULT.json")
                if data["seeds"] != seeds or data["initial_physical_hash"] != base["physical_hash"]:
                    raise ValueError("Branch identity mismatch")
                pin(target / "plan.json", data["plan_sha256"])
                branches.append(data)
            plan, winner = selected(folder, "C_stochastic", base)
            if (folder / "plan.json").exists():
                if read(folder / "plan.json") != plan:
                    raise ValueError("Interrupted selection differs")
            else:
                write(folder / "plan.json", plan)
            write(folder / "RESULT.json", dict(scale=scale, outer=outer, stage=stage, winner=winner,
                status="NORMAL_COMPLETE", physical_hash=plan["physical_hash"], D_exact=plan["D_exact"],
                W_exact=plan["W_exact"], B_retained=plan["physical_hash"] == base["physical_hash"],
                plan_sha256=file_hash(folder / "plan.json"), wave_elapsed_s=time.monotonic() - started,
                max_branch_wall_s=max(r["wall_s"] for r in branches),
                sum_branch_cpu_s=sum(r["cpu_s"] for r in branches),
                max_branch_rss_MiB=max(r["rss_MiB"] for r in branches),
                sum_branch_peak_rss_MiB_upper_bound=sum(r["rss_MiB"] for r in branches),
                native_checks=sum(r["native"]["checks"] for r in branches),
                completion_attempts=sum(r["completion_attempts"] for r in branches)))
            print(folder.name, winner, plan["D_exact"], plan["W_exact"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("seeds", "pilot", "formal"))
    parser.add_argument("--v7", type=Path, default=DEFAULT_V7)
    parser.add_argument("--view", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--cpus", default="")
    parser.add_argument("--freeze", type=Path)
    args = parser.parse_args()
    cfg = read(CONFIG / "protocol.json")
    rows = list(seed_rows(cfg))
    if args.stage == "seeds":
        writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        return
    if not args.output or not args.cpus:
        parser.error("specify --output and --cpus")
    os.environ.update(dict.fromkeys(THREADS, "1"))
    import ortools
    if ortools.__version__ != cfg["ortools"]:
        raise ValueError("Use the registered OR-Tools version")
    v7 = args.v7.resolve()
    destination = args.output.resolve()
    if destination.is_relative_to(v7) or v7.is_relative_to(destination):
        raise ValueError("Use a new, separate experiment output")
    cpus = [int(cpu) for cpu in args.cpus.split(",")]
    if len(cpus) % cfg["branches"] or len(set(cpus)) != len(cpus) or not set(cpus) <= os.sched_getaffinity(0):
        raise ValueError("Provide four distinct allowed CPUs per concurrent trial")
    topology = [Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list").read_text().strip() for cpu in cpus]
    if len(set(topology)) != len(cpus):
        raise ValueError("Choose distinct physical CPU cores")
    registration = {name: file_hash(path) for name, path in {
        "protocol": CONFIG / "protocol.json", "seeds": CONFIG / "seeds.csv",
        "implementation": Path(__file__)}.items()}
    with (CONFIG / "seeds.csv").open() as f:
        expected = [{k: str(v) for k, v in row.items()} for row in rows]
        if list(csv.DictReader(f)) != expected:
            raise ValueError("Seed table differs from the registered derivation")
    if args.stage == "formal":
        if args.freeze is None:
            parser.error("formal execution requires the post-pilot --freeze receipt")
        freeze = read(args.freeze)
        if freeze["registration"] != registration or freeze["pilot_decision"] != "PASS":
            raise ValueError("Formal freeze does not match the registered implementation and pilot")
        pin(args.freeze.parent / "PILOT_VALIDATION.json", freeze["pilot_validation_sha256"])
    view = (args.view or Path(read(v7 / "MANIFEST.json")["execution_view"])).resolve()
    m = load_registration(v7, view, cfg)
    destination.mkdir(parents=True, exist_ok=True)
    import fcntl
    with (destination / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        entry = destination / "REGISTRATION.json"
        data = dict(stage=args.stage, registration=registration, v7=cfg["formal_v7_manifest_sha256"],
                    cpus=cpus, ortools=ortools.__version__,
                    freeze_sha256=file_hash(args.freeze) if args.freeze else None)
        if entry.exists() and read(entry) != data:
            raise ValueError("This output is registered to different settings")
        if not entry.exists():
            write(entry, data)
        cpu_groups = [cpus[i:i + cfg["branches"]] for i in range(0, len(cpus), cfg["branches"])]
        execute(destination, v7, m, cfg, rows, args.stage, cpu_groups)


if __name__ == "__main__":
    main()
