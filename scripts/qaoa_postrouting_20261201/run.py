#!/usr/bin/env python3
"""Execute one QAOA route-first diagnostic with the registered v7 inputs."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from datetime import datetime,timezone
from fractions import Fraction
from importlib.util import spec_from_file_location, module_from_spec
import multiprocessing as mp
import os
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path[:0]=[str(HERE),str(ROOT/"scripts"),str(ROOT/"src")]
from search import run_branch
import run_ortools_stochastic_20261130 as classical_reference
from kmd_toc.duty_break_v1.policy import load_policy
from kmd_toc.grouped_loading_v2 import model
from kmd_toc.iterative_d3_ops import resources
from kmd_toc.iterative_v3.io import dump,load_problem,read,sha
from kmd_toc.iterative_v3 import quantum as frozen_p2

GROUP=ROOT/"output/iterative_d3"
V7=GROUP/"formal_J30_grouped_v7_20261126"
OR_RESULTS=ROOT/"results/ortools_stochastic_20261130"
Q16=GROUP/"qaoa_p16_n6_formal_20261201_v1"
CONTEXT=None


def load_kernel(depth, manifest, scale, ordinal, formal_case):
    if depth==2:
        return (frozen_p2.run,manifest["configuration"]["search"],formal_case,
                V7/"MANIFEST.json",Path(frozen_p2.__file__),manifest["code_hashes"][str(Path(frozen_p2.__file__).relative_to(ROOT))])
    folder=GROUP/f"qaoa_p{depth}_n6_formal_20261201_v1"
    registration=folder/"REGISTRATION.json"
    old=read(registration)
    if (old["p"],old["n"],old["previous_v7_sha256"])!=(depth,6,sha(V7/"MANIFEST.json")):
        raise ValueError("Mismatch in prior quantum registration")
    worker=folder/"qaoa_exact.py"
    pinned=old["input_and_source_sha256"][str(worker.relative_to(ROOT))]
    if sha(worker)!=pinned:
        raise ValueError("Registered quantum kernel changed")
    spec=spec_from_file_location(f"postrouting_qaoa_p{depth}",worker)
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    case=next(c for c in old["cases"] if c["scale"]==scale and c["outer"]==ordinal)
    return module.run,old["settings"],case,registration,worker,pinned


def compare_references(scale,ordinal,depth):
    with (Q16/"OBSERVATIONS.csv").open(encoding="utf-8-sig") as f:
        rows=list(csv.DictReader(f))
    tags=("C_stochastic","D_quantum" if depth==2 else f"D_quantum_p{depth}_n6")
    return {tag:next(r for r in rows if r["scale"]==scale and r["method"]==tag and int(r["outer"])==ordinal)
            for tag in tags}


def worker(branch,cpu,out):
    problem,base,duty,or_configuration,settings,case,kernel,depth=CONTEXT
    os.sched_setaffinity(0,{cpu})
    folder=out/f"branch_{branch}"
    folder.mkdir()
    new_settings=settings | {"rng_v2":case["context"] | {"branch":branch}}
    seed=case["branch_seeds"][branch]
    try:
        plan,r=run_branch(problem,base,duty,or_configuration,new_settings,depth,seed,branch,kernel,folder)
        dump(folder/"plan.json",plan)
        r.update(status="PASS",plan_sha256=sha(folder/"plan.json"),worker_cpu=cpu)
        dump(folder/"RESULT.json",r)
    except Exception as exc:
        dump(folder/"FAILURE.json",dict(type=type(exc).__name__,reason=str(exc)))
        raise


def verified_branch(out,branch,base,config,settings):
    child=out/f"branch_{branch}"
    receipt=read(child/"RESULT.json")
    route_bank=read(child/"ROUTE_BANK.json")
    trace=route_bank["trace"]
    if len(trace["history"])!=settings["outer_iterations"] or trace!=receipt["route_generation"]:
        raise ValueError("Route generation history incomplete")
    if trace["local_calls"]!=len([x for y in trace["history"] for x in y["local_calls"]]):
        raise ValueError("Local call count mismatch")
    previous=trace["initial_route_hash"]
    for record in trace["history"]:
        if record["input_route_hash"]!=previous:
            raise ValueError("Distance search transition mismatch")
        candidates=record["candidate_routes"]
        i=record["selected_index"]
        optimum=min(range(len(candidates)),key=lambda j:candidates[j]["distance_tenths_m"])
        if i!=optimum or record["selected_route_hash"]!=candidates[i]["route_hash"]:
            raise ValueError("Destination was not selected by distance")
        previous=record["selected_route_hash"]
    bank=route_bank["route_bank"]
    if previous!=trace["returned_route_hash"] or classical_reference.digest(route_bank["returned_slots"])!=previous:
        raise ValueError("Returned route bank not bound to the distance search")
    for key,coords in bank.items():
        if key!=classical_reference.digest(coords):
            raise ValueError("Recorded candidate route hash")
    used=receipt["completion"]["candidates"]
    if len(used)>config["max_physical_evaluations_per_branch"] or any(x["route_hash"] not in bank for x in used):
        raise ValueError("Unregistered physical candidate")
    if len({(c["route_hash"],tuple(c["calls"])) for c in used})!=len(used):
        raise ValueError("Duplicate physical candidate")
    if sha(child/"plan.json")!=receipt["plan_sha256"] or receipt["completion"]["initial_physical_hash"]!=base["physical_hash"]:
        raise ValueError("Branch output integrity")
    return read(child/"plan.json"),receipt


def quality(plan,base):
    d,w=F(plan["D_exact"]),F(plan["W_exact"])
    a,b=F(base["D_exact"]),F(base["W_exact"])
    if a<=0 or b<=0:
        raise ValueError("Formal comparisons require positive fixed baselines")
    return dict(D_km=float(d),W_min=float(w),I_dual_B_pct=float(min(100*(a-d)/a,100*(b-w)/b)),
                D_exact=str(d),W_exact=str(w))


F=Fraction


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scale",choices=("S1","S2","S3"),required=True)
    parser.add_argument("--p",type=int,choices=(2,8,16),required=True)
    parser.add_argument("--trial",type=int,choices=range(30),default=0,metavar="0..29")
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--cpus",type=int,nargs=4,required=True)
    parser.add_argument("--controller",type=int,required=True)
    args=parser.parse_args()
    out=args.output.resolve()
    if not out.is_relative_to(GROUP) or not sys.flags.isolated:
        raise ValueError("Use an isolated interpreter and a new output directory within output/iterative_d3")
    for var in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","BLIS_NUM_THREADS","NUMEXPR_NUM_THREADS"):
        if os.environ.get(var)!="1":
            raise ValueError(f"Run with {var}=1")

    policy = dict(host="hayate",worker_cpus=args.cpus,controller_cpu=args.controller,reserve_MiB=36864)
    resources.budget(policy)
    config_file=classical_reference.CONFIG/"protocol.json"
    config=read(config_file)
    file=V7/"MANIFEST.json"
    if sha(file)!=config["formal_v7_manifest_sha256"]:
        raise ValueError("Original formal manifest differs")
    published_or=read(OR_RESULTS/"formal/REGISTRATION.json")["registration"]
    for loc,name in ((Path(classical_reference.__file__),"implementation"),(config_file,"protocol")):
        if sha(loc)!=published_or[name]:
            raise ValueError("OR-Tools comparison code or configuration changed")

    manifest=read(file)
    case=next(c for c in manifest["cases"] if c["scale"]==args.scale and c["outer_index"]==args.trial)
    base_file=V7/args.scale/"B/plan.json"
    if sha(base_file)!=case["initial_plan_sha256"]:
        raise ValueError("Initial plan checksum")
    base=read(base_file)
    problem=load_problem(case["input"],manifest["configuration"]["rest_options"])
    if (problem.fingerprint,problem.od.fingerprint)!=(case["problem_hash"],case["od_hash"]):
        raise ValueError("Formal problem identity")
    duty=load_policy()|{"loading_s":manifest["grouped_conditions"]["loading_s"]}
    classical_reference.independent(problem,base,duty)

    kernel,settings,seed_case,registered_source,kernel_path,kernel_sha=load_kernel(args.p,manifest,args.scale,args.trial,case)
    if sha(kernel_path)!=kernel_sha or len(set(seed_case["branch_seeds"]))!=4:
        raise ValueError("Kernel or branch identity")
    source_observations=Q16/"OBSERVATIONS.csv"
    ref = {r.split(maxsplit=1)[1]:r.split(maxsplit=1)[0] for r in (Q16/"SHA256SUMS").read_text().splitlines()}
    if sha(source_observations)!=ref["OBSERVATIONS.csv"]:
        raise ValueError("Archived comparison values changed")
    references=compare_references(args.scale,args.trial,args.p)

    if out.exists():
        raise FileExistsError(out)
    out.mkdir()
    identities={
        "original_formal_manifest":file, "initial_plan":base_file, "quantum_registration":registered_source,
        "quantum_kernel":kernel_path,"shared_completion":Path(classical_reference.__file__),
        "completion_config":config_file,"archived_comparators":source_observations,
        "route_generator":HERE/"search.py","diagnostic_runner":Path(__file__).resolve(),
    }
    start=out/"REGISTRATION.json"
    dump(start,dict(scope="one exploratory outer trial",scale=args.scale,p=args.p,trial=args.trial,
              problem_hash=problem.fingerprint,od_hash=problem.od.fingerprint,cpu_policy=policy,
              settings=settings,seed_case=seed_case,
              archive_identity={k:dict(path=str(v),sha256=sha(v)) for k,v in identities.items()},
              created_utc=datetime.now(timezone.utc).isoformat()))
    global CONTEXT
    CONTEXT=problem,base,duty,config,settings,seed_case,kernel,args.p
    with resources.acquire(out,sha(start),policy,"qaoa-postrouting-20261201","run",python_flags=("-I","-B")):
        with ProcessPoolExecutor(max_workers=4,mp_context=mp.get_context("fork")) as pool:
            jobs=[pool.submit(worker,b,cpu,out) for b,cpu in enumerate(args.cpus)]
            for job in jobs:
                job.result()
        results=[verified_branch(out,i,base,config,settings) for i in range(4)]
        for p,_ in results:
            classical_reference.independent(problem,p,duty)
        selected=min(range(4),key=lambda b:model.candidate_key(results[b][0],base,branch_id=b))
        plan=results[selected][0]
        dump(out/"plan.json",plan)
        name=f"QAOA p={args.p} route-first"
        rows=[dict(method=name,source="diagnostic",branch=selected,**quality(plan,base))]
        for tag,r in references.items():
            reference_plan=dict(D_exact=r["D_km_exact"],W_exact=r["W_min_exact"])
            rows.append(dict(method=tag,source="archived",branch="",**quality(reference_plan,base)))
        summary=dict(status="PASS",scope="one outer trial for route-first validation",scale=args.scale,p=args.p,trial=args.trial,
                   selected_branch=selected,plan_sha256=sha(out/"plan.json"),statistics=rows,
                   branches=[dict(branch=b,local_calls=x["route_generation"]["local_calls"],
                        route_candidates=x["route_generation"]["distinct_route_assignments"],
                        completion_attempts=x["completion"]["completion_attempts"],
                        feasible_plans=x["completion"]["feasible"],shots=x["route_generation"]["shots"],
                        cpu_s=x["cpu_s"],wall_s=x["wall_s"],**quality(p,base))
                        for b,(p,x) in enumerate(results)],
                   checks=dict(distance_only_search=True,original_OR_tools_completion=True,
                        same_initial_plan=True,independent_validation_of_all_branches=True))
        dump(out/"SUMMARY.json",summary)
        with (out/"COMPARISON.csv").open("x",encoding="utf-8-sig",newline="") as f:
            w=csv.DictWriter(f,rows[0].keys())
            w.writeheader()
            w.writerows(rows)
    print(args.scale,args.p,quality(plan,base),out,flush=True)


if __name__=="__main__":
    main()
