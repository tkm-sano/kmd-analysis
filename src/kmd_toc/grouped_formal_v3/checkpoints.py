"""Hash-bound restart artifacts for the existing D search."""
from contextlib import ExitStack, contextmanager
from pathlib import Path
import re
from unittest.mock import patch

from kmd_toc.grouped_loading_v2 import search
from kmd_toc.iterative_d3 import operators
from kmd_toc.iterative_d3.rng_v2 import call_seeds, event
from kmd_toc.iterative_v3 import quantum
from kmd_toc.iterative_v3.io import digest_payload, dump, read, sha

DIRECTORY=re.compile(r"iteration_(\d{4})\Z")
CANDIDATE=re.compile(r"(?:timing|reallocation_[01]|order_[0-3])\Z")
PIN_DIR=".checkpoint-pins"


class CheckpointError(ValueError):
    """A saved checkpoint failed its registered identity or integrity check."""


def require(condition, reason):
    if not condition:
        raise CheckpointError(reason)


def iteration_number(rel):
    if rel==Path("START.json"):
        return None
    match=DIRECTORY.fullmatch(rel.parts[0])
    require(match is not None and len(rel.parts)>1,"D_CHECKPOINT_ARTIFACT_PATH")
    return int(match.group(1))


def previous_commit(root,index):
    if index is None or index==0:
        return None
    return sha(root/f"iteration_{index-1:04d}"/"COMMIT.json")


def record(root,path,identity):
    rel=path.relative_to(root)
    index=iteration_number(rel)
    return dict(identity=identity, file=rel.as_posix(), iteration=index,
                previous_commit_sha256=previous_commit(root,index),sha256=sha(path))


def inventory(root):
    paths=[]
    start=root/"START.json"
    if start.exists() or start.is_symlink():
        paths.append(start)
    for directory in sorted(root.iterdir()):
        if not directory.name.startswith("iteration_"):
            continue
        require(DIRECTORY.fullmatch(directory.name) is not None and directory.is_dir()
                and not directory.is_symlink(),"D_CHECKPOINT_ITERATION_PATH")
        for path in directory.rglob("*"):
            require(not path.is_symlink(),"D_CHECKPOINT_SYMLINK")
            if path.is_file():
                require(path.suffix==".json","D_CHECKPOINT_PARTIAL_WRITE")
                paths.append(path)
            else:
                require(path.is_dir(),"D_CHECKPOINT_SPECIAL_FILE")
    return paths


def verify(root,identity,base,settings):
    """Verify bytes and the committed state/budget chain before any cache read."""
    root=Path(root)
    try:
        return _verify(root,identity,base,settings)
    except (KeyError,TypeError,ValueError,FileNotFoundError) as exc:
        if isinstance(exc,CheckpointError):
            raise
        raise CheckpointError(f"D_CHECKPOINT_INVALID:{exc}") from exc


