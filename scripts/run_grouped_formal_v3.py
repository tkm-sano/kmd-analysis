#!/usr/bin/env python3
"""Method-scoped formal execution, preflight and fixed-B descriptive reports."""
import argparse
from collections import Counter
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import signal
import sys
from unittest.mock import patch
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
ENTRY=Path(__file__).resolve()
sys.path[:0]=[str(ROOT/"scripts"),str(ROOT/"src")]

import audit_grouped_loading_v2 as independent
import run_grouped_loading_v2 as pilot
from preflight_grouped_formal_rebind_20261125 import environment
from kmd_toc.grouped_formal_v3 import METHODS, SCALES
from kmd_toc.grouped_formal_v3 import binding, checkpoints, failures, finalization, provenance, records, runtime, statistics
from kmd_toc.iterative_v3.io import digest_payload, read, sha
from kmd_toc.iterative_d3_ops import resources

PHASES="method_execution"
ACTION_PREFIX="formal-v7"

def role(method):
    return "classical" if method=="C_Idual" else "branch"


def runtime_env():
    runtime.require_isolated()
    if any(os.environ.get(name) for name in ("LD_LIBRARY_PATH","LD_PRELOAD")):
        raise ValueError("FORMAL_NATIVE_LAUNCH_ENVIRONMENT_NOT_CLEAN")
    for name in runtime.FOREIGN:
        os.environ.pop(name,None)
    for name in runtime.THREADS:
        os.environ[name]="1"


def preflight(out, *, view=ROOT):
    m,digest=binding.load(out,view,full=True)
    for name, fingerprint in m["environment"].items():
        if environment(fingerprint["executable"])!=fingerprint:
            raise ValueError(f"FORMAL_RUNTIME_MISMATCH:{name}")
        if "runtime_isolation" in m and runtime.probe(fingerprint["executable"],name,view,imports=True)!=m["runtime_isolation"][name]:
            raise ValueError(f"FORMAL_ISOLATION_FINGERPRINT:{name}")
    if digest_payload(m["D_science_contract"])!=m["D_contract_sha256"]:
        raise ValueError("FORMAL_D_CONTRACT_MISMATCH")
    if m["D_science_contract"]!=d_science(m):
        raise ValueError("FORMAL_D_CONTRACT_CONTENT_MISMATCH")
    for legacy in m["legacy_launch_bindings"]:
        if all(Path(path).exists() for path in legacy):
            raise ValueError("LEGACY_EXECUTION_BINDING_STILL_AVAILABLE")
    return m,digest


def d_science(m):
    return {k:m[k] for k in ("cases","input_hashes","fixed_initials","grouped_conditions",
                            "configuration","seed_table","code_hashes","statistics_freeze","runtime_isolation")}


def phase(out,method):
    return out/PHASES/method


def location(out,case,method):
    t=case["trial_id"]
    if not t or Path(t).name!=t or t in (".","..") or method not in METHODS:
        raise ValueError("INVALID_FORMAL_SCOPE")
    return binding.home_path(out/"trials"/t/method)


def identity(m,digest,case,method,branch=None):
    seed=case["C_seed"] if method=="C_Idual" else (
        case["branch_seeds"][branch] if branch is not None else case["branch_seeds"])
    return dict(manifest_sha256=digest,D_contract_sha256=m["D_contract_sha256"],trial_id=case["trial_id"],
                method=method,branch=branch,seed=seed,problem_hash=case["problem_hash"],od_hash=case["od_hash"],
                initial_plan_sha256=case["initial_plan_sha256"],
                runtime_executable_sha256=m["environment"][role(method)]["executable_sha256"])


def current_c(path,expected):
    pointer=path/"C_PUBLICATION.json"
    if not pointer.exists():
        if any((path/name).exists() for name in ("RESULT.json","plan.json","PUBLICATION.json")):
            raise ValueError("UNSEALED_C_METHOD_PUBLICATION")
        return None,None
    item=read(pointer)
    run_id=item["run_id"]
    resources.directory(path,run_id)
    worker_path=binding.home_path(path/"attempts"/run_id/"work")
    if sha(worker_path/"PUBLICATION.json")!=item["publication_sha256"]:
        raise ValueError("C_POINTER_HASH_MISMATCH")
    value=records.publication(worker_path,expected,"C_Idual",branch=False)
    if value is None:
        raise ValueError("C_POINTER_WITHOUT_PUBLICATION")
    return value,worker_path


