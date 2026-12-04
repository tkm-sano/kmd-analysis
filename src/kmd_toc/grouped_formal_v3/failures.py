"""Trial state reasons from the component that observed the failure."""
import errno
from datetime import datetime, timezone

from kmd_toc.grouped_formal_v3.checkpoints import CheckpointError
from kmd_toc.grouped_loading_v2.model import ScheduleError
from kmd_toc.iterative_v3.io import read, sha
from kmd_toc.objective_alignment_v1.objective import ObjectiveHold

INFRA_ERRNOS={errno.ENOSPC,errno.EDQUOT,errno.EIO,errno.ESTALE,errno.EROFS,errno.ENOMEM,errno.EAGAIN,
              errno.EACCES,errno.EPERM,errno.ETIMEDOUT}
STOP_CODES={130,143,-2,-15}
REVIEW_REQUIRED={"INVALID_PLAN","INTEGRITY_FAILURE","UNCLASSIFIED_FAILURE"}


class SolverFailure(RuntimeError):
    """The solver explicitly reported a failure."""


def utc():
    return datetime.now(timezone.utc).isoformat()


def state_record(state,run_id,**details):
    resume={"NOT_STARTED":False,"RUNNING":False,"INTERRUPTED":True,"INFRASTRUCTURE_FAILURE":True,
            "NORMAL_COMPLETE":False,"INVALID_PLAN":False,"INTEGRITY_FAILURE":False,
            "SOLVER_FAILURE":True,"UNCLASSIFIED_FAILURE":None}
    basis={"NOT_STARTED":"REGISTERED_NO_EXECUTION","RUNNING":"CONTROLLER_ENTERED_TRIAL",
           "NORMAL_COMPLETE":"VERIFIED_IMMUTABLE_PUBLICATION",
           "INTERRUPTED":"CONTROLLER_OR_WORKER_INTERRUPTED"}
    return dict(state=state,run_id=run_id,utc=utc(),resume_allowed=resume[state],
                valid_observation=state=="NORMAL_COMPLETE",
                **(dict(reason=basis.get(state,state))|details))


def classify(error,phase):
    if isinstance(error,(KeyboardInterrupt,InterruptedError)):
        return "INTERRUPTED"
    if isinstance(error,MemoryError) or isinstance(error,OSError) and error.errno in INFRA_ERRNOS:
        return "INFRASTRUCTURE_FAILURE"
    if isinstance(error,CheckpointError) or phase in ("input_verification","publication"):
        return "INTEGRITY_FAILURE"
    if phase=="plan_validation" and isinstance(error,(ValueError,KeyError,TypeError)):
        return "INVALID_PLAN"
    if phase=="solver" and (isinstance(error,ScheduleError) or isinstance(error,ObjectiveHold) and
            str(error).startswith(("CP_EXACT_DW_NOT_EQUAL_COMMON_EVALUATOR","CP_TIMES_NOT_EQUAL_COMMON_SCHEDULER"))):
        return "INVALID_PLAN"
    if phase=="solver" and (isinstance(error,SolverFailure) or
            isinstance(error,ObjectiveHold) and str(error).startswith(("NO_CP_PLAN","CP_MODEL_INVALID","CP_MODEL_VALIDATION:"))):
        return "SOLVER_FAILURE"
    return "UNCLASSIFIED_FAILURE"


def guard_failure(lease, path):
    job=read(path)
    run_id=lease.info["run_id"]
    if job["run_id"]!=run_id:
        return None
    digest=sha(path)
    matches=[]
    for failed in lease.run.glob("*/GUARD_ERROR.json"):
        intent=read(failed.with_name("INTENT.json"))
        if (intent.get("job"),intent.get("job_sha256"),intent.get("run_id"))!=(str(path),digest,run_id):
            continue
        receipt=read(failed)
        scope=dict(run_id=run_id,intent_id=failed.parent.name,job=str(path),job_sha256=digest,
                   trial_id=job["trial"],method=job["method"],branch=job["branch"])
        if (all(receipt.get(k)==v for k,v in scope.items())
                and receipt.get("phase") in ("worker_spawn","worker_wait")
                and type(receipt.get("errno")) is int and receipt["errno"] in INFRA_ERRNOS):
            matches.append(receipt)
    if len(matches)==1:
        return matches[0] | {"state":"INFRASTRUCTURE_FAILURE","component":"guard"}
    return None


def failed_processes(jobs,codes,alarm,lease):
    run_id=lease.info["run_id"]
    if alarm:
        return "INFRASTRUCTURE_FAILURE",dict(reason=alarm,exit_codes=codes,resource_alarm=alarm)
    evidence=[]
    for job,code in zip(jobs,codes):
        if not code:
            continue
        marker=job["path"].parent/f"ERROR.{run_id}.json"
        if marker.is_file():
            item=read(marker)
            if item["run_id"]==run_id and item["job"]==str(job["path"]):
                evidence.append(item)
                continue
        if item:=guard_failure(lease,job["path"]):
            evidence.append(item)
            continue
        state="INTERRUPTED" if code in STOP_CODES else "UNCLASSIFIED_FAILURE"
        evidence.append(dict(state=state,reason=f"WORKER_EXIT_{code}_WITHOUT_TYPED_RECEIPT",job=str(job["path"])))
    known={v["state"] for v in evidence}
    state=known.pop() if len(known)==1 else "UNCLASSIFIED_FAILURE"
    return state,dict(reason="WORKER_FAILURE_EVIDENCE",exit_codes=codes,worker_failures=evidence)
