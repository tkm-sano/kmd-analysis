"""Sealed trial publications and counters around the unchanged solver path."""
from collections import Counter
from contextlib import ExitStack
import os
from pathlib import Path
import resource
import sys
import time
from unittest.mock import patch

from kmd_toc.d_final_selection_v1 import ranking
from kmd_toc.grouped_formal_v3 import counters
from kmd_toc.grouped_loading_v2 import cp, search
from kmd_toc.objective_alignment_v1 import objective
from kmd_toc.iterative_v3.io import dump, read, sha


def measure_call(run, target, telemetry, *, attempt, persist=dump):
    """Count calls outside the solver. Branch checkpoints keep logical work on resume."""
    counts = Counter()
    evaluate = target.evaluate
    score = ranking.score

    def count_evaluate(*args, **kwargs):
        counts["common_evaluator_actual_calls"] += 1
        return evaluate(*args, **kwargs)

    def count_score(*args, **kwargs):
        counts["explicit_I_dual_actual_calls"] += 1
        return score(*args, **kwargs)

    wall, cpu = time.monotonic(), time.process_time()
    with ExitStack() as stack:
        stack.enter_context(patch.object(target,"evaluate",count_evaluate))
        stack.enter_context(patch.object(ranking,"score",count_score))
        stack.enter_context(patch.object(objective,"score",count_score))
        try:
            return run()
        finally:
            persist(telemetry, dict(attempt=attempt,
                                common_evaluator_actual_calls=counts["common_evaluator_actual_calls"],
                                explicit_I_dual_actual_calls=counts["explicit_I_dual_actual_calls"],
                                wall_s=time.monotonic()-wall,cpu_s=time.process_time()-cpu,
                                max_RSS_MiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024))


def branch_work(path, settings):
    result = read(path/"RESULT.json")
    attempts, feasible, infeasible, calls = 0, 0, 0, 0
    hashes = set()
    local = Counter()
    kind = Counter()
    state = read(path/"START.json")["initial_hash"]
    commits = sorted(path.glob("iteration_*/COMMIT.json"))
    if [sha(p) for p in commits]!=read(path/"CHECKPOINT_PROOF.json")["commits"]:
        raise ValueError("BRANCH_ACCOUNTING_CHECKPOINTS_CHANGED")
    for index, commit in enumerate(commits):
        row = read(commit)
        if row["iteration"]!=index or row["input_hash"]!=state:
            raise ValueError("BRANCH_COUNTER_STATE_CHAIN")
        state = row["state_hash"]
        for event in row["candidate_receipts"]:
            if event["kind"]=="local_search":
                calls += 1
                receipt = event["receipt"]
                for field in ("objective_evaluations","training_evaluations","total_shots_actual",
                              "final_shots_actual","cached_evaluations_reused"):
                    if field in receipt:
                        local[field] += receipt[field]
                continue
            attempts += 1
            kind[event["kind"]] += 1
            if event["status"]=="FEASIBLE" and event["metrics"] is not None:
                feasible += 1
                hashes.add(event["metrics"]["physical_hash"])
            elif event["status"]=="INFEASIBLE" and event["metrics"] is None:
                infeasible += 1
            else:
                raise ValueError("BRANCH_CANDIDATE_STATUS")
        if row["used"]!=attempts or row["calls"]!=calls:
            raise ValueError("BRANCH_COMMIT_BUDGET")
    limit = settings["physical_completion_budget"]
    if not 0<len(commits)<=settings["outer_iterations"] or attempts>limit or calls>len(commits):
        raise ValueError("BRANCH_BUDGET_LIMIT")
    if (result["used"],result["calls"],result["completed"],result["shots"]) != (
            attempts,calls,len(commits),local["total_shots_actual"]):
        raise ValueError("BRANCH_RESULT_BUDGET")
    local_limit=settings.get("classical",{}).get("classical_evaluations")
    quantum_limit=settings.get("quantum",{}).get("optimizer_max_evaluations")
    return dict(completion_attempts=attempts, common_evaluator_logical_submissions=attempts,
                feasible=feasible,infeasible=infeasible,unique_feasible=len(hashes),feasible_hashes=sorted(hashes),
                iterations=len(commits),completion_limit=limit,completion_fraction=attempts/limit,
                iteration_limit=settings["outer_iterations"],local_distance_limit_per_call=local_limit,
                QAOA_training_limit_per_call=quantum_limit,
                local_calls=calls,local=dict(local),candidate_types=dict(kind),stopping=result["stop_reason"],
                wall_s=None,cpu_s=None,max_RSS_MiB=None)


