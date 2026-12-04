#!/usr/bin/env python3
"""Register and execute the frozen route-first p=2, p=8, p=16 comparison in order."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from importlib.util import spec_from_file_location, module_from_spec
import argparse
import csv
import multiprocessing as mp
import os
from pathlib import Path
import resource
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
import run as single
from kmd_toc.grouped_loading_v2 import model
from kmd_toc.iterative_v3.io import atomic, dump, read, sha
from kmd_toc.iterative_d3_ops import resources

DEPTHS=(2,8,16)
SCALES={"S1":(1000,10,2),"S2":(2000,20,4),"S3":(4000,40,8)}
VERSION="qaoa-postrouting-formal-20261201-v1"
HERE=Path(__file__).resolve().parent
ROOT=single.ROOT
GROUP=single.GROUP
V7=single.V7
THREADS=("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","NUMEXPR_NUM_THREADS","BLIS_NUM_THREADS")
FROZEN={}
PROBLEMS={}
KERNELS={}
OR_CONFIG=None
DUTY=None


def stamp():
    return datetime.now(timezone.utc).isoformat()


def require(test,reason):
    if not test:
        raise ValueError(reason)


def archived(depth,manifest):
    if depth==2:
        settings=manifest["configuration"]["search"]
        source=V7/"MANIFEST.json"
        kernel=Path(single.frozen_p2.__file__)
        old_cases=manifest["cases"]
        require(sha(kernel)==manifest["code_hashes"][str(kernel.relative_to(ROOT))],"Frozen p=2 kernel")
    else:
        folder=GROUP/f"qaoa_p{depth}_n6_formal_20261201_v1"
        source=folder/"REGISTRATION.json"
        old=read(source)
        require((old["p"],old["n"],old["previous_v7_sha256"])==(depth,6,sha(V7/"MANIFEST.json")),
                f"Archived p={depth} experiment identity")
        require(read(folder/"SUMMARY.json")["verification"]["status"]=="PASS",f"Archived verification p={depth}")
        settings=old["settings"]
        kernel=folder/"qaoa_exact.py"
        require(sha(kernel)==old["input_and_source_sha256"][str(kernel.relative_to(ROOT))],f"Frozen p={depth} kernel")
        old_cases=old["cases"]
    cases=[dict(scale=x["scale"],ordinal=x["outer_index" if depth==2 else "outer"],
                context=x["context"],branch_seeds=x["branch_seeds"]) for x in old_cases]
    require(len(cases)==90 and Counter(x["scale"] for x in cases)==Counter({s:30 for s in SCALES}),"Complete archived design")
    require({(c["scale"],c["ordinal"]) for c in cases}=={(s,i) for s in SCALES for i in range(30)},"Unique formal roster")
    require(all(len(set(c["branch_seeds"]))==4 for c in cases),"Four independent branch seeds")
    size,evals={2:(12,24),8:(6,32),16:(6,40)}[depth]
    require(settings["local_order_size"]==size and settings["quantum"]["optimizer_max_evaluations"]==evals
            and settings["outer_iterations"]==10 and settings["returned_order_candidates"]==4,"Expected exploration budget")
    return dict(depth=depth,settings=settings,cases=cases,source=str(source),kernel=str(kernel))


def environment():
    require(sys.flags.isolated and not os.environ.get("LD_LIBRARY_PATH") and not os.environ.get("LD_PRELOAD"),
            "Use the isolated interpreter without loader overrides")
    for key in THREADS:
        require(os.environ.get(key)=="1",f"Native single threading required: {key}")


def load_problems(original,registered=None):
    global DUTY
    DUTY=single.load_policy()|{"loading_s":original["grouped_conditions"]["loading_s"]}
    mapping={}
    for scale,shape in SCALES.items():
        first=next(c for c in original["cases"] if c["scale"]==scale)
        base=V7/scale/"B/plan.json"
        require(sha(base)==first["initial_plan_sha256"],f"Initial plan pin {scale}")
        p=single.load_problem(first["input"],original["configuration"]["rest_options"])
        require((len(p.stops),len(p.vehicles),len(p.berths))==shape and
                (p.fingerprint,p.od.fingerprint)==(first["problem_hash"],first["od_hash"]),f"Input/OD identity {scale}")
        plan=read(base)
        single.classical_reference.independent(p,plan,DUTY)
        asset=dict(initial_path=str(base),initial_sha256=sha(base),physical_hash=plan["physical_hash"],
                   problem_hash=p.fingerprint,od_hash=p.od.fingerprint)
        if registered:
            require(asset==registered[scale],f"Fixed case drift {scale}")
        mapping[scale]=asset
        PROBLEMS[scale]=(p,plan)
    return mapping


def seal(out,cpus,controller):
    environment()
    require(out.is_relative_to(GROUP) and out.is_dir(), "Dedicated output under output/iterative_d3 required")
    policy=dict(host="hayate",worker_cpus=cpus,controller_cpu=controller,reserve_MiB=len(cpus)*2048+4096)
    require(len(cpus)>=4 and len(cpus)%4==0,"One separate physical core per branch")
    resources.budget(policy)
    old_manifest=V7/"MANIFEST.json"
    old=read(old_manifest)
    config=single.classical_reference.CONFIG/"protocol.json"
    cfg=read(config)
    require(sha(old_manifest)==cfg["formal_v7_manifest_sha256"] and cfg["branches"]==4 and
            cfg["reception_moves_per_branch"]==20 and cfg["max_physical_evaluations_per_branch"]==70,
            "Original OR-Tools protocol")
    c_run=single.OR_RESULTS/"formal/REGISTRATION.json"
    c=read(c_run)["registration"]
    c_source=Path(single.classical_reference.__file__)
    require(sha(c_source)==c["implementation"] and sha(config)==c["protocol"],"Frozen common completion source")
    new_inputs=load_problems(old)
    depths=[archived(d,old) for d in DEPTHS]
    new_sources=[HERE/"batch.py",HERE/"aggregate_batch.py",HERE/"search.py",HERE/"run.py",HERE/"BATCH_PROTOCOL.md"]
    prior_obs=single.Q16/"OBSERVATIONS.csv"
    prior_pin=single.Q16/"SHA256SUMS"
    pins={line.split(maxsplit=1)[1]:line.split(maxsplit=1)[0] for line in prior_pin.read_text().splitlines()}
    require(sha(prior_obs)==pins["OBSERVATIONS.csv"],"Archived comparison changed")
    sources=[*new_sources,old_manifest,config,c_run,c_source,prior_obs,prior_pin]
    sources.extend(Path(d[k]) for d in depths for k in ("source","kernel"))
    sources.extend(Path(a["initial_path"]) for a in new_inputs.values())
    for key in old["input_hashes"]:
        path=Path(key)
        require(sha(path)==old["input_hashes"][key],f"Formal OD/input changed: {key}")
        sources.append(path)
    for key,want in old["code_hashes"].items():
        if key.startswith(("src/kmd_toc/","scripts/audit_grouped_loading_v2.py","scripts/p2_precision_20261120/",
                           "scripts/large_n_20261119_v5/")):
            p=ROOT/key
            require(sha(p)==want,f"Frozen dependency changed: {key}")
            sources.append(p)
    reg=dict(version=VERSION,utc=stamp(),status="FROZEN",depths=depths,scales=new_inputs,policy=policy,
             waves_of_trials=len(cpus)//4,trial_count=270,branch_count=1080,
             p2_preflight=str(out/"p2_preflight_s3/SUMMARY.json"),initial_and_reference_pins={str(p):sha(p) for p in sorted(set(sources))})
    dump(out/"REGISTRATION.json",reg)
    print("Registered 270 trials / 1,080 branches",flush=True)


def load_frozen(out):
    environment()
    reg=read(out/"REGISTRATION.json")
    require(reg["version"]==VERSION and reg["status"]=="FROZEN" and
            [d["depth"] for d in reg["depths"]]==list(DEPTHS),"Registered experiment")
    for name,want in reg["initial_and_reference_pins"].items():
        require(sha(Path(name))==want,f"Registered asset changed: {name}")
    proof=read(Path(reg["p2_preflight"]))
    require(proof["status"]=="PASS" and proof["scale"]=="S3" and proof["p"]==2 and len(proof["branches"])==4 and
            all(b["local_calls"]==10 for b in proof["branches"]),"S3 p=2 preflight without fallback")
    load_problems(read(V7/"MANIFEST.json"),reg["scales"])
    global OR_CONFIG
    OR_CONFIG=read(single.classical_reference.CONFIG/"protocol.json")
    for cfg in reg["depths"]:
        depth=cfg["depth"]
        FROZEN[depth]=cfg["settings"]
        if depth==2:
            KERNELS[depth]=single.frozen_p2.run
        else:
            spec=spec_from_file_location(f"route_first_p{depth}",cfg["kernel"])
            module=module_from_spec(spec)
            spec.loader.exec_module(module)
            KERNELS[depth]=module.run
    return reg


def path_for(out,depth,case):
    return out/f"p{depth}"/"trials"/f"{case['scale']}_T{case['ordinal']:03d}"


def verify_branch_record(home,case,b,depth):
    problem,base=PROBLEMS[case["scale"]]
    plan,receipt=single.verified_branch(home,b,base,OR_CONFIG,FROZEN[depth])
    require(receipt["status"]=="PASS" and receipt["branch"]==b and receipt["seed"]==case["branch_seeds"][b] and
            receipt["depth"]==depth and receipt["local_order_size"]==FROZEN[depth]["local_order_size"],
            "Branch identity or seed changed")
    calls=receipt["route_generation"]["local_calls"]
    require(0<calls<=FROZEN[depth]["outer_iterations"] and receipt["route_generation"]["shots"]>0,
            "QAOA circuit execution unavailable")
    return plan,receipt


def work_branch(out,depth,case,b,cpu):
    # Preserve each failed attempt and only reuse already verified branch files.
    resource.setrlimit(resource.RLIMIT_AS,(12*1024**3,12*1024**3))
    home=path_for(out,depth,case)
    branch=home/f"branch_{b}"
    if (branch/"RESULT.json").is_file():
        verify_branch_record(home,case,b,depth)
        return
    if branch.exists():
        previous=home/"incomplete_attempts"
        previous.mkdir(exist_ok=True)
        branch.rename(previous/f"branch_{b}_{time.time_ns()}")
    problem,base=PROBLEMS[case["scale"]]
    single.CONTEXT=problem,base,DUTY,OR_CONFIG,FROZEN[depth],case,KERNELS[depth],depth
    single.worker(b,cpu,home)
    verify_branch_record(home,case,b,depth)


def publish_trial(out,depth,case):
    home=path_for(out,depth,case)
    problem,base=PROBLEMS[case["scale"]]
    results=[verify_branch_record(home,case,b,depth) for b in range(4)]
    best=min(range(4),key=lambda i:model.candidate_key(results[i][0],base,branch_id=i))
    plan=results[best][0]
    single.classical_reference.independent(problem,plan,DUTY)
    target=home/"plan.json"
    if target.exists():
        require(read(target)==plan,"Selected plan changed while resuming")
    else:
        dump(target,plan)
    row=dict(status="PASS",scale=case["scale"],outer=case["ordinal"],depth=depth,
             local_order_size=FROZEN[depth]["local_order_size"],branch=best,
             plan_sha256=sha(target),physical_hash=plan["physical_hash"],branch_count=4,
             shots=sum(r["route_generation"]["shots"] for _,r in results),
             cpu_s=sum(r["cpu_s"] for _,r in results),
             max_branch_wall_s=max(r["wall_s"] for _,r in results),
             physical_attempts=sum(r["completion"]["completion_attempts"] for _,r in results),
             **single.quality(plan,base))
    dump(home/"TRIAL.json",row)
    return row


def controller(out):
    reg=load_frozen(out)
    import aggregate_batch
    cpus=reg["policy"]["worker_cpus"]
    capacity=len(cpus)//4
    counts={d:0 for d in DEPTHS}
    started=time.monotonic()
    def progress(state,depth=None,**data):
        atomic(out/"PROGRESS.json",dict(state=state,active_depth=depth,complete_per_depth=counts,
               total_complete=sum(counts.values()),expected_total=270,current_process_wall_s=time.monotonic()-started,
               updated_utc=stamp(),**data))
    with resources.acquire(out,sha(out/"REGISTRATION.json"),reg["policy"],VERSION,"run",python_flags=("-I","-B")):
        for cfg in reg["depths"]:
            depth=cfg["depth"]
            pending=[]
            for case in cfg["cases"]:
                home=path_for(out,depth,case)
                marker=home/"TRIAL.json"
                if marker.exists():
                    q=read(marker)
                    require(q["status"]=="PASS" and q["plan_sha256"]==sha(home/"plan.json") and
                            (q["depth"],q["scale"],q["outer"])==(depth,case["scale"],case["ordinal"]),"Existing trial integrity")
                    counts[depth]+=1
                else:
                    pending.append(case)
            progress("RUNNING",depth)
            # Interleave scales in each wave and keep all four branches on
            # distinct physical cores. Depths themselves are sequential.
            pending.sort(key=lambda k:(k["ordinal"],k["scale"]))
            for start in range(0,len(pending),capacity):
                wave=pending[start:start+capacity]
                done=Counter()
                errors=[]
                progress("RUNNING",depth,wave=[f"{c['scale']}_T{c['ordinal']:03d}" for c in wave])
                for case in wave:
                    path_for(out,depth,case).mkdir(parents=True,exist_ok=True)
                with ProcessPoolExecutor(max_workers=4*len(wave),mp_context=mp.get_context("fork")) as pool:
                    jobs={pool.submit(work_branch,out,depth,case,b,cpus[4*i+b]):(case,b)
                          for i,case in enumerate(wave) for b in range(4)}
                    for job in as_completed(jobs):
                        case,b=jobs[job]
                        key=(case["scale"],case["ordinal"])
                        try:
                            job.result()
                            done[key]+=1
                            if done[key]==4:
                                r=publish_trial(out,depth,case)
                                counts[depth]+=1
                                print(f"p={depth} {counts[depth]}/90 {key[0]} T{key[1]:03d} D={r['D_km']:.4f} W={r['W_min']:.3f}",flush=True)
                        except Exception as exc:
                            errors.append(dict(scale=key[0],outer=key[1],branch=b,type=type(exc).__name__,reason=str(exc)))
                        progress("RUNNING",depth,wave=[f"{c['scale']}_T{c['ordinal']:03d}" for c in wave])
                if errors:
                    progress("INCOMPLETE",depth,errors=errors)
                    raise RuntimeError(errors)
            require(counts[depth]==90,f"Formal completion p={depth}")
            progress("VALIDATING",depth)
            aggregate_batch.summarize_depth(out,cfg)
            print(f"p={depth}: 90 verified trials",flush=True)
        aggregate_batch.summarize_all(out)
        progress("VERIFIED")
    print("270 trials / 1,080 branches finished and verified",flush=True)


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("verb",choices=("register","run"))
    a.add_argument("--output",type=Path,required=True)
    a.add_argument("--cpus",type=int,nargs="+")
    a.add_argument("--controller",type=int)
    args=a.parse_args()
    out=args.output.resolve()
    if args.verb=="register":
        if not args.cpus or args.controller is None:
            a.error("register requires --cpus and --controller")
        seal(out,args.cpus,args.controller)
    else:
        controller(out)
