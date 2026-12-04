"""Evidence required for the paired D analysis, independent of plan eligibility."""
from pathlib import Path

from kmd_toc.iterative_d3.rng_v2 import call_seeds, event
from kmd_toc.iterative_v3.io import digest_payload, read, sha


class PairingError(ValueError):
    """A D result has insufficient or inconsistent pairing evidence."""


def require(condition, reason):
    if not condition:
        raise PairingError(reason)


def receipt_for(iteration, row, settings, method):
    context=settings["rng_v2"]
    i=row["iteration"]
    audit=row["neighbor_audit"]
    require((audit["outer_seed"],audit["stream_seed"])==(
        event(context,"D_shared","outer-neighbours",i),
        event(context,"D_shared","whole-transfer",i)),"D_CRN_SHARED_EVENT_MISMATCH")
    events=[r for r in row["candidate_receipts"] if r["kind"]=="local_search"]
    require(len(events)<=1,"D_CRN_DUPLICATE_LOCAL_CALL")
    locals_=sorted(p.name for p in iteration.glob("local_*"))
    require(locals_==(["local_000"] if events else []),"D_CRN_LOCAL_INVENTORY")
    if not events:
        return 0,0
    local=iteration/"local_000"
    case=read(local/"CASE.json")
    call=events[0]
    want=call_seeds(context,method,i,settings["quantum"]["optimizer_max_evaluations"])
    require(call["seed"]==want,"D_CRN_METHOD_SEED_MISMATCH")
    require(case["case_hash"]==call["case_hash"]==digest_payload(case["problem"])
            and case["state_hash"]==row["input_hash"]
            and case["problem"]["seed"]==event(context,"D_shared","local-window",i),
            "D_CRN_LOCAL_WINDOW_OR_IDENTITY")
    if method=="D_classical":
        saved=read(local/"CLASSICAL_RESULT.json")
        require(saved["receipt"]==call["receipt"] and len(saved["orders"])==call["receipt"]["returned"],
                "D_CRN_CLASSICAL_RECEIPT")
        return 1,0
    return 1,verify_quantum(local,case,call["receipt"],want,settings["quantum"])


def verify_quantum(local,case,receipt,seeds,settings):
    directory=local/"solver"
    header=read(directory/"CALL.json")
    result=read(directory/"RESULT.json")
    selector=read(local/"SELECTOR.json")
    require(header["problem_hash"]==result["problem_hash"]==case["case_hash"]==receipt["problem_hash"]
            and header["problem"]==case["problem"] and result["status"]=="COMPLETE"
            and header["settings"]==settings|seeds and header["return_limit"]==case["return_limit"],
            "D_CRN_QUANTUM_CALL_CONTRACT")
    require(selector==receipt["selector"] and selector["binding"]["case_hash"]==case["case_hash"]
            and selector["binding"]["limit"]==case["return_limit"]
            and selector["binding"]["source"]["sha256"]==sha(directory/"RESULT.json"),
            "D_CRN_SELECTOR_BINDING")
    count=result["training_evaluations"]
    require(type(count) is int and 0<count<=settings["optimizer_max_evaluations"]
            and count==receipt["training_evaluations"],"D_CRN_QUANTUM_EVALUATIONS")
    expected=[directory/f"EVAL_{i:03d}.json" for i in range(count)]
    require(sorted(directory.glob("EVAL_*.json"))==expected,"D_CRN_QUANTUM_EVALUATION_INVENTORY")
    measurement=seeds["measurement_seeds"]
    for path,seed in zip(expected,measurement["optimization"]):
        verify_sample(read(path),case["case_hash"],seed,"optimization",1000)
    final=read(directory/"FINAL_SAMPLE.json")
    verify_sample(final,case["case_hash"],measurement["final"],"final_extraction",10000)
    shots=1000*count+10000
    require(final["counts"]==result["sample_counts"] and final["identity"]["angles"]==result["angles"]
            and shots==result["total_shots_actual"]==receipt["total_shots_actual"],"D_CRN_FINAL_SHOTS")
    return shots


def verify_sample(sample,case_hash,seed,phase,shots):
    identity=sample["identity"]
    require((identity["problem_hash"],identity["seed"],identity["phase"],identity["shots"])==
            (case_hash,seed,phase,shots) and all(type(n) is int and n>0 for n in sample["counts"].values())
            and sum(sample["counts"].values())==shots,"D_CRN_SAMPLE_IDENTITY_OR_TOTAL")


def verify_branch(work,case,method,branch,settings,base_hash):
    start=read(work/"START.json")
    require((start["condition"],start["branch"],start["seed"],start["initial_hash"],start["settings"])==(
        method,branch,case["branch_seeds"][branch],base_hash,settings),"D_CRN_BRANCH_CONTRACT_MISMATCH")
    result=read(work/"RESULT.json")
    commits=sorted(work.glob("iteration_*/COMMIT.json"))
    require(result["status"]=="COMPLETE" and (result["condition"],result["branch"])==(method,branch)
            and 0<len(commits)==result["completed"]<=settings["outer_iterations"],"D_CRN_BRANCH_COMPLETION")
    calls=shots=0
    previous=base_hash
    for i,file in enumerate(commits):
        row=read(file)
        require(file.parent.name==f"iteration_{i:04d}" and row["iteration"]==i
                and row["input_hash"]==previous,"D_CRN_ITERATION_IDENTITY")
        c,s=receipt_for(file.parent,row,settings,method)
        calls+=c
        shots+=s
        require((row["calls"],row["shots"])==(calls,shots),"D_CRN_ITERATION_COUNTERS")
        previous=row["state_hash"]
    require((result["calls"],result["shots"])==(calls,shots),"D_CRN_BRANCH_COUNTERS")


def pairing_key(manifest,case,method,path):
    if method=="C_Idual":
        return None
    try:
        base=manifest["fixed_initials"][case["scale"]]["physical_hash"]
        for branch in range(4):
            settings=manifest["configuration"]["search"]|{"rng_v2":case["context"]|{"branch":branch}}
            verify_branch(Path(path)/f"branch_{branch}",case,method,branch,settings,base)
    except (KeyError,TypeError,ValueError,OSError) as exc:
        if isinstance(exc,PairingError):
            raise
        raise PairingError(f"D_CRN_EVIDENCE_UNAVAILABLE:{exc}") from exc
    return digest_payload(dict(context=case["context"],branch_seeds=case["branch_seeds"],
        rng_manifest=manifest["seed_table"]["sha256"],base=case["initial_plan_sha256"]))
