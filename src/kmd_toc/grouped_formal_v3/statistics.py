"""Exact contrasts on published physical metrics, followed by descriptive output."""
import csv
from fractions import Fraction
from pathlib import Path
from statistics import mean

from kmd_toc.descriptive_v1.statistics import summary
from kmd_toc.grouped_formal_v3 import METHODS, SCALES
from kmd_toc.iterative_v3.io import dump

PHYSICAL = ("D_km", "W_min")
AMOUNTS = ("D_reduction_km", "W_reduction_min")
RATES = ("D_reduction_percent", "W_reduction_percent", "I_dual_B_percent")
REFERENCE = ("D_km_per_parcel", "W_min_per_operation")
B_CONTRASTS = tuple(("B", method) for method in METHODS)
METHOD_CONTRASTS = ((METHODS[0], METHODS[1]), (METHODS[0], METHODS[2]), (METHODS[1], METHODS[2]))


def exact(value):
    if isinstance(value, Fraction):
        return value
    return Fraction(str(value))


def physical(plan):
    values = exact(plan["D_exact"]), exact(plan["W_exact"])
    if min(values) < 0:
        raise ValueError("NEGATIVE_PHYSICAL_METRIC")
    return values


def observations(plan, reference):
    d, w = physical(plan)
    bd, bw = physical(reference)
    reduction_d, reduction_w = bd-d, bw-w
    rd = 100*reduction_d/bd if bd else None
    rw = 100*reduction_w/bw if bw else None
    parcels, operations = plan["parcels"], plan["active_vehicles"]
    if any(type(n) is not int or n <= 0 for n in (parcels, operations)):
        raise ValueError("MISSING_POSITIVE_RESEARCH_DENOMINATOR")
    return dict(zip((*PHYSICAL, *AMOUNTS, *RATES, *REFERENCE),
                    (d, w, reduction_d, reduction_w, rd, rw,
                     min(rd, rw) if rd is not None and rw is not None else None,
                     d/parcels, w/operations)))


