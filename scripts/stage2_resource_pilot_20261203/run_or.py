"""Use the frozen OR-v1 science worker and actual guard on the fixed pilot roster."""
from argparse import ArgumentParser
from contextlib import ExitStack
from pathlib import Path
from shutil import copyfile
from unittest.mock import patch
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (OR, OR_SHA, OUT, SCALES, children_cpu_ns, check_runtime, cpu_topology,
                    dump, existing_worker_samples, pins, read, require, sha, snapshot)


def load_frozen():
    mirror = Path(read(OUT/"experiment_manifest.json")["OR"]["source_view"])
    sys.path[:0] = [str(mirror/"scripts"), str(mirror/"src")]
    import run_grouped_formal_v3 as formal
    return formal


def check_frozen_runtime(formal, original, role):
    # The scientific import roots are checked as in the archived worker. The
    # external pilot launcher is already loaded and is not a solver dependency.
    adapter = str(Path(__file__).resolve().parent)
    with patch.object(sys, "path", [path for path in sys.path if path != adapter]):
        formal.runtime.check(role,original["environment"][role],original["runtime_isolation"][role],
                             formal.ROOT,(formal.pilot,formal.resources,formal.records,formal.checkpoints,
                                          formal.finalization,formal.provenance))


def or_science_child(formal, original, lease, intent, job_path):
    check_runtime("3.11.15")
    resources, pilot, records = formal.resources, formal.pilot, formal.records
    check_frozen_runtime(formal,original,"classical")
    job = read(job_path)
    case = job["case"]
    require(case == read(OUT/"experiment_manifest.json")["OR"]["cases"][case["scale"]], "OR fixed seed")
    require(lease["output"] == str(OUT/"OR-pilot") and lease["manifest_sha256"] == OR_SHA and
            job["method"] == "C_Idual" and job["branch"] is None, "OR pilot work permitted for C only")
    work = Path(job["output"])
    arm = job["arm"]
    meter = None
    if arm == "measured":
        from probes import Meter, or_hooks
        meter = Meter()
        or_hooks(pilot, meter)
    else:
        require(arm == "baseline", "OR arm")
    captured = {}
    start = snapshot()
    config = original["classical_configuration"]

    def observed(phase, function):
        return function if meter is None else meter.wrap(function, phase)

    def publish(destination, plan, receipt):
        captured.update(receipt)
        return original_publish(destination, plan, records.scientific_c_receipt(receipt))

    def execute():
        problem = observed("input_io", pilot.load_problem)(case["input"], original["configuration"]["rest_options"])
        require((problem.fingerprint, problem.od.fingerprint) == (case["problem_hash"],case["od_hash"]), "OR problem identity")
        base_path = OUT/"OR-pilot"/case["scale"]/"B/plan.json"
        require(sha(base_path) == case["initial_plan_sha256"], "OR copied initial plan")

        def fixed_problem(path, rest):
            require((path,rest) == (case["input"],original["configuration"]["rest_options"]), "problem scope")
            return problem

        with ExitStack() as stack:
            stack.enter_context(patch.object(pilot,"load_manifest",lambda _:original))
            stack.enter_context(patch.object(pilot,"load_problem",fixed_problem))
            stack.enter_context(patch.object(pilot,"publish",publish))
            code = records.counted_worker(lambda:pilot.worker(job_path,"_classical"), work, job["identity"],
                                          attempt=lease["run_id"])
        require(code == 0 and captured.get("status") == "COMPLETE", "OR worker status")
        observed("final_validation",formal.verify_plan)(problem, read(work/"plan.json"),
                pilot.load_policy()|{"loading_s":original["grouped_conditions"]["loading_s"]})
        observed("publication_io",records.seal)(work,job["identity"],"C_Idual",branch=False)
        observed("publication_io",records.report_accounting)(work,lambda:records.work_accounting(
            work,job["identity"],config,c_result=captured))

    original_publish = pilot.publish
    observed("unclassified", execute)()
    end = snapshot()
    dump(work/"PROCESS.json",dict(pid=os.getpid(),cpu=job["cpu"],start_ns=start[0],end_ns=end[0],
                                  start_cpu_ns=start[1],end_cpu_ns=end[1],cpu_ns=end[1]-start[1]))
    if meter is not None:
        meter.save(work/"EVENTS.json")
    return 0