def c_work(path, config, result):
    routing, stages=result["routing"], result["cp"]["stages"]
    limit=config["completion"]["max_improving_solutions"]
    return dict(completion_attempts=1,common_evaluator_logical_submissions=1,feasible=1,infeasible=0,
                unique_feasible=1,feasible_hashes=[read(path/"CP_CANDIDATE.json")["physical_hash"]],
                completion_limit=None,completion_fraction=None,
                routing_checks=routing["checks"],routing_limit=routing["check_limit"],
                routing_fraction=routing["checks"]/routing["check_limit"],route_pool_size=routing["candidate_route_count"],
                cp_stages=[dict(status=s["status"],callbacks=s["solutions"],callback_limit=limit,
                                callback_fraction=s["solutions"]/limit,conflicts=s["conflicts"],
                                internal_branches=s["branches"]) for s in stages],
                cp_internal_conflict_parameter=config["completion"]["max_conflicts_per_internal_solve"],
                cp_internal_Evaluated_complete_plans=None,cp_internal_I_dual_evaluations=None,
                wall_s=result["wall_s"],cpu_s=result["cpu_s"],max_RSS_MiB=result["rss_MiB"])


def scientific_c_receipt(result):
    routing={k:v for k,v in result["routing"].items() if k not in ("checks","candidate_route_count")}
    auxiliary={"solutions","conflicts","branches","solver_wall_s","best_bound_float_auxiliary","work_budget_scope"}
    cp_result=result["cp"] | {"stages":[{k:v for k,v in s.items() if k not in auxiliary}
                                       for s in result["cp"]["stages"]]}
    return dict(status=result["status"],initial_hash=result["initial_hash"],routing=routing,cp=cp_result)


def optional_accounting(operation):
    """A failed observation must not change the solver or publication status."""
    try:
        return operation()
    except (OSError,ValueError,KeyError,TypeError,AttributeError,ArithmeticError) as exc:
        try:
            print(f"ACCOUNTING_UNCONFIRMED: {exc}",file=sys.stderr,flush=True)
        except OSError:
            pass
        return None


def mark_attempt(path,identity,attempt,kind):
    telemetry=path/"telemetry"
    if telemetry.is_symlink():
        raise ValueError("TELEMETRY_SYMLINK")
    telemetry.mkdir(exist_ok=True)
    immutable_json(telemetry/f"{attempt}.{kind}.json",counters.envelope(identity,attempt,kind))
    return telemetry


def counted_worker(run, path, identity, *, attempt):
    telemetry=optional_accounting(lambda:mark_attempt(path,identity,attempt,"start"))
    if telemetry is None:
        return run()
    stop=telemetry/f"{attempt}.result.json"
    committed=telemetry/".committed"

    def persist(destination,measurements):
        if measurements.pop("attempt")!=attempt:
            raise ValueError("COUNTER_ATTEMPT_MISMATCH")
        sealed=counters.envelope(identity,attempt,"result",measurements)
        if committed.is_symlink():
            raise ValueError("COMMITTED_TELEMETRY_SYMLINK")
        committed.mkdir(exist_ok=True,mode=0o700)
        raw=committed/destination.name
        immutable_json(raw.with_suffix(".pin.json"),counters.result_pin(identity,attempt,sealed["sha256"]))
        immutable_json(raw,sealed)
        immutable_json(destination,sealed)

    target=cp if identity["method"]=="C_Idual" else search
    return measure_call(run,target,stop,attempt=attempt,
                        persist=lambda destination,values:optional_accounting(lambda:persist(destination,values)))


def work_accounting(path,identity,config,*,c_result=None):
    accounting=c_work(path,config,c_result) if identity["method"]=="C_Idual" else branch_work(path,config)
    return accounting | counters.totals(path,identity)


