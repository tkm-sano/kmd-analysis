"""In-memory observation overlays. The pinned scientific files are not edited."""
from contextlib import contextmanager
from fractions import Fraction
from functools import wraps
from hashlib import sha256
import json
import sys

from common import SUPPLEMENT, dump, snapshot
sys.path.append(str(SUPPLEMENT))
from timing import Probe, instrument


class Meter:
    def __init__(self):
        self.stack = []
        self.events = []
        self.trace = []
        self.trial = None
        self.iteration = None
        self.circuits = self.shots = 0
        self.observer_cpu = self.observer_wall = 0

    @contextmanager
    def context(self, trial):
        previous, self.trial = self.trial, trial
        try:
            yield
        finally:
            self.trial = previous

    @contextmanager
    def checkpoint(self, iteration):
        previous, self.iteration = self.iteration, iteration + 1
        try:
            yield
        finally:
            self.iteration = previous

    @contextmanager
    def span(self, phase, operation):
        first = snapshot()
        parent = self.stack[-1] if self.stack else None
        row = dict(phase=phase, operation=operation, trial=self.trial, iteration=self.iteration,
                   inside_cpu_ns=0, inside_wall_ns=0)
        self.stack.append(row)
        started = snapshot()
        self.observer_wall += started[0]-first[0]
        self.observer_cpu += started[1]-first[1]
        try:
            yield row
        finally:
            stopped = snapshot()
            self.stack.pop()
            wall, cpu = stopped[0]-started[0], stopped[1]-started[1]
            row.update(start_ns=started[0], end_ns=stopped[0], end_cpu_clock_ns=stopped[1],
                       wall_ns=wall, cpu_ns=cpu, exclusive_wall_ns=wall-row.pop("inside_wall_ns"),
                       exclusive_cpu_ns=cpu-row.pop("inside_cpu_ns"))
            if parent is not None:
                parent["inside_wall_ns"] += wall
                parent["inside_cpu_ns"] += cpu
            self.events.append(row)
            end = snapshot()
            overhead = end[0]-stopped[0], end[1]-stopped[1]
            self.observer_wall += overhead[0]
            self.observer_cpu += overhead[1]

    def wrap(self, function, phase):
        @wraps(function)
        def observed(*args, **kwargs):
            with self.span(phase, function.__name__):
                return function(*args, **kwargs)
        return observed

    def at_sample(self, count, phase=None):
        self.circuits += 1
        self.shots += count
        self.stack[-1].update(circuit_evaluations=1, sample_shots=count, sampling_phase=phase)

    def mark(self, phase, **fields):
        start = snapshot()
        self.trace.append(dict(
            trial=self.trial, iteration=self.iteration, stage=phase, at_ns=start[0], cpu_clock_ns=start[1],
            circuits=self.circuits, shots=self.shots, **fields))
        end = snapshot()
        self.observer_wall += end[0]-start[0]
        self.observer_cpu += end[1]-start[1]

    def candidate(self, record, plan=None):
        self.mark("reception_evaluation", record=dict(record), plan=plan)

    def cp_candidate(self, callback, stage, d, w, units, x, calls):
        started = snapshot()
        # Read the existing callback response; no callbacks or solves are added.
        pairs = [(s, r) for (s, r), var in x.items() if callback.Value(var)]
        signature = sha256(json.dumps([pairs, [callback.Value(c) for c in calls]]).encode()).hexdigest()
        fields = dict(objective_stage=stage, search_count=callback.count, assignment_sha256=signature,
                      cp_D_exact=str(Fraction(callback.Value(d), units.scale_per_m*1000)),
                      cp_W_seconds=callback.Value(w), candidate_class="CP_internal_feasible")
        finished = snapshot()
        self.observer_wall += finished[0]-started[0]
        self.observer_cpu += finished[1]-started[1]
        self.mark("cp_sat_callback", **fields)

    def save(self, path):
        # Quality derivatives use only the already evaluated plan and run after the boundary.
        for record in self.trace:
            if (plan := record.pop("plan", None)) is not None:
                record.update(D_exact=plan["D_exact"], W_seconds=plan["W_total_s"],
                              activity_seconds=activity(plan), physical_hash=plan["physical_hash"])
        dump(path, dict(stages=self.events, trace=self.trace, overhead_cpu_ns=self.observer_cpu,
                        overhead_wall_ns=self.observer_wall))