def _verify(root,identity,base,settings):
    pins=root/PIN_DIR
    artifacts=inventory(root)
    pin_files=[]
    if pins.exists() or pins.is_symlink():
        require(pins.is_dir() and not pins.is_symlink(),"D_CHECKPOINT_PIN_ROOT")
        for path in pins.rglob("*"):
            require(not path.is_symlink(),"D_CHECKPOINT_PIN_SYMLINK")
            if path.is_file():
                pin_files.append(path.relative_to(pins))
            else:
                require(path.is_dir(),"D_CHECKPOINT_PIN_SPECIAL_FILE")
    relative={path.relative_to(root) for path in artifacts}
    require(relative==set(pin_files),"D_CHECKPOINT_ARTIFACT_PIN_INVENTORY")
    for path in artifacts:
        rel=path.relative_to(root)
        require(path.is_file() and not path.is_symlink(),"D_CHECKPOINT_ARTIFACT_TYPE")
        require(read(pins/rel)==record(root,path,identity),f"D_CHECKPOINT_HASH_OR_IDENTITY:{rel}")
    if artifacts:
        require((root/"START.json").is_file(),"D_CHECKPOINT_START_MISSING")
        start=read(root/"START.json")
        require((start["condition"],start["branch"],start["seed"],start["initial_hash"],start["settings"])==(
                identity["method"],identity["branch"],identity["seed"],base["physical_hash"],settings),
                "D_CHECKPOINT_START_CONTRACT")
    indexes=sorted({iteration_number(rel) for rel in relative if rel!=Path("START.json")})
    require(indexes==list(range(len(indexes))) and len(indexes)<=settings["outer_iterations"],
            "D_CHECKPOINT_ITERATION_SEQUENCE")
    state,best=base,base
    used=calls=shots=0
    committed=[]
    for i in indexes:
        directory=root/f"iteration_{i:04d}"
        marker=directory/"COMMIT.json"
        if not marker.exists():
            require(i==indexes[-1] and used<settings["physical_completion_budget"],
                    "D_CHECKPOINT_PARTIAL_ITERATION_ORDER")
            verify_partial_local(directory,i,state,settings,identity["method"])
            break
        state,best,used,calls,shots=verify_commit(directory,i,state,best,used,calls,shots,settings,identity["method"])
        committed.append(sha(marker))
    return dict(commits=committed,artifact_count=len(artifacts),
                pin_digest=digest_payload({str(rel):sha(pins/rel) for rel in sorted(relative)}))


def verify_partial_local(directory,index,state,settings,method):
    from kmd_toc.grouped_formal_v3.provenance import verify_sample

    local=directory/"local_000"
    if not local.is_dir() or not any(local.iterdir()):
        return
    case=read(local/"CASE.json")
    context=settings["rng_v2"]
    require(case["case_hash"]==digest_payload(case["problem"]) and case["state_hash"]==state["physical_hash"]
            and case["problem"]["seed"]==event(context,"D_shared","local-window",index),
            "D_CHECKPOINT_PARTIAL_LOCAL_CONTRACT")
    if method!="D_quantum":
        return
    solver=local/"solver"
    if not solver.is_dir() or not any(solver.iterdir()):
        return
    seeds=call_seeds(context,method,index,settings["quantum"]["optimizer_max_evaluations"])
    call=read(solver/"CALL.json")
    require(call["settings"]==settings["quantum"]|seeds
            and call["problem_hash"]==case["case_hash"] and call["problem"]==case["problem"]
            and call["return_limit"]==case["return_limit"],"D_CHECKPOINT_PARTIAL_SOLVER_CONTRACT")
    evaluations=sorted(solver.glob("EVAL_*.json"))
    require(len(evaluations)<=len(seeds["measurement_seeds"]["optimization"]),"D_CHECKPOINT_PARTIAL_EVALUATION_BUDGET")
    for n,(path,seed) in enumerate(zip(evaluations,seeds["measurement_seeds"]["optimization"])):
        require(path.name==f"EVAL_{n:03d}.json","D_CHECKPOINT_PARTIAL_EVALUATION_SEQUENCE")
        verify_sample(read(path),case["case_hash"],seed,"optimization",1000)
    final=solver/"FINAL_SAMPLE.json"
    if final.is_file():
        require(bool(evaluations),"D_CHECKPOINT_PARTIAL_FINAL_WITHOUT_TRAINING")
        verify_sample(read(final),case["case_hash"],seeds["measurement_seeds"]["final"],"final_extraction",10000)
    require(not (solver/"RESULT.json").exists() or final.is_file(),"D_CHECKPOINT_PARTIAL_RESULT_WITHOUT_FINAL_SAMPLE")