def recover_c_publication(path,expected):
    sealed=sorted(p.parent for p in path.glob("attempts/*/work/PUBLICATION.json"))
    if len(sealed)>1:
        raise ValueError("MULTIPLE_SEALED_C_ATTEMPTS")
    if not sealed:
        return False
    work=binding.home_path(sealed[0])
    rid=work.parent.name
    resources.directory(path,rid)
    if records.publication(work,expected,"C_Idual",branch=False) is None:
        raise ValueError("UNRECOVERABLE_C_PUBLICATION")
    records.immutable_json(path/"C_PUBLICATION.json",dict(run_id=rid,publication_sha256=sha(work/"PUBLICATION.json")))
    return True


def d_pointer(path,expected,method):
    entry=path/"D_PUBLICATION.json"
    if not entry.exists():
        if any((path/name).exists() for name in ("RESULT.json","plan.json","PUBLICATION.json")):
            raise ValueError("UNSEALED_D_METHOD_PUBLICATION")
        return None,None
    pin=read(entry)
    run_id=pin["run_id"]
    resources.directory(path,run_id)
    final=binding.home_path(path/"finalizations"/run_id)
    if sha(final/"PUBLICATION.json")!=pin["publication_sha256"]:
        raise ValueError("D_POINTER_HASH_MISMATCH")
    plan=records.publication(final,expected,method,branch=False)
    if plan is None:
        raise ValueError("D_POINTER_WITHOUT_PUBLICATION")
    return plan,final


def recover_d_publication(path,expected,method):
    sealed=sorted(p.parent for p in path.glob("finalizations/*/PUBLICATION.json"))
    if len(sealed)>1:
        raise ValueError("MULTIPLE_SEALED_D_FINALIZATIONS")
    if not sealed:
        return False
    final=binding.home_path(sealed[0])
    resources.directory(path,final.name)
    if records.publication(final,expected,method,branch=False) is None:
        raise ValueError("UNRECOVERABLE_D_PUBLICATION")
    records.immutable_json(path/"D_PUBLICATION.json",dict(run_id=final.name,publication_sha256=sha(final/"PUBLICATION.json")))
    return True


def select_d_once(path,identity,method,base,publications):
    marker=path/"D_SELECTION.json"
    if marker.is_symlink():
        raise ValueError("D_SAVED_SELECTION_PATH")
    scope=dict(identity=identity,branch_publications=publications)
    if not marker.exists():
        plan,branch=pilot.selected(path,method,base)
        records.immutable_json(marker,scope | dict(chosen_branch=branch,
                               plan_sha256=sha(path/f"branch_{branch}/plan.json")))
        return plan,branch
    item=read(marker)
    branch=item["chosen_branch"]
    if type(branch) is not int or not 0<=branch<4:
        raise ValueError("D_SAVED_SELECTION_BRANCH")
    plan_path=path/f"branch_{branch}/plan.json"
    if item!=scope | dict(chosen_branch=branch,plan_sha256=sha(plan_path)):
        raise ValueError("D_SAVED_SELECTION_IDENTITY")
    return read(plan_path),branch


def completed(out,m,digest,case,method):
    path=location(out,case,method)
    expected=identity(m,digest,case,method)
    if method=="C_Idual":
        return current_c(path,expected)
    plan,final=d_pointer(path,expected,method)
    if plan is None:
        return None,None
    receipt=read(final/"RESULT.json")
    hashes={}
    plans=[]
    for b in range(4):
        work=binding.home_path(path/f"branch_{b}")
        saved=records.publication(work,identity(m,digest,case,method,b),method,branch=True)
        if saved is None:
            raise ValueError("D_BRANCH_PUBLICATION_MISSING")
        hashes[str(b)]=sha(work/"PUBLICATION.json")
        plans.append(saved)
    winner=receipt["chosen_branch"]
    if (type(winner) is not int or not 0<=winner<4 or receipt["branch_publications"]!=hashes
            or plan!=plans[winner]):
        raise ValueError("D_WINNER_OR_BRANCH_PIN_MISMATCH")
    selection=path/"D_SELECTION.json"
    if selection.is_symlink() or sha(selection)!=receipt["selection_sha256"] or read(selection)!=dict(
            identity=expected,branch_publications=hashes,chosen_branch=winner,
            plan_sha256=sha(path/f"branch_{winner}/plan.json")):
        raise ValueError("D_SELECTION_PUBLICATION_MISMATCH")
    return plan,path