def fsync_directory(path):
    fd=os.open(path,os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def immutable_json(path, value):
    """Publish a fsynced record without replacing any existing file."""
    import json
    import uuid
    pending=path.with_name(f".{path.name}.{uuid.uuid4().hex}.pending")
    try:
        with pending.open("x",encoding="utf-8") as stream:
            json.dump(value,stream,ensure_ascii=False,allow_nan=False,indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(pending,path)
        fsync_directory(path.parent)
    finally:
        if pending.exists():
            pending.unlink()


def file_pins(path, method, *, branch):
    names=["RESULT.json","plan.json"]
    if method=="C_Idual":
        names.append("CP_CANDIDATE.json")
    elif branch:
        # Completion binds the result and the immutable proof. Raw pairing
        # evidence is verified separately, so its loss is not a plan rejection.
        names.extend(("START.json","CHECKPOINT_PROOF.json","BRANCH_RESULT_INTENT.json"))
    if any((path/p).is_symlink() for p in names):
        raise ValueError(f"PUBLICATION_FILE_SYMLINK:{path}")
    return {p:sha(path/p) for p in names}


def published_accounting(path):
    def verified():
        report=path/"WORK_ACCOUNTING.json"
        pin=path/"ACCOUNTING_PUBLICATION.json"
        if report.is_symlink() or pin.is_symlink():
            return None
        stamp=read(pin)
        if stamp!=dict(science_sha256=sha(path/"PUBLICATION.json"),accounting_sha256=sha(report)):
            return None
        return read(report)
    return optional_accounting(verified)


def report_accounting(path,build):
    """Emit an ancillary report after the scientific seal exists."""
    def publish_report():
        data=build()
        if data is None:
            return
        report=path/"WORK_ACCOUNTING.json"
        immutable_json(report,data)
        immutable_json(path/"ACCOUNTING_PUBLICATION.json",dict(
            science_sha256=sha(path/"PUBLICATION.json"),accounting_sha256=sha(report)))
    optional_accounting(publish_report)


def overall_accounting(rows,budget):
    available=[row for row in rows if row is not None]

    def known(key):
        return [row[key] for row in available if row[key] is not None]

    def total(key):
        values=known(key)
        return sum(values) if len(values)==len(rows) else None

    def partial_sum(key):
        values=known(key)
        return sum(values) if values else None

    exact=len(available)==len(rows) and all(row["exact_actual_counters_complete"] for row in available)
    result={key:total(key) for key in ("completion_attempts","common_evaluator_logical_submissions",
                                      "feasible","infeasible","local_calls")}
    attempts=result["completion_attempts"]
    return result | dict(completion_limit=budget,completion_fraction=attempts/budget if attempts is not None else None,
        unique_feasible=len({h for row in available for h in row["feasible_hashes"]}) if len(available)==len(rows) else None,
        common_evaluator_actual_calls=total("common_evaluator_actual_calls") if exact else None,
        explicit_I_dual_branch_calls=total("explicit_I_dual_actual_calls") if exact else None,
        explicit_I_dual_final_selection_calls=4,exact_actual_counters_complete=exact,
        branch_accounting_available=len(available),
        unconfirmed_actual_counter_branches=[b for b,row in enumerate(rows)
                                             if row is None or not row["exact_actual_counters_complete"]],
        local=dict(sum((Counter(row["local"]) for row in available),Counter())) if len(available)==len(rows) else None,
        final_process_wall_s_max_branch=max(known("wall_s"),default=None),
        final_process_cpu_s_sum_branches=partial_sum("cpu_s"),
        final_process_known_wall_branches=len(known("wall_s")),
        final_process_known_cpu_branches=len(known("cpu_s")),
        known_attempt_wall_s_sum=partial_sum("known_attempt_wall_s_sum"),
        known_attempt_cpu_s_sum=partial_sum("known_attempt_cpu_s_sum"),
        known_attempt_peak_RSS_MiB=max(known("known_attempt_peak_RSS_MiB"),default=None))


def seal(path, provenance, method, *, branch):
    immutable_json(path/"PUBLICATION.json",dict(identity=provenance,files=file_pins(path,method,branch=branch)))


def publication(path, provenance, method, *, branch, allow_pending_branch=False):
    stamp=path/"PUBLICATION.json"
    if stamp.is_symlink():
        raise ValueError(f"PUBLICATION_SYMLINK:{path}")
    if not stamp.exists():
        if branch and allow_pending_branch:
            return None
        if any((path/name).exists() for name in ("RESULT.json","plan.json","CP_CANDIDATE.json")):
            raise ValueError(f"UNSEALED_PUBLICATION:{path}")
        return None
    record=read(stamp)
    if record!=dict(identity=provenance,files=file_pins(path,method,branch=branch)):
        raise ValueError(f"PUBLICATION_PROVENANCE_OR_HASH:{path}")
    result=read(path/"RESULT.json")
    if result["status"]!="COMPLETE":
        raise ValueError(f"PUBLICATION_STATUS:{path}")
    return read(path/"plan.json")