def verify_commit(directory,index,state,best,used,calls,shots,settings,method):
    from kmd_toc.grouped_formal_v3.provenance import receipt_for

    commit=read(directory/"COMMIT.json")
    require((commit["iteration"],commit["input_hash"],commit["input_calls_s"],commit["state_file"],commit["best_file"])==
            (index,state["physical_hash"],state["calls_s"],"state.json","best.json"),"D_CHECKPOINT_STATE_CHAIN")
    responses=commit["candidate_receipts"]
    events=[r for r in responses if r["kind"]!="local_search"]
    local=[r for r in responses if r["kind"]=="local_search"]
    ids=[r["id"] for r in events]
    require(1<=len(ids)<=7 and len(ids)==len(set(ids)) and all(CANDIDATE.fullmatch(k) for k in ids)
            and ids[0]=="timing" and len(local)<=1,"D_CHECKPOINT_CANDIDATE_INVENTORY")
    require({x.stem for x in directory.glob("*.json") if CANDIDATE.fullmatch(x.stem)}==set(ids),
            "D_CHECKPOINT_CANDIDATE_FILES")
    new_used=used+len(ids)
    new_calls=calls+len(local)
    new_shots=shots+sum(r["receipt"].get("total_shots_actual",0) for r in local)
    require((commit["used"],commit["calls"],commit["shots"])==(new_used,new_calls,new_shots)
            and new_used<=settings["physical_completion_budget"],"D_CHECKPOINT_SPENDING")
    require(receipt_for(directory,commit,settings,method)==(len(local),new_shots-shots),
            "D_CHECKPOINT_LOCAL_RECEIPT")
    plans={"current":state}
    for event in events:
        saved=read(directory/(event["id"]+".json"))
        plan=saved.pop("plan")
        receipt={k:v for k,v in event.items() if k not in ("id","metrics","matching_parent_available")}
        require(saved==receipt,"D_CHECKPOINT_CANDIDATE_RECORD")
        require((saved["status"]=="FEASIBLE" and plan is not None and search.summarize(plan)==event["metrics"])
                or (saved["status"]=="INFEASIBLE" and plan is None and event["metrics"] is None),
                "D_CHECKPOINT_CANDIDATE_STATUS")
        if plan is not None:
            plans[event["id"]]=plan
    new_state=read(directory/"state.json")
    new_best=read(directory/"best.json")
    require(plans.get(commit["adopted"])==new_state and
            (new_state["physical_hash"],new_state["calls_s"])==(commit["state_hash"],commit["state_calls_s"]),
            "D_CHECKPOINT_ADOPTED_STATE")
    # The immutable prior best and candidate list establish the source of best.
    # Ranking uses the fixed B in the search; the checkpoint verifier checks
    # bytes/provenance and does not introduce independent ranking calls.
    require(new_best in (best,*plans.values()) and new_best["physical_hash"]==commit["best_hash"],
            "D_CHECKPOINT_BEST_STATE")
    require(isinstance(commit["tabu"],dict) and all(type(v) is int and v>=0 for v in commit["tabu"].values()),
            "D_CHECKPOINT_TABU")
    return new_state,new_best,new_used,new_calls,new_shots


@contextmanager
def bind_writes(root,identity,base,settings,*,finish=None):
    """Observe the actual solver writes, without changing inputs or call ordering."""
    from kmd_toc.grouped_formal_v3.records import immutable_json

    root=Path(root)
    verify(root,identity,base,settings)
    final_plan=None

    def persist(path,value):
        nonlocal final_plan
        path=Path(path)
        relative=path.relative_to(root)
        if relative in (Path("plan.json"),Path("RESULT.json")):
            if finish is None:
                return dump(path,value)
            if relative==Path("plan.json"):
                final_plan=value
                return
            require(final_plan is not None,"D_TERMINAL_PLAN_NOT_SUBMITTED")
            finish(final_plan,value)
            return
        iteration_number(relative)
        pin=root/PIN_DIR/relative
        require(not pin.exists(),"D_CHECKPOINT_PIN_ALREADY_EXISTS")
        dump(path,value)
        pin.parent.mkdir(parents=True,exist_ok=True)
        immutable_json(pin,record(root,path,identity))

    with ExitStack() as stack:
        for module,name in ((search,"dump"),(operators,"dump"),(quantum,"dump"),(quantum,"atomic")):
            stack.enter_context(patch.object(module,name,persist))
        yield