def state_change(path,state,run_id,**details):
    item=failures.state_record(state,run_id,**details)
    events=path/"state_events"
    events.mkdir(exist_ok=True)
    records.immutable_json(events/f"{item['utc']}.{uuid4().hex}.json",item)
    resources.durable(path/"STATE.json",item)


def job_data(out,m,digest,case,method,branch,run_id,approval):
    path=location(out,case,method)
    work=binding.home_path(path/"attempts"/run_id/"work" if branch is None else path/f"branch_{branch}")
    spec=dict(trial=case["trial_id"],method=method,branch=branch,output=str(work),cpu=branch or 0,
              expected=identity(m,digest,case,method,branch),approval_sha256=approval,run_id=run_id)
    return work,spec


def scoped_job(out,m,digest,lease,bound):
    job_path=binding.home_path(bound["job"])
    job=read(job_path)
    method=job["method"]
    if lease["action"] not in (f"{ACTION_PREFIX}-run:{method}",f"{ACTION_PREFIX}-resume:{method}"):
        raise ValueError("LEASE_METHOD_SCOPE")
    approval=binding.authorization(out,digest,method,d_contract=m["D_contract_sha256"])
    case=next(c for c in m["cases"] if c["trial_id"]==job["trial"])
    b=job["branch"]
    if (method=="C_Idual" and b is not None) or (method!="C_Idual" and (type(b) is not int or not 0<=b<4)):
        raise ValueError("LEASE_BRANCH_SCOPE")
    work,expected=job_data(out,m,digest,case,method,b,lease["run_id"],approval)
    verb="_classical" if b is None else "_branch"
    executable=m["environment"][role(method)]["executable"]
    if (job!=expected or job_path!=work/("JOB.json" if b is None else f"JOB.{lease['run_id']}.json") or lease["manifest_sha256"]!=digest
            or bound["cpu"]!=expected["cpu"] or bound["command"]!=[executable,*runtime.FLAGS,str(ENTRY),verb,"--job",str(job_path)]):
        raise ValueError("LEASE_JOB_SCOPE")
    return job,case,work,verb


def child(intent, *, action, job_arg=None):
    out=binding.home_path(read(intent/"INTENT.json")["scope"])
    m,digest=binding.load(out,ROOT)
    with binding.home_registry(m["execution_management"]["registry"]):
        lease,bound,_=resources.authorized(intent,worker=action!="_guard")
        job,case,work,verb=scoped_job(out,m,digest,lease,bound)
        current_role="branch" if action=="_guard" else role(job["method"])
        runtime.check(current_role,m["environment"][current_role],m["runtime_isolation"][current_role],
                      ROOT,(pilot,resources,records,checkpoints,finalization,provenance))
        if action=="_guard":
            return resources.guard(intent)
        if action!=verb or job_arg!=Path(bound["job"]):
            raise ValueError("WORKER_MODE_SCOPE")
        b=job["branch"]
        expected=job["expected"]
        stage="input_verification"
        try:
            if records.publication(work,expected,job["method"],branch=b is not None,
                                   allow_pending_branch=True) is not None:
                raise ValueError("ATTEMPT_TO_RUN_COMPLETED_JOB")
            base_path=out/case["scale"]/"B/plan.json"
            binding.require_hashes({base_path:case["initial_plan_sha256"]})
            rest_options=m["configuration"]["rest_options"]
            problem=pilot.load_problem(case["input"],rest_options)
            if (problem.fingerprint,problem.od.fingerprint)!=(case["problem_hash"],case["od_hash"]):
                raise ValueError("WORKER_INPUT_FINGERPRINT")

            def checked_problem(path, rest):
                if path!=case["input"] or rest!=rest_options:
                    raise ValueError("WORKER_INPUT_SCOPE")
                return problem

            config=m["classical_configuration"] if b is None else m["configuration"]["search"]
            c_result=None
            pilot_publish=pilot.publish

            def publish_c(destination,plan,receipt):
                nonlocal c_result
                pilot_publish(destination,plan,records.scientific_c_receipt(receipt))
                c_result=receipt

            pins=None
            if b is not None:
                settings=config|{"rng_v2":case["context"]|{"branch":b}}
                base=read(base_path)
                pins=finalization.prepare(work,expected,base,settings)
            result=0
            if pins is None:
                with ExitStack() as stack:
                    stack.enter_context(patch.object(pilot,"load_manifest",lambda _:m))
                    stack.enter_context(patch.object(pilot,"load_problem",checked_problem))
                    if b is not None:
                        def finish(plan, summary):
                            nonlocal pins
                            pins=finalization.prepare(work,expected,base,settings,submitted=(plan,summary))

                        stack.enter_context(checkpoints.bind_writes(work,expected,base,settings,finish=finish))
                    else:
                        stack.enter_context(patch.object(pilot,"publish",publish_c))
                    stage="solver"
                    result=records.counted_worker(lambda:pilot.worker(job_arg,verb),work,expected,
                                                  attempt=lease["run_id"])
            else:
                records.optional_accounting(lambda:records.mark_attempt(work,expected,lease["run_id"],"recovery"))
            if not result:
                stage="plan_validation"
                verify_plan(problem,read(work/"plan.json"),pilot.load_policy()|{"loading_s":m["grouped_conditions"]["loading_s"]})
                stage="publication"
                if b is not None:
                    if pins is None:
                        raise checkpoints.CheckpointError("D_FINALIZATION_RESULT_NOT_SUBMITTED")
                    finalization.publish(work,expected,settings,pins)
                else:
                    records.seal(work,expected,job["method"],branch=False)
                    records.report_accounting(work,
                        lambda:records.work_accounting(work,expected,config,c_result=c_result))
            return result
        except (Exception,KeyboardInterrupt) as exc:
            rid=lease["run_id"]
            records.immutable_json(work/f"ERROR.{rid}.json",failures.state_record(
                failures.classify(exc,stage),rid,job=str(job_arg),phase=stage,type=type(exc).__name__,reason=str(exc)))
            raise