def activity(plan):
    return (sum(t["return_s"]-t["departure_s"]+t["loading_s"]+t["waiting_s"] for t in plan["trips"]) -
            sum(b["end_s"]-b["start_s"] for b in plan["breaks"] if b["trip_no"] is not None))


def q_hooks(q, meter):
    from kmd_toc.iterative_v3 import quantum

    instrument(quantum, "run", meter, [
        Probe("classical_local_prepare", "manifest=dict"),
        Probe("classical_cobyla", "fit=minimize"),
        Probe("mps_sample", "w=max(1,(problem.n-1)", "counts=sector.sample", within="execute",
              action="_economic_meter.at_sample(count,phase)"),
        Probe("classical_objective", "if sum(counts.values())", "objective=math.fsum", within="execute"),
        Probe("classical_decode", "chosen=sorted", "candidates=["),
        Probe("classical_sdk_record", "structure=["),
        Probe("mps_diagnostics", "if 'measurement_seeds' in settings:", within="execute"),
    ])
    instrument(quantum, "evolve", meter, [
        Probe("mps_initialization", "m=sector.SectorMPS"),
        Probe("mps_prepare_and_evolve", "m.prepare_sweep()", "for layer in range(2)"),
        Probe("mps_diagnostics", "expected=Counter", "if actual!=expected"),
        Probe("mps_state", "state=m.state()"),
        Probe("mps_diagnostics", "if not math.isfinite"),
    ])
    quantum.evolve = meter.wrap(quantum.evolve, "mps_other")
    quantum.sdk_circuit = meter.wrap(quantum.sdk_circuit, "classical_sdk_circuit")
    for name in ("atomic", "dump", "read"):
        setattr(quantum, name, meter.wrap(getattr(quantum, name), "classical_io"))
    q.batch.KERNELS[2] = meter.wrap(quantum.run, "local_quantum_call_other")

    search = q.search
    instrument(search, "generate_routes", meter, [
        Probe("", "for iteration in range", context="iteration"),
        Probe("classical_reallocation", "state = route_view", "if len(moves) > 2:"),
        Probe("classical_local_target", "source, targets"),
        Probe("classical_route_candidate", "return dict(route_hash=signature", within="record"),
        Probe("classical_route_selection", "winner = min(", "history.append(entry)",
              action="_economic_meter.mark('distance_iteration', record=entry)"),
        Probe("classical_route_selection", "encoded_result = encoding.encode",
              action="_economic_meter.mark('distance_phase_end', route_hash=current_hash, distance_tenths_m=current_score)"),
    ])
    search.proposals = meter.wrap(search.proposals, "classical_reallocation")
    search.expand = meter.wrap(search.expand, "classical_rebuild_route")
    search.build = meter.wrap(search.build, "classical_numeric_representation")
    # compare_ranked_sizes patches the local_target endpoint; measure the statement above
    # so that both the ranked and fallback selectors are included.
    search.generate_routes = meter.wrap(search.generate_routes, "classical_route_stage_other")
    instrument(q, "complete", meter, [
        Probe("classical_schedule_route_choices", "keys = v6.route_keys", "routes = {key:"),
        Probe("classical_reception_evaluation_and_rank", "try:", within="evaluate",
              action="_economic_meter.candidate(record, plan if record['status']=='FEASIBLE' else None)"),
    ])
    q.complete = meter.wrap(q.complete, "classical_completion_other")
    q.model.evaluate = meter.wrap(q.model.evaluate, "classical_common_evaluation")
    for module, name in ((q.methods,"call_move"),(q.methods,"work_calls"),(q.replay,"reception_options")):
        setattr(module, name, meter.wrap(getattr(module,name), "classical_reception_candidates"))
    instrument(search, "run_branch", meter, [
        Probe("classical_optimization_boundary", "start = time.monotonic()",
              action="_economic_meter.mark('optimization_start', plan=base)"),
    ])
    q.batch.single.run_branch = search.run_branch
    q.batch.single.classical_reference.independent = meter.wrap(q.batch.single.classical_reference.independent,
                                                                "classical_validation")
    for module in (search, q.batch, q.batch.single, q.formal.ranked):
        for name in ("dump", "read"):
            if hasattr(module, name):
                setattr(module, name, meter.wrap(getattr(module, name), "classical_io"))


