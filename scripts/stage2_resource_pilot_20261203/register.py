"""Register the fixed T000 pilot roster before starting any trial."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import sys
import tarfile
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, OR, Q, OUT, SCALES, Q_SHA, cpu_topology, dump, pins, read, require, sha, existing_worker_samples


def main():
    original, design = pins()
    reg = read(OR/"MIRROR_BINDING.json")
    mirror = Path(reg["execution_view"])
    require(sha(OR/"EXECUTION_MIRROR.tar.gz") == reg["archive_sha256"], "OR archive identity")
    with tarfile.open(OR/"EXECUTION_MIRROR.tar.gz") as source:
        files = [f for f in source if f.isfile()]
        require(len(files) == reg["execution_view_files"], "OR mirror inventory")
        for f in files:
            require(sha(mirror/f.name) == sha256(source.extractfile(f).read()).hexdigest(), str(f.name))
    # Same registered Q CPU policy; repeat identical branch/core assignment in both arms.
    cpus = design["policy"]["worker_cpus"][:12]
    case = {c["scale"]: c for c in original["cases"] if c["outer_index"] == 0}
    q_cases = {c["scale"]: c for c in design["configuration"]["cases"] if c["ordinal"] == 0}
    require(set(case) == set(q_cases) == set(SCALES), "preselected roster")
    require(all(sha(OR/s/"B/plan.json") == case[s]["initial_plan_sha256"] == design["scale_inputs"][s]["initial_sha256"]
                for s in SCALES), "initial plan pins")
    unique = [*cpus, design["policy"]["controller_cpu"]]
    topology = {str(c): cpu_topology(c) for c in unique}
    require(len({(p["physical_package_id"],p["core_id"]) for p in topology.values()}) == 13, "physical cores")
    dump(OUT/"experiment_manifest.json", dict(
        study="fixed T000 controlled resource-measurement pilot", count=12, scales=SCALES, arms=["baseline","measured"],
        selection_rule="lowest registered outer index (0) per scale and method, fixed before execution",
        registry_snapshot_sha={str(p):sha(p) for p in (OR/"MANIFEST.json", OR/"ENVIRONMENT.json",
            OR/"EXECUTION_SETTINGS.json", Q/"DESIGN.json", Q/"REGISTRATION.json",
            ROOT/"output/iterative_d3/or_v1_q_v7_details_20261203/experiment_manifest.json",
            ROOT/"output/iterative_d3/economic_supplementary_experiments_20261202_v1/timing.py")},
        pre_registration_load=existing_worker_samples(),
        OR=dict(source_view=str(mirror), archive_sha256=reg["archive_sha256"], cases=case,
                limits=original["configuration"]["limits"], settings=read(OR/"EXECUTION_SETTINGS.json")),
        Q=dict(design_sha256=Q_SHA, cases=q_cases, policy=design["policy"],
               worker_cpu_by_scale={s:cpus[4*i:4*i+4] for i,s in enumerate(SCALES)},
               cpu_topology=topology, worker_RLIMIT_AS_bytes=12*1024**3,
               environment="one three-trial wave per arm; unlike archived ten-trial same-scale waves")))


if __name__ == "__main__":
    main()
