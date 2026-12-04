"""QAOA route search followed by the unchanged stochastic OR-Tools completion."""
from dataclasses import asdict
from fractions import Fraction
from functools import lru_cache
from unittest.mock import patch
import random
import time

import run_ortools_stochastic_20261130 as classical_reference
from kmd_toc.grouped_loading_v2 import model
from kmd_toc.grouped_loading_v2.methods import route_view
from kmd_toc.grouped_loading_v2.search import generate
from kmd_toc.iterative_d3.operators import local_target, proposals, selected_quantum
from kmd_toc.iterative_d3.rng_v2 import call_seeds
from kmd_toc.iterative_v3.io import decode_routes, dump, encode_routes, read
from kmd_toc.iterative_v3.order import build, expand
from kmd_toc.iterative_v3.reallocation import valid_structure


class RouteEncoding:
    def __init__(self, problem):
        self.slots = tuple((v.vehicle_id, k) for v in problem.vehicles for k in (1, 2))
        self.indices = {node: i for i, node in enumerate(problem.od.ids)}
        self.depot = self.indices[problem.depot.depot_id]
        self.distance_m = problem.od.distance_m

    def encode(self, routes):
        return tuple(tuple(self.indices[node] for node in routes.get(slot, ())) for slot in self.slots)

    @lru_cache(maxsize=4096)
    def distance_tenths_m(self, route):
        path = (self.depot, *route, self.depot)
        return sum(int(round(float(self.distance_m[a, b]) * 10)) for a, b in zip(path, path[1:]))

    def score(self, slots):
        return sum(self.distance_tenths_m(route) for route in slots if route)


def generate_routes(problem, initial_routes, settings, depth, seed, branch, kernel, output):
    """Search and retain distinct assignments without scheduling or scoring wait."""
    encoding = RouteEncoding(problem)
    initial_slots = encoding.encode(initial_routes)
    initial_hash = classical_reference.digest(initial_slots)
    bank = {initial_hash: initial_slots}
    current_routes = initial_routes
    current_hash = initial_hash
    current_score = encoding.score(initial_slots)
    rng = random.Random(seed)
    history = []
    local_calls = objective_evaluations = shots = 0

    def record(routes, origin):
        valid_structure(problem, routes)
        slots = encoding.encode(routes)
        signature = classical_reference.digest(slots)
        bank.setdefault(signature, slots)
        return dict(route_hash=signature, distance_tenths_m=encoding.score(slots), origin=origin)

    for iteration in range(settings["outer_iterations"]):
        folder = output/f"iteration_{iteration:04d}"
        folder.mkdir()
        state = route_view({"routes": encode_routes(current_routes)})
        moves, audit = proposals(generate, problem, state, rng, settings, seed, iteration, 3)
        if len(moves) > 2:
            moves = [moves[0], moves[-1]] if moves[-1]["family"] == "whole_vehicle_transfer" else moves[:2]
        candidate_routes = [current_routes]
        candidates = [dict(route_hash=current_hash, distance_tenths_m=current_score, origin="current")]
        for move in moves:
            routes = decode_routes(move["routes"])
            candidate_routes.append(routes)
            candidates.append(record(routes, move["family"]))

        source, targets = local_target(build, problem, state, moves, settings, seed, branch, iteration)
        calls = []
        for move, _, local in targets:
            local_folder = folder/"local_000"
            local_folder.mkdir()
            limit = settings["returned_order_candidates"]
            context = dict(problem=asdict(local), case_hash=local.fingerprint,
                           assignment_before=local.assignment_hash, return_limit=limit,
                           input_route_hash=current_hash, local_source=source,
                           parent_move=move["move_id"] if move is not None else None)
            dump(local_folder/"CASE.json", context)
            q = settings["quantum"]
            measurements = call_seeds(settings["rng_v2"],"D_quantum",iteration,q["optimizer_max_evaluations"])
            orders, receipt = selected_quantum(kernel,local,q | measurements,local_folder/"solver",limit,
                                               local_header=context)
            if receipt["selector"]["invalid_shots"] or receipt["p"] != depth:
                raise ValueError("Unexpected QAOA register result")
            local_calls += 1
            shots += receipt["total_shots_actual"]
            objective_evaluations += receipt["training_evaluations"]
            calls.append(dict(case_hash=local.fingerprint, p=depth, n=local.n,
                              shots=receipt["total_shots_actual"], returned=len(orders),
                              training_evaluations=receipt["training_evaluations"]))
            for order in orders:
                routes = expand(local, tuple(order["order"]))
                candidate_routes.append(routes)
                candidates.append(record(routes,"QAOA"))

        # Preserve source order among equal distances, with the current state
        # first. All distinct candidates, including equal distances, enter the pool.
        winner = min(range(len(candidates)),key=lambda i:candidates[i]["distance_tenths_m"])
        chosen = candidates[winner]
        entry = dict(iteration=iteration,input_route_hash=current_hash,input_distance_tenths_m=current_score,
                     candidate_routes=candidates,selected_index=winner,selected_route_hash=chosen["route_hash"],
                     local_calls=calls,proposal_audit=audit)
        dump(folder/"DISTANCE_SELECTION.json",entry)
        history.append(entry)
        current_routes = candidate_routes[winner]
        current_hash = chosen["route_hash"]
        current_score = chosen["distance_tenths_m"]

    encoded_result = encoding.encode(current_routes)
    if classical_reference.digest(encoded_result) != current_hash:
        raise ValueError("Final route bank identity")
    return bank, encoded_result, dict(
        stage="distance_only", initial_route_hash=initial_hash, returned_route_hash=current_hash,
        distinct_route_assignments=len(bank), evaluation_metric="sum of directed route distances, tenths of metres",
        stop_reason="registered_iteration_limit", history=history, local_calls=local_calls,
        training_evaluations=objective_evaluations, shots=shots)