def q_parent_hooks(q, meter):
    instrument(q.batch, "publish_trial", meter, [
        Probe("classical_validation", "results=[verify_branch_record"),
        Probe("classical_final_selection", "best=min(", "plan=results[best]",
              action="_economic_meter.mark('final_selection', plan=plan, chosen_branch=best)"),
        Probe("classical_validation", "single.classical_reference.independent"),
        Probe("classical_publication", 'target=home/"plan.json"', 'dump(home/"TRIAL.json"'),
    ])


def or_hooks(pilot, meter):
    from kmd_toc.common_initial_v1 import engines
    from kmd_toc.iterative_d3 import overlay

    build = overlay.build_function

    def observe_generated(module, name, edits):
        if module is engines and name == "routing_from_initial":
            edits = [*edits,
                ("    solution=routing.SolveFromAssignmentWithParameters(assignment,q)",
                 "    with _stage2_meter.span('routing_native','native_Routing'):\n"
                 "        solution=routing.SolveFromAssignmentWithParameters(assignment,q)"),
                ("    generated=unpack(solution) if solution else []\n    pool=sorted(set(r for r in [*initial,*generated] if r))",
                 "    with _stage2_meter.span('routing_pool','route_pool_deduplication'):\n"
                 "        generated=unpack(solution) if solution else []\n"
                 "        pool=sorted(set(r for r in [*initial,*generated] if r))\n"
                 "    _stage2_meter.mark('routing_end', search_count=budget.checks, routing_cost=solution.ObjectiveValue() if solution else None, generated=generated)")]
            module._stage2_meter = meter
        return build(module, name, edits)

    overlay.build_function = observe_generated
    pilot.methods.routing_pool = meter.wrap(pilot.methods.routing_pool,"routing_other")
    instrument(pilot.cp, "solve", meter, [
        Probe("cp_sat_native", "status=solver.Solve"),
        Probe("cp_sat_callback_observation", "self.count+=1", within="on_solution_callback",
              action="_economic_meter.cp_candidate(self,stage_id,D,W,units,x,calls)"),
        Probe("cp_sat_stage_summary", "info['objective_exact_integer']=value",
              action="_economic_meter.mark('cp_sat_stage_end', stage_receipt=dict(info))"),
    ])
    pilot.cp.solve = meter.wrap(pilot.cp.solve,"cp_sat_other")
    original = pilot.cp.evaluate

    def measure_physical(*args, **kwargs):
        with meter.span("common_evaluation","grouped_evaluate"):
            plan = original(*args, **kwargs)
            meter.mark("common_evaluation_end", plan=plan)
            return plan

    pilot.cp.evaluate = measure_physical
    instrument(pilot, "worker", meter, [
        Probe("input_io", 'base=read(out/case["scale"]'),
        Probe("optimization_boundary", "start,cpu=time.monotonic()",
              action="_economic_meter.mark('optimization_start', plan=base)"),
        Probe("final_selection", "chosen=min((base,plan)",
              action="_economic_meter.mark('final_selection', plan=chosen)"),
    ])
    pilot.publish = meter.wrap(pilot.publish, "publication_io")
    pilot.dump = meter.wrap(pilot.dump, "publication_io")
