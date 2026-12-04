"""Audit and summarize the route-first rerun using only outer trials for statistics."""
from collections import Counter
import csv
from fractions import Fraction as F
from itertools import product
from pathlib import Path
from statistics import mean,median,stdev
import os

import run as single
from kmd_toc.iterative_v3.io import atomic,read,sha

DEPTHS=(2,8,16)
SCALES=("S1","S2","S3")
FIELDS=("D_km","W_min","I_dual_B_pct")
OLD_METHOD={2:"D_quantum",8:"D_quantum_p8_n6",16:"D_quantum_p16_n6"}


def verify(ok,message):
    if not ok:
        raise ValueError(message)


def save_csv(path,rows):
    columns=list(dict.fromkeys(k for row in rows for k in row))
    interim=path.with_name(f".{path.name}.{os.getpid()}.pending")
    with interim.open("x",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,columns)
        writer.writeheader()
        writer.writerows(rows)
    interim.replace(path)


def observations(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def metrics(plan,d_base,w_base):
    d,w=F(plan["D_exact"]),F(plan["W_exact"])
    d_cut=100*(d_base-d)/d_base
    w_cut=100*(w_base-w)/w_base
    return d,w,min(d_cut,w_cut)


def ordered_quantile(numbers,q):
    a=sorted(numbers)
    pos=F(len(a)-1)*q
    i=int(pos)
    return a[i]+(pos-i)*(a[min(i+1,len(a)-1)]-a[i])


def archived_group():
    by={}
    for row in observations(single.Q16/"OBSERVATIONS.csv"):
        keys=(row["scale"],row["method"])
        by.setdefault(keys,[]).append(row)
    for s in SCALES:
        for m in ("B","C_stochastic",*OLD_METHOD.values()):
            verify(len(by[s,m])==(1 if m=="B" else 30),"Archive roster")
    return by


def all_stats(scale,method,rows):
    written=[]
    for f in FIELDS:
        values=[F(row[f"{f}_exact"]) for row in rows]
        values_report=[mean(values),stdev(values) if len(values)>1 else None,median(values),min(values),max(values),
                       ordered_quantile(values,F(1,4)),ordered_quantile(values,F(3,4))]
        written.append(dict(scale=scale,method=method,metric=f,n=len(values)) |
                       dict(zip(("mean","sample_sd","median","min","max","q1","q3"),
                                (None if v is None else float(v) for v in values_report))))
    return written


def pair_comparison(scale,method,reference,new,old):
    x=[tuple(F(r[f"{k}_exact"]) for k in FIELDS) for r in new]
    y=[tuple(F(r[f"{k}_exact"]) for k in FIELDS) for r in old]
    d,w,i=zip(*x)
    rd,rw,ri=zip(*y)
    return dict(scale=scale,method=method,reference=reference,
                mean_new_minus_ref_D_km=float(mean(d)-mean(rd)),mean_new_minus_ref_W_min=float(mean(w)-mean(rw)),
                mean_new_minus_ref_I_dual_pp=float(mean(i)-mean(ri)),
                both_means_improve=mean(d)<mean(rd) and mean(w)<mean(rw),
                I_dual_wins_all_pairs=sum(u>v for u,v in product(i,ri)),
                I_dual_ties_all_pairs=sum(u==v for u,v in product(i,ri)),
                both_physical_wins_all_pairs=sum(a<c and b<e for (a,b,_),(c,e,_) in product(x,y)),
                exceeds_max_reference_score=sum(v>max(ri) for v in i),
                improves_both_reference_minima=sum(a<min(rd) and b<min(rw) for a,b,_ in x),
                n_outer_each=30,n_all_pairs=900)


def depth_rows(out,cfg):
    depth=cfg["depth"]
    method=f"D_quantum_postrouting_p{depth}"
    sources=archived_group()
    rows=[]
    branches=[]
    max_eval=cfg["settings"]["quantum"]["optimizer_max_evaluations"]
    for case in sorted(cfg["cases"],key=lambda k:(k["scale"],k["ordinal"])):
        s=case["scale"]
        ident=f"{s}_T{case['ordinal']:03d}"
        folder=out/f"p{depth}"/"trials"/ident
        trial=read(folder/"TRIAL.json")
        plan=read(folder/"plan.json")
        verify(trial["status"]=="PASS" and sha(folder/"plan.json")==trial["plan_sha256"],"Trial integrity")
        base=sources[s,"B"][0]
        d0,w0=F(base["D_km_exact"]),F(base["W_min_exact"])
        vals=metrics(plan,d0,w0)
        verify(tuple(F(trial[k]) for k in ("D_exact","W_exact"))==vals[:2] and trial["I_dual_B_pct"]==float(vals[2]),
               "Published metrics and fixed denominator")
        n_calls=trial_shots=0
        branch_summaries=[]
        for b in range(4):
            home=folder/f"branch_{b}"
            r=read(home/"RESULT.json")
            trace=r["route_generation"]
            phase=r["completion"]
            verify(r["seed"]==case["branch_seeds"][b] and r["depth"]==depth and
                   r["plan_sha256"]==sha(home/"plan.json") and len(trace["history"])==10,
                   "Branch contract")
            p=read(home/"plan.json")
            histories=[c for it in trace["history"] for c in it["local_calls"]]
            verify(0<len(histories)==trace["local_calls"]<=10,"Complete local call inventory")
            calls=sorted(home.glob("iteration_*/local_000/solver/RESULT.json"))
            verify(len(calls)==len(histories),"Saved quantum results")
            training=shots=0
            for q,h in zip(calls,histories):
                item=read(q)
                inputs=read(q.parent/"CALL.json")
                e=item["training_evaluations"]
                verify(item["p"]==inputs["p"]==depth and len(inputs["problem"]["ids"])==cfg["settings"]["local_order_size"] and
                       0<e<=max_eval and item["total_shots_actual"]==1000*e+10000 and
                       item["total_shots_actual"]==h["shots"] and item["problem_hash"]==h["case_hash"],
                       "Quantum evaluation or shots contract")
                training+=e
                shots+=item["total_shots_actual"]
            verify(shots==trace["shots"] and phase["completion_attempts"]<=70,"Spectrum or physical evaluation cap")
            n_calls+=len(calls)
            trial_shots+=shots
            b_metrics=metrics(p,d0,w0)
            branch_summaries.append(dict(scale=s,trial=ident,method=method,branch=b,seed=r["seed"],
                           initial_hash=phase["initial_physical_hash"],selected=(b==trial["branch"]),
                           local_calls=len(calls),training_evaluations=training,shots=shots,
                           distinct_route_assignments=trace["distinct_route_assignments"],
                           completion_attempts=phase["completion_attempts"],feasible_plans=phase["feasible"],
                           cpu_s=r["cpu_s"],wall_s=r["wall_s"],**{f+"_exact":str(v) for f,v in zip(FIELDS,b_metrics)}))
        verify(trial_shots==trial["shots"] and trial["branch_count"]==4 and
               len({r["initial_hash"] for r in branch_summaries})==1,"Trial branch resource or start")
        branches.extend(branch_summaries)
        rows.append(dict(method=method,scale=s,outer=case["ordinal"],trial_id=ident,depth=depth,
                         local_order_size=cfg["settings"]["local_order_size"],branch=trial["branch"],physical_hash=trial["physical_hash"],
                         cpu_s=trial["cpu_s"],max_branch_wall_s=trial["max_branch_wall_s"],local_calls=n_calls,
                         completion_attempts=trial["physical_attempts"],shots=trial_shots) |
                    {f+"_exact":str(v) for f,v in zip(FIELDS,vals)}|{f:float(v) for f,v in zip(FIELDS,vals)})
    verify(len(rows)==90 and len(branches)==360,"Formal outer/branch totals")
    return rows,branches,sources


def summarize_depth(out,cfg):
    depth=cfg["depth"]
    target=out/f"p{depth}"
    rows,branches,archive=depth_rows(out,cfg)
    method=rows[0]["method"]
    stats=[]
    comparisons=[]
    for s in SCALES:
        current=[r for r in rows if r["scale"]==s]
        stats.extend(all_stats(s,method,current))
        for ref in ("C_stochastic",OLD_METHOD[depth]):
            comparisons.append(pair_comparison(s,method,ref,current,archive[s,ref]))
    save_csv(target/"OBSERVATIONS.csv",rows)
    save_csv(target/"BRANCHES.csv",branches)
    save_csv(target/"SUMMARY.csv",stats)
    save_csv(target/"COMPARISONS.csv",comparisons)
    atomic(target/"VERIFICATION.json",dict(status="PASS",trials=90,branches=360,
           local_calls=sum(x["local_calls"] for x in rows),shots=sum(x["shots"] for x in rows),
           hashes={k:sha(target/k) for k in ("OBSERVATIONS.csv","BRANCHES.csv","SUMMARY.csv","COMPARISONS.csv")}))


def summarize_all(out):
    new=[]
    comparisons=[]
    verifications={}
    for depth in DEPTHS:
        d=out/f"p{depth}"
        v=read(d/"VERIFICATION.json")
        verify(v["status"]=="PASS" and all(sha(d/k)==wanted for k,wanted in v["hashes"].items()),"Depth summary inventory")
        new.extend(observations(d/"OBSERVATIONS.csv"))
        comparisons.extend(observations(d/"COMPARISONS.csv"))
        verifications[str(depth)]=v
    base=observations(single.Q16/"OBSERVATIONS.csv")
    merged=base+new
    stats=[]
    for key in dict.fromkeys((r["scale"],r["method"]) for r in merged):
        rows=[r for r in merged if (r["scale"],r["method"])==key]
        stats.extend(all_stats(*key,rows))
    save_csv(out/"OBSERVATIONS.csv",merged)
    save_csv(out/"SUMMARY.csv",stats)
    save_csv(out/"COMPARISONS.csv",comparisons)
    atomic(out/"VERIFICATION.json",dict(status="PASS",new_outer_trials=len(new),branches=1080,
                                        references_outer_trials=360,depths=verifications))
    files=("REGISTRATION.json","OBSERVATIONS.csv","SUMMARY.csv","COMPARISONS.csv","VERIFICATION.json")
    checksum=out/"SHA256SUMS"
    interim=out/".SHA256SUMS.pending"
    interim.write_text("".join(f"{sha(out/name)}  {name}\n" for name in files))
    interim.replace(checksum)