def execute_trial(out,m,digest,case,method,lease,approval):
    existing,_=completed(out,m,digest,case,method)
    if existing is not None:
        return
    path=location(out,case,method)
    path.mkdir(parents=True,exist_ok=True)
    rid=lease.info["run_id"]
    current=path/"STATE.json"
    if current.exists() and read(current)["state"] in failures.REVIEW_REQUIRED:
        raise ValueError(f"FORMAL_TRIAL_REQUIRES_REVIEW:{case['trial_id']}:{method}")
    state_change(path,"RUNNING",rid)
    jobs=[]
    work_paths=[]
    try:
        if method=="C_Idual" and recover_c_publication(path,identity(m,digest,case,method)):
            state_change(path,"NORMAL_COMPLETE",rid,recovered_sealed_attempt=True)
            return
        if method!="C_Idual" and recover_d_publication(path,identity(m,digest,case,method),method):
            completed(out,m,digest,case,method)
            state_change(path,"NORMAL_COMPLETE",rid,recovered_sealed_finalization=True)
            return
        for b in (None,) if method=="C_Idual" else range(4):
            work,spec=job_data(out,m,digest,case,method,b,rid,approval)
            work_paths.append(work)
            if records.publication(work,spec["expected"],method,branch=b is not None,
                                   allow_pending_branch=True) is not None:
                continue
            work.mkdir(parents=True,exist_ok=True)
            job=work/"JOB.json"
            # D resumes durable checkpoints with a new lease; each job intent snapshots its own file.
            if b is not None:
                job=work/f"JOB.{rid}.json"
            records.immutable_json(job,spec)
            jobs.append(dict(path=job,action="_classical" if b is None else "_branch"))
        if jobs:
            codes,alarm=resources.supervise(lease,ENTRY,jobs,path,m["configuration"],best_effort_logs=True)
            if alarm or any(codes):
                state,details=failures.failed_processes(jobs,codes,alarm,lease)
                state_change(path,state,rid,**details)
                raise RuntimeError(f"FORMAL_JOB_FAILED:{case['trial_id']}:{method}:{codes}:{alarm}")
        if method=="C_Idual":
            work=work_paths[0]
            if records.publication(work,identity(m,digest,case,method),method,branch=False) is None:
                raise ValueError("C_OUTPUT_WITHOUT_RECEIPT")
            records.immutable_json(path/"C_PUBLICATION.json",dict(run_id=rid,publication_sha256=sha(work/"PUBLICATION.json")))
        else:
            publications={}
            for b,work in enumerate(work_paths):
                if records.publication(work,identity(m,digest,case,method,b),method,branch=True) is None:
                    raise ValueError("D_OUTPUT_WITHOUT_BRANCH_RECEIPT")
                publications[str(b)]=sha(work/"PUBLICATION.json")
            base=read(out/case["scale"]/"B/plan.json")
            expected=identity(m,digest,case,method)
            plan,b=select_d_once(path,expected,method,base,publications)
            final=binding.home_path(path/"finalizations"/rid)
            final.mkdir(parents=True)
            records.immutable_json(final/"plan.json",plan)
            records.immutable_json(final/"RESULT.json",dict(status="COMPLETE",chosen_branch=b,
                                   branch_publications=publications,selection_sha256=sha(path/"D_SELECTION.json")))
            records.seal(final,expected,method,branch=False)
            records.immutable_json(path/"D_PUBLICATION.json",dict(run_id=rid,publication_sha256=sha(final/"PUBLICATION.json")))
            search_settings=m["configuration"]["search"]
            records.report_accounting(final,lambda:records.overall_accounting([
                records.optional_accounting(lambda:records.work_accounting(work,
                    identity(m,digest,case,method,branch),search_settings))
                for branch,work in enumerate(work_paths)],search_settings["physical_completion_budget"]*4))
        if completed(out,m,digest,case,method)[0] is None:
            raise ValueError("FORMAL_PUBLICATION_NOT_VISIBLE")
        state_change(path,"NORMAL_COMPLETE",rid)
    except KeyboardInterrupt:
        state_change(path,"INTERRUPTED",rid)
        raise
    except (ValueError,KeyError) as exc:
        state_change(path,"INTEGRITY_FAILURE",rid,reason=str(exc))
        raise
    except OSError as exc:
        state_change(path,failures.classify(exc,"controller"),rid,reason=str(exc))
        raise