def controller(formal):
    check_runtime("3.12.11")
    original, _ = pins()
    options = read(OUT/"experiment_manifest.json")["OR"]
    configured = options["settings"]
    out = OUT/"OR-pilot"
    out.mkdir()
    copyfile(OR/"MANIFEST.json",out/"MANIFEST.json")
    for scale, case in options["cases"].items():
        target = out/scale/"B/plan.json"
        target.parent.mkdir(parents=True)
        copyfile(OR/scale/"B/plan.json",target)
        require(sha(target)==case["initial_plan_sha256"], "fixed B bytes")
    policy = dict(host="hayate",worker_cpus=configured["worker_cpus"],
                  controller_cpu=configured["controller_cpu"], reserve_MiB=configured["reserve_MiB"])
    dump(out/"HOST.json",dict(policy=policy,cpu_topology={str(cpu):cpu_topology(cpu) for cpu in
                             [policy["controller_cpu"],*policy["worker_cpus"]]}, load=existing_worker_samples()))
    executive = Path(__file__).resolve()
    registry = original["execution_management"]["registry"]
    with formal.binding.home_registry(registry), formal.binding.legacy_interlock():
        with formal.resources.acquire(out, OR_SHA, policy, "stage2-OR-pilot", "T000-replay",
                                     python_flags=("-I","-B")) as lease:
            for scale in SCALES:
                case = options["cases"][scale]
                for arm in ("baseline","measured"):
                    trial = out/scale/arm
                    work = trial/"work"
                    work.mkdir(parents=True)
                    identity = formal.identity(original,OR_SHA,case,"C_Idual")
                    job = work/"JOB.json"
                    dump(job,dict(trial=case["trial_id"],method="C_Idual",branch=None,output=str(work),arm=arm,
                                  cpu=policy["worker_cpus"][0],case=case,identity=identity))
                    before_children = children_cpu_ns()
                    start = snapshot()
                    codes, alarm = formal.resources.supervise(lease,executive,[dict(path=job,action="_classical")],
                                      trial,original["configuration"],best_effort_logs=True)
                    supervised = snapshot()
                    if not alarm and not any(codes):
                        require(formal.records.publication(work,identity,"C_Idual",branch=False) is not None,
                                "OR scientific publication")
                        dump(trial/"C_PUBLICATION.json",{"run_id":lease.info["run_id"],
                             "publication_sha256":sha(work/"PUBLICATION.json")})
                    end=snapshot()
                    dump(trial/"OUTER.json",dict(start_ns=start[0],end_ns=end[0],parent_cpu_ns=end[1]-start[1],
                         child_cpu_ns=children_cpu_ns()-before_children, parent_pid=os.getpid(),alarm=alarm,codes=codes,
                         start_cpu_ns=start[1],supervise_end_ns=supervised[0],supervise_end_cpu_ns=supervised[1],
                         end_cpu_ns=end[1],
                         load_at_end=existing_worker_samples()))
                    require(not alarm and not any(codes), f"OR resource/worker failure {scale} {arm}: {alarm} {codes}")
                    print(f"OR {scale} {arm} published",flush=True)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("run","_guard","_classical"))
    parser.add_argument("--intent",type=Path)
    parser.add_argument("--job",type=Path)
    args=parser.parse_args()
    formal=load_frozen()
    if args.action=="run":
        controller(formal)
        return 0
    original=read(OR/"MANIFEST.json")
    with formal.binding.home_registry(original["execution_management"]["registry"]):
        if args.action=="_guard":
            started = snapshot()
            check_frozen_runtime(formal,original,"branch")
            code = formal.resources.guard(args.intent)
            finished = snapshot()
            bound = read(args.intent/"INTENT.json")
            work = Path(read(Path(bound["job"]))["output"])
            dump(work/"GUARD_PROCESS.json",dict(pid=os.getpid(),start_ns=started[0],end_ns=finished[0],
                start_cpu_ns=started[1],end_cpu_ns=finished[1],cpu_ns=finished[1]-started[1],
                worker_cpu_requested=bound["cpu"],exit_code=code))
            return code
        intent=Path(os.environ["KMD_D3_LEASE_INTENT"])
        lease,bound,_=formal.resources.authorized(intent,worker=True)
        require(args.job==Path(bound["job"]), "frozen guard worker command")
        return or_science_child(formal,original,lease,intent,args.job)


if __name__=="__main__":
    raise SystemExit(main())
