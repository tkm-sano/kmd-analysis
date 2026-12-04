"""Atomically bound per-execution measurements and verified coverage."""
from hashlib import sha256
import json
import math
import re

from kmd_toc.iterative_v3.io import read

RUN_ID=re.compile(r"[0-9a-f]{32}\Z")
SHA256=re.compile(r"[0-9a-f]{64}\Z")
COUNTS=("common_evaluator_actual_calls","explicit_I_dual_actual_calls")
RESOURCES=("wall_s","cpu_s","max_RSS_MiB")


def encode(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,indent=2)


def digest(payload):
    return sha256(payload.encode("utf-8")).hexdigest()


def envelope(identity,run_id,kind,measurements=None):
    payload=encode(dict(identity=identity,run_id=run_id,kind=kind,measurements=measurements))
    return dict(payload=payload,sha256=digest(payload))


def verify(path,identity,run_id,kind):
    if path.is_symlink() or not path.is_file():
        raise ValueError("MISSING_OR_INVALID_FILE")
    data=read(path)
    if data.keys()!={"payload","sha256"} or digest(data["payload"])!=data["sha256"]:
        raise ValueError("SHA256_MISMATCH")
    body=json.loads(data["payload"])
    measured=body["measurements"]
    if body!=dict(identity=identity,run_id=run_id,kind=kind,measurements=measured):
        raise ValueError("IDENTITY_MISMATCH")
    if kind=="result":
        if measured.keys()!=set(COUNTS+RESOURCES):
            raise ValueError("MEASUREMENT_INVENTORY")
        if any(type(measured[k]) is not int or measured[k]<0 for k in COUNTS):
            raise ValueError("INVALID_COUNT")
        if any(type(measured[k]) not in (int,float) or not math.isfinite(measured[k]) or
               measured[k]<0 for k in RESOURCES):
            raise ValueError("INVALID_RESOURCE_RECORD")
    elif measured is not None:
        raise ValueError("UNEXPECTED_MEASUREMENTS")
    return measured,data["sha256"]


def jobs_for(path,identity):
    if identity["branch"] is None:
        job=path/"JOB.json"
        return {path.parent.name:job}
    return {p.name[4:-5]:p for p in path.glob("JOB.*.json")}


def result_pin(identity,run_id,value_sha256):
    return dict(identity=identity,run_id=run_id,kind="result",sha256=value_sha256)


def pinned_result(committed,replica,identity,run_id):
    pin=committed.with_suffix(".pin.json")
    if not pin.is_file() or pin.is_symlink():
        raise ValueError("RESULT_PIN_MISSING")
    saved=read(pin)
    expected=saved["sha256"]
    if not SHA256.fullmatch(expected) or saved!=result_pin(identity,run_id,expected):
        raise ValueError("RESULT_PIN_IDENTITY")
    candidates={}
    problems={}
    for path in (committed,replica):
        try:
            candidates[path]=verify(path,identity,run_id,"result")
        except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError) as exc:
            problems[path]=str(exc)
    if len({digest for _,digest in candidates.values()})>1:
        raise ValueError("CONFLICTING_RESULT_RECORDS")
    for path,(measured,value_sha256) in candidates.items():
        if value_sha256==expected:
            return measured,value_sha256,path,problems
    raise ValueError("NO_RESULT_MATCHES_SAVED_PIN:" + ",".join(problems.values()))


def verified_attempts(path,identity):
    telemetry=path/"telemetry"
    entries=[]
    issues={}
    recoveries={}
    jobs=jobs_for(path,identity)
    if telemetry.is_symlink() or (telemetry.exists() and not telemetry.is_dir()):
        return entries,{"telemetry":"INVALID_TELEMETRY_DIRECTORY"},recoveries
    for run_id,job_path in sorted(jobs.items()):
        try:
            if not RUN_ID.fullmatch(run_id) or job_path.is_symlink():
                raise ValueError("INVALID_JOB_PATH")
            job=read(job_path)
            if job["run_id"]!=run_id or job["expected"]!=identity:
                raise ValueError("JOB_IDENTITY_MISMATCH")
            start=telemetry/f"{run_id}.start.json"
            result=telemetry/f"{run_id}.result.json"
            recovery=telemetry/f"{run_id}.recovery.json"
            if recovery.exists() or recovery.is_symlink():
                verify(recovery,identity,run_id,"recovery")
                committed=telemetry/".committed"/result.name
                if any(p.exists() or p.is_symlink() for p in (
                        start,result,committed,committed.with_suffix(".pin.json"))):
                    raise ValueError("RECOVERY_HAS_MEASUREMENTS")
                continue
            _,start_sha=verify(start,identity,run_id,"start")
            committed=telemetry/".committed"/result.name
            if committed.parent.is_symlink():
                raise ValueError("COMMITTED_ATTEMPT_PATH")
            measured,result_sha,source,problems=pinned_result(committed,result,identity,run_id)
            if problems:
                recoveries[run_id]=dict(reason=next(iter(problems.values())),
                                       source=str(source.relative_to(path)),sha256=result_sha)
            entries.append(dict(attempt=run_id,start_sha256=start_sha,result_sha256=result_sha)|measured)
        except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError) as exc:
            issues[run_id]=str(exc)
    for record in sorted(telemetry.glob("*.json")):
        run_id,_,suffix=record.name.partition(".")
        if run_id not in jobs or suffix not in ("start.json","result.json","recovery.json"):
            issues[record.name]="UNREGISTERED_ATTEMPT_RECORD"
    committed_dir=telemetry/".committed"
    if committed_dir.is_symlink():
        issues[".committed"]="COMMITTED_ATTEMPT_PATH"
    else:
        for record in sorted(committed_dir.glob("*.json")):
            run_id,_,suffix=record.name.partition(".")
            if run_id not in jobs or suffix not in ("result.json","result.pin.json"):
                issues[f".committed/{record.name}"]="UNREGISTERED_ATTEMPT_RECORD"
    return entries,issues,recoveries


def totals(path,identity):
    entries,issues,recoveries=verified_attempts(path,identity)
    complete=bool(entries) and not issues
    return dict(observed_attempts=entries,attempts_with_unknown_physical_counters=sorted(issues),
                attempt_counter_issues=issues,attempt_counter_recoveries=recoveries,
                exact_actual_counters_complete=complete,
                **{k:sum(row[k] for row in entries) if complete else None for k in COUNTS},
                known_attempt_wall_s_sum=sum(row["wall_s"] for row in entries) if entries else None,
                known_attempt_cpu_s_sum=sum(row["cpu_s"] for row in entries) if entries else None,
                known_attempt_peak_RSS_MiB=max((row["max_RSS_MiB"] for row in entries),default=None))