@contextmanager
def interrupt_signals():
    def stop(signum, frame):
        raise KeyboardInterrupt

    previous=signal.signal(signal.SIGTERM,stop)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM,previous)


def execute(out,method,*,resume):
    # Reject HOLD before touching locks, execution folders or any worker entry.
    m,digest=binding.load(out,ROOT)
    approved=binding.authorization(out,digest,method,d_contract=m["D_contract_sha256"])
    m,digest=preflight(out)
    runtime.check("branch",m["environment"]["branch"],m["runtime_isolation"]["branch"],
                  ROOT,(pilot,resources,records,checkpoints,finalization,provenance))
    registry=binding.private(m["execution_management"]["registry"])
    temp=binding.private(registry/"tmp")
    os.environ["TMPDIR"]=str(temp)
    with binding.home_registry(registry),binding.legacy_interlock(),interrupt_signals():
        with resources.acquire(out,digest,pilot.POLICY,m["registration_version"],
                               f"{ACTION_PREFIX}-{'resume' if resume else 'run'}:{method}",python_flags=runtime.FLAGS) as lease:
            scope=phase(out,method)
            scope.mkdir(parents=True,exist_ok=True)
            start=scope/"START.json"
            start_record=dict(manifest_sha256=digest,method=method,approval_sha256=approved)
            if resume!=start.exists():
                raise ValueError("METHOD_RUN_RESUME_STATE_MISMATCH")
            if resume and start_record!=read(start):
                raise ValueError("METHOD_RESUME_APPROVAL_OR_REGISTRATION_MISMATCH")
            if not resume:
                records.immutable_json(start,start_record)
            completion=scope/"COMPLETE.json"
            if completion.exists():
                check_scope(out,m,digest,method)
                publish_overall_if_complete(out,m,digest)
                return dict(method=method,status="ALREADY_COMPLETE",workers_submitted=0)
            attempt=lease.info["run_id"]
            state_change(scope,"RUNNING",attempt,complete=0)
            try:
                for i,case in enumerate(m["cases"],1):
                    if binding.authorization(out,digest,method,d_contract=m["D_contract_sha256"])!=approved:
                        raise ValueError("METHOD_APPROVAL_CHANGED")
                    execute_trial(out,m,digest,case,method,lease,approved)
                    state_change(scope,"RUNNING",attempt,complete=i)
            except (Exception,KeyboardInterrupt):
                state_change(scope,"INTERRUPTED",attempt)
                raise
            records.immutable_json(completion,scope_receipt(out,m,digest,method))
            state_change(scope,"NORMAL_COMPLETE",attempt,complete=len(m["cases"]))
            done=publish_overall_if_complete(out,m,digest)
            return dict(method=method,status="COMPLETE",all_methods_complete=done)


