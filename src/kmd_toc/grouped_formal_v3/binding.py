"""Immutable scientific contract and method-specific external authorizations."""
from collections import Counter
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat
from unittest.mock import patch

from kmd_toc.grouped_formal_v3 import METHODS, SCALES
from kmd_toc.iterative_d3_ops import resources
from kmd_toc.iterative_v3.io import read, sha

VERSION="grouped-formal-v7-20261126"
EXEC_NAMES={"run_grouped_formal_v2.py","run_grouped_loading_v2.py","run_grouped_qaoa_size_pilot.py",
            "run_iterative_d3_ops_v3.py","run_iterative_d3_v2.py","run_iterative_d3.py",
            "run_iterative_v3.py","run_iterative_v3_study.py","run_nkr_unlimited.py",
            "run_nkr_unlimited_20261121.py"}
LEGACY_ACTIONS={"run","resume","pilot","resume-pilot","_branch","_classical","_guard","_worker","worker"}


def require_hashes(pins):
    for name,digest in pins.items():
        if sha(name)!=digest:
            raise ValueError(f"FORMAL_HASH_MISMATCH:{name}")


def home_path(path):
    path=Path(path)
    if not path.is_absolute() or path!=path.resolve() or not path.is_relative_to(Path.home().resolve()):
        raise ValueError(f"FORMAL_HOME_PATH_REQUIRED:{path}")
    return path


def private(path):
    root=home_path(path)
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    info=root.stat()
    if root.is_symlink() or not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode & 0o077:
        raise ValueError("UNSAFE_FORMAL_HOME_REGISTRY")
    return root


def load(out, view, *, full=False):
    out,view=home_path(out),home_path(view)
    path=out/"MANIFEST.json"
    m, freeze=read(path),read(out/"FREEZE_RECORD.json")
    digest=sha(path)
    if (m["registration_version"],m["stage"],m["registration_status"],m["formal_activation"],
            m["launch_authorized"],freeze["status"],freeze["manifest_sha256"],m["execution_view"],m["output"]) != (
            VERSION,"formal","FROZEN",False,False,"HOLD",digest,str(view),str(out)):
        raise ValueError("FORMAL_REGISTRATION_BINDING")
    require_hashes({out/k:v for k,v in m["registration_hashes"].items()})
    binding=read(out/"MIRROR_BINDING.json")
    if (binding["execution_view"]!=str(view) or binding["runtime_registry"]!=m["execution_management"]["registry"]):
        raise ValueError("FORMAL_MIRROR_BINDING")
    if not full:
        return m,digest
    pins=m["code_hashes"] | binding["additional_dependencies"]
    require_hashes({view/k:v for k,v in pins.items()})
    present={str(p.relative_to(view)) for p in view.rglob("*") if p.is_file() or p.is_symlink()}
    if present!=pins.keys() or any(p.is_symlink() for p in view.rglob("*")):
        raise ValueError("FORMAL_MIRROR_FILE_INVENTORY")
    require_hashes(m["input_hashes"] | m["evidence_hashes"] | m["parent_hashes"])
    require_hashes({out/"SEEDS.csv":m["seed_table"]["sha256"]} |
                   {out/s/"B/plan.json":r["plan_sha256"] for s,r in m["fixed_initials"].items()})
    if (Counter(c["scale"] for c in m["cases"]) != {s:30 for s in SCALES}
            or len({c["trial_id"] for c in m["cases"]})!=90
            or m["formal_J"]!=30 or m["configuration"]["search"]["local_order_size"]!=12
            or set(m["fixed_initials"])!=set(SCALES)):
        raise ValueError("FORMAL_CASE_CONTRACT")
    return m,digest


def authorization(out, digest, method, *, d_contract):
    if method not in METHODS:
        raise ValueError("UNKNOWN_FORMAL_METHOD")
    path=out/"approvals"/f"{method}.json"
    if not path.is_file():
        raise ValueError(f"METHOD_START_HOLD:{method}")
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("UNSAFE_APPROVAL_PATH")
    value=read(path)
    if (value["manifest_sha256"],value["method"],value["decision"],value["D_contract_sha256"]) != (
            digest,method,"GO",d_contract) or not all(isinstance(value.get(k),str) and value[k].strip()
                                                   for k in ("researcher_approval","approved_at")):
        raise ValueError("SCOPE_APPROVAL_MISMATCH")
    report=home_path(value["independent_prestart_audit"]["path"])
    require_hashes({report:value["independent_prestart_audit"]["sha256"]})
    review=read(report)
    if (review["decision"],review["manifest_sha256"])!=("PASS",digest) or method not in review["methods"]:
        raise ValueError("INDEPENDENT_AUDIT_DID_NOT_APPROVE_SCOPE")
    return sha(path)


def legacy_processes():
    found=[]
    for path in Path("/proc").iterdir():
        if not path.name.isdecimal():
            continue
        try:
            if path.stat().st_uid!=os.getuid():
                continue
            argv=(path/"cmdline").read_bytes().decode(errors="replace").split("\0")
            if any(Path(x).name in EXEC_NAMES for x in argv) and LEGACY_ACTIONS.intersection(argv):
                found.append(int(path.name))
        except (FileNotFoundError,ProcessLookupError,PermissionError):
            continue
    return found


@contextmanager
def legacy_interlock():
    """Join a pre-existing legacy flock, without creating or requiring a /tmp registry."""
    lock=Path(f"/tmp/kmd-d3-hayate-lease-{os.getuid()}/LEASE.lock")
    fd=None
    try:
        try:
            fd=os.open(lock,os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            pass
        if fd is not None:
            info=os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid():
                raise ValueError("UNSAFE_EXISTING_LEGACY_LOCK")
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise resources.Unavailable("LEGACY_LEASE_BUSY") from exc
        if live:=legacy_processes():
            raise resources.Unavailable(f"LEGACY_PROCESS_RUNNING:{live}")
        yield fd
    finally:
        if fd is not None:
            os.close(fd)


@contextmanager
def home_registry(path):
    root=private(path)
    with patch.object(resources,"registry_path",lambda:root):
        yield root