def complete_routes(problem, base, duty, configuration, branch, bank, last, trace):
    """Supply the QAOA route bank to the original OR-Tools completion and ranking."""
    observed=[]
    def provide(received_problem, slots, received_configuration, seeds, unused_limit):
        if (received_problem is not problem or received_configuration != configuration or seeds["branch"] != branch
                or classical_reference.digest(slots) != trace["initial_route_hash"]):
            raise ValueError("Route-bank completion contract")
        # The OR-Tools code records these identities and otherwise consumes
        # only the input bank and the returned route.
        observed.append(True)
        return bank, last, {k:trace[k] for k in ("initial_route_hash","returned_route_hash")}
    with patch.object(classical_reference,"native_search",provide):
        best, report = classical_reference.search(problem,base,duty,configuration,{"branch":branch},None)
    if observed != [True]:
        raise ValueError("The OR-Tools completion did not consume the route bank once")
    return best,report


def run_branch(problem, base, duty, config, settings, depth, seed, branch, kernel, output):
    start = time.monotonic()
    begin_cpu = time.process_time()
    initial_routes = decode_routes(base["routes"])
    def premature_schedule(*args,**kwargs):
        raise AssertionError("Scheduling was called during distance-only route search")
    with patch.object(model,"evaluate",premature_schedule):
        bank,last,trace = generate_routes(problem,initial_routes,settings,depth,seed,branch,kernel,output)
    trace["wall_s"]=time.monotonic()-start
    bank_file=output/"ROUTE_BANK.json"
    dump(bank_file,dict(route_bank=bank,returned_slots=last,trace=trace))
    # Read the recorded route bank before physical completion so the two
    # phases have an auditable boundary.
    saved=read(bank_file)
    def slots(value):
        return tuple(tuple(route) for route in value)
    saved_bank={key:slots(value) for key,value in saved["route_bank"].items()}
    saved_result=slots(saved["returned_slots"])
    completion_start=time.monotonic()
    best,completion=complete_routes(problem,base,duty,config,branch,
                                    saved_bank,saved_result,saved["trace"])
    if any(Fraction(best[k]) < 0 for k in ("D_exact","W_exact")):
        raise ValueError("Invalid chosen metrics")
    completion.update(completion_wall_s=time.monotonic()-completion_start)
    return best,dict(branch=branch,seed=seed,depth=depth,local_order_size=settings["local_order_size"],
                     route_generation=trace,completion=completion,
                     cpu_s=time.process_time()-begin_cpu,wall_s=time.monotonic()-start)
