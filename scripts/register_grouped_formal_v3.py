#!/usr/bin/env python3
"""Build the HOLD successor from the sealed rebind registration without launching."""
from pathlib import Path
import shutil
import sys
import tarfile
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"src"),str(ROOT/"scripts")]
from kmd_toc.grouped_formal_v3 import METHODS, SCALES, binding
from kmd_toc.iterative_v3.io import dump, read, sha, digest_payload
from run_grouped_formal_v3 import d_science

D3=ROOT/"output/iterative_d3"
OLD=D3/"formal_J30_grouped_v2_rebind_20261125"
NEW=D3/"formal_J30_grouped_v3_20261125"
VIEW=Path.home()/"kmd-execution-mirrors"/NEW.name/"frozen-source"
REGISTRY=Path.home()/".local/state/kmd-d3/hayate/formal-v3-20261125"
STATS="docs/research/statistical_scope_20261125_grouped_formal_v3/FREEZE_SPEC.md"
POLICY="configs/statistical_scope_20261125_grouped_formal_v3/policy.json"
SPEC="docs/research/iterative_d3/SPEC_FORMAL_V3_20261125.md"
EVIDENCE="docs/audits/grouped_formal_v3_20261125"


def build():
    if NEW.exists() or VIEW.parent.exists():
        raise FileExistsError("SUCCESSOR_REGISTRATION_OR_MIRROR_ALREADY_EXISTS")
    parent=read(OLD/"MANIFEST.json")
    hold=read(OLD/"FREEZE_RECORD.json")
    old_mirror=read(OLD/"MIRROR_BINDING.json")
    binding.require_hashes({OLD/"MANIFEST.json":hold["manifest_sha256"],
                            OLD/"SEEDS.csv":parent["seed_table"]["sha256"]} |
                           {OLD/p:h for p,h in parent["registration_hashes"].items()})
    if (hold["status"],hold["formal_workers"],hold["formal_observations"])!=("HOLD",0,0):
        raise ValueError("PARENT_NOT_DORMANT")
    if any((OLD/p).exists() for p in ("trials","EXECUTION_STARTED.json","COMPLETE.json")):
        raise ValueError("PARENT_OUTPUT_ALREADY_STARTED")
    inherited=Path(old_mirror["execution_view"])
    pins=parent["code_hashes"]
    extra=old_mirror["additional_dependencies"]
    binding.require_hashes({inherited/p:h for p,h in (pins|extra).items()})
    new_sources=("scripts/run_grouped_formal_v3.py","scripts/preflight_grouped_formal_rebind_20261125.py",
                 *[str(p.relative_to(ROOT)) for p in sorted((ROOT/"src/kmd_toc/grouped_formal_v3").glob("*.py"))])
    if set(new_sources)&(pins.keys()|extra.keys()):
        raise ValueError("ATTEMPT_TO_REPLACE_FROZEN_SOURCE")
    added={p:sha(ROOT/p) for p in new_sources}
    evidence_paths=[STATS,POLICY,SPEC,"docs/audits/GROUPED_SEARCH_BUDGET_20261125.md",
                    "docs/research/iterative_d3/STATISTICAL_COMPARISON_PROPOSAL_20261125.md",
                    "docs/research/iterative_d3/FIXED_B_STATISTICAL_COMPARISON_PROPOSAL_20261125.md",
                    *[f"{EVIDENCE}/{p}" for p in ("prior_budget_counts.json","prior_budget_reconstruct.py",
                                                  "prior_comparison_check.json","B.verified.11.jsonl","B.verified.29.jsonl")]]
    stage=NEW.parent/f".{NEW.name}.build-{uuid4().hex}"
    staged_view=VIEW.parent.parent/f".{NEW.name}.build-{uuid4().hex}"/"frozen-source"
    stage.mkdir(mode=0o700)
    staged_view.mkdir(mode=0o700,parents=True)
    for directory, names in ((inherited,pins|extra),(ROOT,added)):
        for rel in names:
            dest=staged_view/rel
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(directory/rel,dest)
            dest.chmod(0o444)
    binding.require_hashes({staged_view/p:h for p,h in (pins|extra|added).items()})
    archive=stage/"EXECUTION_MIRROR.tar.gz"
    with tarfile.open(archive,"x:gz") as sealed:
        for rel in sorted(pins|extra|added):
            sealed.add(staged_view/rel,arcname=rel,recursive=False)
    for directory in sorted([d for d in staged_view.rglob("*") if d.is_dir()],reverse=True):
        directory.chmod(0o555)
    staged_view.chmod(0o555)
    mirror=dict(execution_view=str(VIEW),mirror=str(VIEW),source_files=len(pins|added),
                inherited_sources=len(pins),execution_view_files=len(pins|extra|added),additional_dependencies=extra,
                runtime_registry=str(REGISTRY),archive_sha256=sha(archive),workers_submitted=0)
    dump(stage/"MIRROR_BINDING.json",mirror)
    configuration=read(OLD/"EXECUTION_SETTINGS.json")
    configuration.update(output=str(NEW),execution_view=str(VIEW),mirror=str(VIEW),runtime_registry=str(REGISTRY),
                         frozen_solver_entry="scripts/run_grouped_formal_v3.py",registered_preflight="preflight",
                         legacy_runtime_has_tmp_lease_path=False,
                         authorization="METHOD_SCOPED_EXTERNAL_APPROVAL_REQUIRED",
                         methods={method:"HOLD" for method in METHODS})
    dump(stage/"EXECUTION_SETTINGS.json",configuration)
    shutil.copyfile(OLD/"ENVIRONMENT.json",stage/"ENVIRONMENT.json")
    for scale in SCALES:
        plan=Path(scale)/"B/plan.json"
        (stage/plan).parent.mkdir(parents=True)
        shutil.copyfile(OLD/plan,stage/plan)
        binding.require_hashes({stage/plan:parent["fixed_initials"][scale]["plan_sha256"]})
    shutil.copyfile(OLD/"SEEDS.csv",stage/"SEEDS.csv")
    (stage/"approvals").mkdir(mode=0o700)
    placeholders=("ENVIRONMENT.json","EXECUTION_SETTINGS.json","MIRROR_BINDING.json","EXECUTION_MIRROR.tar.gz")
    legacy=[]
    for name in ("formal_J30_v2","formal_J30_v3","formal_J30_v4","formal_J30_grouped_v2"):
        m=read(D3/name/"MANIFEST.json")
        # Each worker role from these immutable launch registrations still requires its original path.
        for role in ("classical","branch"):
            path=m["configuration"][f"{role}_python"]
            legacy.append([path])
    manifest=parent | dict(output=str(NEW),execution_view=str(VIEW),registration_version=binding.VERSION,
                           registration_parent=dict(path=str(OLD),manifest_sha256=sha(OLD/"MANIFEST.json"),
                                                    freeze_sha256=sha(OLD/"FREEZE_RECORD.json")),
                           parent_hashes={str(OLD/p):sha(OLD/p) for p in
                                          ("MANIFEST.json","FREEZE_RECORD.json","MIRROR_BINDING.json","EXECUTION_SETTINGS.json")},
                           code_hashes=pins|added,
                           evidence_hashes=parent["evidence_hashes"]|{str(ROOT/p):sha(ROOT/p) for p in evidence_paths},
                           registration_hashes={name:sha(stage/name) for name in placeholders},
                           statistics_freeze=dict(path=str(ROOT/STATS),sha256=sha(ROOT/STATS),
                                                  policy_path=str(ROOT/POLICY),policy_sha256=sha(ROOT/POLICY),
                                                  formal_J=30,hypothesis_testing=False),
                           execution_management=dict(registry=str(REGISTRY),approval="external method-scoped receipt",
                                                     main_experiment_authorized=False),
                           comparison_keys=dict(primary=("C_Idual","D_quantum"),primary_design="nonpaired fixed B",
                                                secondary=("D_classical","D_quantum"),secondary_design="verified CRN",
                                                denominator="arm-wise valid sets"),
                           saved_pilot=str(D3/"grouped_loading_20261124_v2_pilot"),
                           legacy_launch_bindings=[list(x) for x in sorted(set(tuple(x) for x in legacy))])
    manifest.pop("paired",None)
    manifest["D_science_contract"]=d_science(manifest)
    manifest["D_contract_sha256"]=digest_payload(manifest["D_science_contract"])
    dump(stage/"MANIFEST.json",manifest)
    dump(stage/"FREEZE_RECORD.json",dict(status="HOLD",registration_status="FROZEN",formal_J=30,n=12,
                                         manifest_sha256=sha(stage/"MANIFEST.json"),
                                         D_contract_sha256=manifest["D_contract_sha256"],
                                         statistics_freeze_sha256=sha(ROOT/STATS),formal_launch_authorized=False,
                                         formal_workers=0,formal_observations=0))
    fixed_files=[p for p in stage.rglob("*") if p.is_file()]
    with (stage/"SHA256SUMS").open("x") as ledger:
        for p in sorted(fixed_files):
            ledger.write(f"{sha(p)}  {p.relative_to(stage)}\n")
            p.chmod(0o444)
    (stage/"SHA256SUMS").chmod(0o444)
    staged_view.parent.rename(VIEW.parent)
    stage.rename(NEW)
    print(NEW,VIEW,manifest["D_contract_sha256"])


if __name__=="__main__":
    build()