def publish_overall_if_complete(out,m,digest):
    if not all((phase(out,v)/"COMPLETE.json").is_file() for v in METHODS):
        return False
    for v in METHODS:
        check_scope(out,m,digest,v)
    whole=out/"ALL_METHODS_COMPLETE.json"
    expected=dict(manifest_sha256=digest,cases=len(m["cases"]),methods=list(METHODS))
    if not whole.exists():
        records.immutable_json(whole,expected)
    elif read(whole)!=expected:
        raise ValueError("OVERALL_COMPLETION_HASH_MISMATCH")
    return True


def scope_receipt(out,m,digest,method):
    claims={}
    for case in m["cases"]:
        plan,path=completed(out,m,digest,case,method)
        if plan is None:
            raise ValueError("METHOD_COMPLETE_WITH_MISSING_TRIAL")
        publication=(path/"PUBLICATION.json" if method=="C_Idual" else path/"D_PUBLICATION.json")
        claims[case["trial_id"]]=sha(publication)
    return dict(manifest_sha256=digest,method=method,trials=claims)


def check_scope(out,m,digest,method):
    if read(phase(out,method)/"COMPLETE.json")!=scope_receipt(out,m,digest,method):
        raise ValueError("METHOD_COMPLETION_HASH_MISMATCH")


def present_state(path,registry):
    marker=path/"STATE.json"
    if not marker.is_file():
        return "NOT_STARTED",None
    state=read(marker)
    label=state["state"]
    if label=="RUNNING":
        active=Path(registry)/"ACTIVE.json"
        try:
            current=read(active)
            if current["run_id"]==state["run_id"] and resources.same_process(current["controller"]):
                return label,None
        except FileNotFoundError:
            pass
        return "INTERRUPTED","controller is no longer active"
    return label,state.get("reason") or state.get("resource_alarm") or state.get("exit_codes")


def verify_plan(p,plan,duty):
    berths={b.berth_id:(b.opening_s,b.closing_s) for b in p.berths}
    independent.recheck.recheck(plan,independent.independently_build(p,plan),berths,duty,p.rest_options,p.depot.depot_id)
    if (plan["active_trips"]!=len(plan["trips"]) or plan["parcels"]!=sum(s.demand for s in p.stops)
            or plan["active_vehicles"]!=len({t["vehicle_id"] for t in plan["trips"]})):
        raise ValueError("RESEARCH_OPERATION_OR_PARCEL_MISMATCH")


def crn(m,case,method,path,*,identity_digest=None,base_plan=None):
    """Only paired analysis depends on the separate D evidence."""
    if method=="C_Idual":
        return None
    key=provenance.pairing_key(m,case,method,path)
    if identity_digest is not None:
        for branch in range(4):
            work=path/f"branch_{branch}"
            settings=m["configuration"]["search"]|{"rng_v2":case["context"]|{"branch":branch}}
            try:
                fresh=checkpoints.verify(work,identity(m,identity_digest,case,method,branch),base_plan,settings)
                if fresh!=read(work/"CHECKPOINT_PROOF.json"):
                    raise ValueError("D_CHECKPOINT_COMPLETION_PROOF")
            except (ValueError,OSError,KeyError,TypeError) as exc:
                raise provenance.PairingError(f"D_CRN_CHECKPOINT_PROOF:{exc}") from exc
    return key