def json_values(value):
    if isinstance(value, Fraction):
        return float(value)
    if isinstance(value, dict):
        return {k: json_values(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [json_values(v) for v in value]
    return value


def describe(values):
    known = [v for v in values if v is not None]
    stats = summary([float(v) for v in known])
    stats.pop("formal_J")
    stats["mean"] = mean(known) if known else None
    stats["undefined_valid_count"] = len(values) - len(known)
    return stats


def difference(values, left, right, *, improvement):
    a, b = values.get(left), values.get(right)
    if a is None or b is None:
        return None
    return (a-b) if improvement else (b-a)


def audit_pair(first, second):
    """The collector supplies identity derived from both sealed branch histories."""
    return (first.get("crn") is not None and first["crn"] == second.get("crn")
            and first["trial_id"] == second["trial_id"])


def paired_control(items):
    arms = [{x["trial_id"]: x for x in items[m] if x["plan"] is not None} for m in METHODS[1:]]
    pairs = []
    for trial in sorted(arms[0].keys() & arms[1].keys()):
        first, second = (arm[trial] for arm in arms)
        if audit_pair(first, second):
            d0, w0 = physical(first["plan"])
            d1, w1 = physical(second["plan"])
            pairs.append(dict(trial_id=trial, D_reduction_km=d0-d1, W_reduction_min=w0-w1))
    return dict(pairs=pairs, J_pair=len(pairs), unverified_common=len(arms[0].keys() & arms[1].keys())-len(pairs),
                strict_dual_count=sum(r["D_reduction_km"]>0 and r["W_reduction_min"]>0 for r in pairs),
                strict_dual_fraction=(Fraction(sum(r["D_reduction_km"]>0 and r["W_reduction_min"]>0
                                                   for r in pairs),len(pairs)) if pairs else None),
                statistics={name:describe([r[name] for r in pairs]) for name in AMOUNTS})


def summarize(fixed, records, *, source_kind, planned=30):
    if source_kind not in ("FORMAL", "SAVED_PILOT", "SYNTHETIC"):
        raise ValueError("UNKNOWN_DATA_SOURCE")
    index = {}
    for row in records:
        key = row["scale"], row["method"], row["trial_id"]
        if key in index or key[0] not in SCALES or key[1] not in METHODS:
            raise ValueError("INVALID_OR_DUPLICATE_OUTER_TRIAL")
        index[key] = row
    result = {}
    for scale in SCALES:
        reference = fixed[scale]
        bd, bw = physical(reference)
        items = {m: [r for (s, registered, _), r in index.items() if s == scale and m == registered]
                 for m in METHODS}
        if any(len(rows)>planned or (source_kind=="FORMAL" and len(rows)!=planned) for rows in items.values()):
            raise ValueError("PLANNED_CASE_INVENTORY_MISMATCH")
        observed, status = {}, []
        for method, rows in items.items():
            observed[method] = []
            for row in rows:
                status.append({k:v for k,v in row.items() if k not in ("plan","crn")})
                if (row["plan"] is not None) != (row["state"] == "NORMAL_COMPLETE"):
                    raise ValueError("OBSERVATION_STATE_CONFLICT")
                if row["plan"] is None:
                    continue
                values = observations(row["plan"], reference)
                observed[method].append(dict(trial_id=row["trial_id"], **values,
                                             D_exact=str(values["D_km"]), W_exact=str(values["W_min"]),
                                             parcels=row["plan"]["parcels"], active_trips=row["plan"]["active_trips"],
                                             research_operations=row["plan"]["active_vehicles"],
                                             physical_hash=row["plan"]["physical_hash"]))
        stats = {method: {key:describe([r[key] for r in rows]) for key in (*PHYSICAL,*AMOUNTS,*RATES,*REFERENCE)}
                 for method,rows in observed.items()}
        means = {m:{k:v["mean"] for k,v in ms.items()} for m,ms in stats.items()}
        means["B"] = dict(zip(PHYSICAL,(bd,bw)))
        table1 = [dict(method="B", planned="fixed", valid="fixed", D_km=bd,D_SD=None,W_min=bw,W_SD=None)]
        table1.extend(dict(method=m,planned=planned,valid=len(observed[m]), D_km=means[m]["D_km"],
                           D_SD=stats[m]["D_km"]["SD"],W_min=means[m]["W_min"],W_SD=stats[m]["W_min"]["SD"])
                      for m in METHODS)
        values = {(m,key):v for m,ms in means.items() for key,v in ms.items()}
        table2 = []
        for a,b in (*B_CONTRASTS,*METHOD_CONTRASTS):
            pair = ((a,"D_km"),(b,"D_km"))
            table2.append(dict(baseline=a, candidate=b, D_reduction_km=difference(values,*pair,improvement=True),
                               W_reduction_min=difference(values,(a,"W_min"),(b,"W_min"),improvement=True)))
        table3 = [dict(method=m,**{k:means[m][k] for k in RATES},
                       **{k+"_SD":stats[m][k]["SD"] for k in RATES}) for m in METHODS]
        table4 = [dict(baseline=a,candidate=b,
                       D_pp=difference(values,(a,RATES[0]),(b,RATES[0]),improvement=False),
                       W_pp=difference(values,(a,RATES[1]),(b,RATES[1]),improvement=False))
                  for a,b in METHOD_CONTRASTS]

        # Assert the table identities using exact fractions, before serialization.
        for row in table2[:3]:
            m=row["candidate"]
            for physical_amount, rate, baseline in zip(AMOUNTS,RATES,(bd,bw)):
                amount=row[physical_amount]
                expected=100*amount/baseline if amount is not None and baseline else None
                if amount!=means[m][physical_amount] or expected!=means[m][rate]:
                    raise ValueError("FIXED_REFERENCE_TABLE_ARITHMETIC_MISMATCH")
        for raw, rate in zip(table2[3:],table4):
            for amount, pp, baseline in zip(AMOUNTS,("D_pp","W_pp"),(bd,bw)):
                expected=100*raw[amount]/baseline if raw[amount] is not None and baseline else None
                if expected!=rate[pp]:
                    raise ValueError("METHOD_CONTRAST_TABLE_ARITHMETIC_MISMATCH")
        q = means["D_quantum"]
        inputs = (q[RATES[0]],q[RATES[1]],table4[1]["D_pp"],table4[1]["W_pp"])
        conditions = [v>0 if v is not None else None for v in inputs]
        decision = ("NOT_EVALUATED" if any(v is None for v in conditions) else
                    "DESCRIPTIVELY_SUPPORTED" if all(conditions) else "CONDITIONS_NOT_MET")
        result[scale] = dict(table1=table1,table2=table2,table3=table3,table4=table4,
                             hypothesis=dict(conditions=dict(zip(("Q_D_positive","Q_W_positive","Q_D_above_C","Q_W_above_C"),
                                                                 conditions)),decision=decision),
                             statistics=stats, observations=observed, status=status,
                             paired_control=paired_control(items))
    return dict(source_kind=source_kind, administrative_A="EXTERNAL_REFERENCE_ONLY",
                estimand="fixed demand/OD; conditional on each method's valid completion",
                hypothesis_testing=False, arithmetic="exact rational before output conversion", scales=result)


def write_report(report, destination, *, figures=True):
    destination = Path(destination)
    destination.mkdir(parents=True,exist_ok=False)
    dump(destination/"REPORT.json",json_values(report))
    for scale, result in report["scales"].items():
        for table in ("table1","table2","table3","table4"):
            rows = json_values(result[table])
            with (destination/f"{scale}_{table}.csv").open("x",encoding="utf-8",newline="") as stream:
                writer=csv.DictWriter(stream,fieldnames=("source_kind",*rows[0]))
                writer.writeheader()
                writer.writerows(dict(source_kind=report["source_kind"],**r) for r in rows)
    if figures:
        plot(report,destination)


def plot(report,destination):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    for scale,result in report["scales"].items():
        for group,metrics in (("physical",PHYSICAL),("fixed_B_reduction",RATES)):
            fig,axes=plt.subplots(2,len(metrics),figsize=(4.4*len(metrics),7),squeeze=False,layout="constrained")
            for column,metric in enumerate(metrics):
                box,avg=axes[:,column]
                sizes=[]
                for pos,method in enumerate(METHODS,1):
                    s=json_values(result["statistics"][method][metric])
                    sizes.append(s["J"])
                    if s["J"]>1:
                        box.bxp([dict(med=s["median"],q1=s["Q1"],q3=s["Q3"],whislo=s["whisker_low"],
                                      whishi=s["whisker_high"],fliers=s["outliers"])],positions=[pos],manage_ticks=False)
                    elif s["J"]==1:
                        box.plot(pos,s["mean"],"o")
                    if s["J"]:
                        avg.errorbar(pos,s["mean"],yerr=s["SD"],fmt="o")
                ref=(result["table1"][0][metric] if metric in PHYSICAL else
                     0 if all(result["table1"][0][k]>0 for k in (
                        PHYSICAL[:1] if metric==RATES[0] else PHYSICAL[1:] if metric==RATES[1] else PHYSICAL)) else None)
                for ax in (box,avg):
                    if ref is not None:
                        ax.axhline(float(ref),linestyle=":",color="gray")
                    ax.set_xticks([1,2,3],labels=[f"{m}\nJ={n}" for m,n in zip(METHODS,sizes)],fontsize=8)
                    ax.set_xlim(.5,3.5)
                    ax.set_ylabel(metric)
            fig.suptitle(f"{report['source_kind']} | {scale} | top: boxplot / bottom: mean ± sample SD")
            fig.savefig(destination/f"{scale}_{group}.svg")
            plt.close(fig)
