"""Recover a terminal D branch from its checked checkpoint, without searching."""
from hashlib import sha256
import json

from kmd_toc.grouped_formal_v3 import checkpoints, records
from kmd_toc.grouped_formal_v3.checkpoints import require
from kmd_toc.grouped_loading_v2.search import summarize
from kmd_toc.iterative_v3.io import read, sha

RESULT_INTENT="BRANCH_RESULT_INTENT.json"
PROOF="CHECKPOINT_PROOF.json"
PLAN="plan.json"
RESULT="RESULT.json"
ACCOUNTING="WORK_ACCOUNTING.json"
METRICS=("wall_s","cpu_s","rss_MiB")


def present(path):
    require(not path.is_symlink(),"D_FINALIZATION_SYMLINK")
    require(not path.exists() or path.is_file(),"D_FINALIZATION_FILE_TYPE")
    return path.is_file()


def content_sha(value):
    """Bytes used by immutable_json, including key order and indentation."""
    data=json.dumps(value,ensure_ascii=False,allow_nan=False,indent=2)
    return sha256(data.encode("utf-8")).hexdigest()


def install(path,value,digest):
    require(content_sha(value)==digest,f"D_FINALIZATION_INTENT_BYTES:{path.name}")
    if not present(path):
        records.immutable_json(path,value)
    require(sha(path)==digest,f"D_FINALIZATION_SAVED_BYTES:{path.name}")


def terminal(path,identity,base,settings):
    proof=checkpoints.verify(path,identity,base,settings)
    count=len(proof["commits"])
    if not count:
        return None
    last=path/f"iteration_{count-1:04d}"/"COMMIT.json"
    row=read(last)
    exhausted=row["used"]==settings["physical_completion_budget"]
    if not exhausted and count!=settings["outer_iterations"]:
        return None
    trailing=path/f"iteration_{count:04d}"
    require(not trailing.exists() or not any(trailing.iterdir()),"D_FINALIZATION_TRAILING_CHECKPOINT")
    plan=read(last.parent/row["best_file"])
    result=dict(status="COMPLETE",branch=identity["branch"],condition=identity["method"],
                completed=count,used=row["used"],calls=row["calls"],shots=row["shots"],
                stop_reason="completion_limit" if exhausted else "iteration_limit",metrics=summarize(plan))
    return proof,plan,result


def prepare(path,identity,base,settings,*,submitted=None):
    """Fill missing result files only from a verified terminal checkpoint and intent."""
    marker=path/RESULT_INTENT
    pending=present(marker)
    plan_exists,result_exists=present(path/PLAN),present(path/RESULT)
    proof_written=present(path/PROOF)
    require(not (plan_exists or result_exists or proof_written) or pending,
            "D_FINALIZATION_INTENT_MISSING")
    require(not (result_exists or proof_written) or plan_exists,"D_FINALIZATION_PLAN_MISSING")
    require(not proof_written or result_exists,"D_FINALIZATION_RESULT_MISSING")
    context=terminal(path,identity,base,settings)
    if context is None:
        require(not pending and submitted is None,"D_FINALIZATION_TERMINAL_COMMIT_REQUIRED")
        return None
    proof,plan,expected=context
    if pending:
        require(submitted is None,"D_FINALIZATION_DUPLICATE_RESULT")
        saved=read(marker)
        result=saved["result"]
    elif submitted is None:
        result=expected
    else:
        proposed,report=submitted
        require(proposed==plan,"D_FINALIZATION_BEST_PLAN_MISMATCH")
        result={name:value for name,value in report.items() if name not in METRICS}
    require(result==expected,"D_FINALIZATION_RESULT_CONTRACT")
    files={PLAN:content_sha(plan),RESULT:content_sha(result)}
    intent=dict(identity=identity,checkpoint=proof,result=result,files=files)
    if pending:
        require(saved==intent,"D_FINALIZATION_RESULT_INTENT_MISMATCH")
    else:
        records.immutable_json(marker,intent)
    install(path/PLAN,plan,files[PLAN])
    install(path/RESULT,result,files[RESULT])
    return proof


def publish(path,identity,settings,proof):
    """Seal scientific output before attempting the auxiliary report."""
    install(path/PROOF,proof,content_sha(proof))
    records.seal(path,identity,identity["method"],branch=True)
    records.report_accounting(path,lambda:records.work_accounting(path,identity,settings))