def aggregate(out,destination,*,aggregator="FORMAL",pilot_dir=None,figures=True):
    m,digest=preflight(out)
    fixed={s:read(out/s/"B/plan.json") for s in SCALES}
    problems={}
    duty=pilot.load_policy()|{"loading_s":m["grouped_conditions"]["loading_s"]}
    cases=m["cases"]
    if pilot_dir is not None:
        pilot_manifest=pilot_dir/"MANIFEST.json"
        binding.require_hashes({pilot_manifest:read(pilot_dir/"REGISTRATION.json")["manifest_sha256"]})
        cases=read(pilot_manifest)["cases"]
        if Counter(case["scale"] for case in cases)!={s:1 for s in SCALES}:
            raise ValueError("SAVED_PILOT_INVENTORY")
        binding.require_hashes({pilot_dir/s/"B/plan.json":m["fixed_initials"][s]["plan_sha256"] for s in SCALES})
        cases=[dict(case,initial_plan_sha256=m["fixed_initials"][case["scale"]]["plan_sha256"]) for case in cases]
    rows=[]
    for case in cases:
        scale=case["scale"]
        if scale not in problems:
            problems[scale]=pilot.load_problem(case["input"],m["configuration"]["rest_options"])
        if (problems[scale].fingerprint,problems[scale].od.fingerprint)!=(case["problem_hash"],case["od_hash"]):
            raise ValueError("AGGREGATION_INPUT_FINGERPRINT")
        for method in METHODS:
            plan=None
            proof=None
            status,reason="NOT_STARTED",None
            pairing_issue=None
            execution_status=None
            try:
                if pilot_dir is None:
                    plan,path=completed(out,m,digest,case,method)
                    if plan is None:
                        status,reason=present_state(location(out,case,method),m["execution_management"]["registry"])
                        if status=="NORMAL_COMPLETE":
                            raise ValueError("NORMAL_STATE_WITHOUT_PUBLICATION")
                    marker=location(out,case,method)/"STATE.json"
                    if marker.is_file():
                        execution_status=read(marker)
                else:
                    path=pilot_dir/scale/method
                    if read(path/"RESULT.json")["status"]!="COMPLETE":
                        raise ValueError("PILOT_PLAN_NOT_COMPLETE")
                    plan=read(path/"plan.json")
                if plan is not None:
                    verify_plan(problems[scale],plan,duty)
                    status="NORMAL_COMPLETE"
                    try:
                        proof=crn(m,case,method,path,identity_digest=digest if pilot_dir is None else None,
                                  base_plan=fixed[scale])
                    except provenance.PairingError as exc:
                        pairing_issue=str(exc)
            except (ValueError,OSError,KeyError,TypeError) as exc:
                status,reason,plan="INVALID_PLAN",str(exc),None
            rows.append(dict(scale=scale,trial_id=case["trial_id"],method=method,state=status,reason=reason,plan=plan,crn=proof,
                             pairing_issue=pairing_issue,execution_status=execution_status))
    report=statistics.summarize(fixed,rows,source_kind=aggregator,planned=30 if pilot_dir is None else 1)
    statistics.write_report(report,destination,figures=figures)
    return dict(status="AGGREGATED",source_kind=aggregator,observations=sum(r["plan"] is not None for r in rows))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("preflight","run","resume","aggregate","saved-pilot-example","_guard","_classical","_branch"))
    p.add_argument("--output",type=Path)
    p.add_argument("--method",choices=METHODS)
    p.add_argument("--intent",type=Path)
    p.add_argument("--job",type=Path)
    p.add_argument("--analysis",type=Path)
    p.add_argument("--execute",action="store_true")
    a=p.parse_args()
    runtime_env()
    if a.action in ("_guard","_classical","_branch"):
        intent=a.intent if a.action=="_guard" else Path(os.environ["KMD_D3_LEASE_INTENT"])
        return child(intent,action=a.action,job_arg=a.job)
    if not a.output:
        p.error("--output is required")
    out=binding.home_path(a.output)
    if a.action=="preflight":
        m,digest=preflight(out)
        ans=dict(registration="PASS",manifest_sha256=digest,workers_submitted=0,
                 scopes={method:"APPROVAL_PRESENT_REQUIRES_VALIDATION" if (
                     out/"approvals"/f"{method}.json").exists() else "HOLD" for method in METHODS})
    elif a.action in ("run","resume"):
        if not a.method or not a.execute:
            p.error("--method and --execute are required")
        ans=execute(out,a.method,resume=a.action=="resume")
    else:
        if a.analysis is None:
            p.error("--analysis is required")
        destination=binding.home_path(a.analysis)
        if destination.is_relative_to(out) or destination.is_relative_to(ROOT):
            raise ValueError("ANALYSIS_REQUIRES_SEPARATE_OUTPUT")
        m,_=binding.load(out,ROOT)
        registry=binding.private(m["execution_management"]["registry"])
        temp=binding.private(registry/"analysis-cache")
        os.environ.update(TMPDIR=str(temp),MPLCONFIGDIR=str(temp))
        pilot_dir=Path(m["saved_pilot"]) if a.action=="saved-pilot-example" else None
        ans=aggregate(out,destination,aggregator="SAVED_PILOT" if pilot_dir else "FORMAL",pilot_dir=pilot_dir)
    print(json.dumps(ans,ensure_ascii=False))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
