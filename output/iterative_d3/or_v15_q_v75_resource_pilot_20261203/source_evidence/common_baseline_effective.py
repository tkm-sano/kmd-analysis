"""Boundaries and provenance shared by the two pilot launchers."""
from hashlib import file_digest
from pathlib import Path
from time import monotonic_ns, process_time_ns
import json
import os
import platform
import resource
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
GROUP = ROOT / "output/iterative_d3"
OR = GROUP / "formal_J30_grouped_v7_20261126"
Q = GROUP / "qaoa_comparison_v7_common_reception_20261201"
OUT = GROUP / "or_v15_q_v75_resource_pilot_20261203"
SUPPLEMENT = GROUP / "economic_supplementary_experiments_20261202_v1"
SCALES = ("S1", "S2", "S3")
THREADS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "BLIS_NUM_THREADS", "NUMEXPR_NUM_THREADS")
OR_SHA = "bd834714b614d3bd7e1f7f8eae4b5de9afbdb90b9c9516b22b7b58c0aaa78e9f"
Q_SHA = "f4d122b2799a640668f0faea31fa1f2984a36aa3f2a554dc2fdda7f9c3e030a5"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def dump(path, value):
    pending = path.with_name(f".{path.name}.{uuid4().hex}.pending")
    try:
        with pending.open("x", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write("\n")
        os.link(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def pins():
    require(sha(OR/"MANIFEST.json") == OR_SHA and sha(Q/"DESIGN.json") == Q_SHA, "frozen registrations")
    original, design = read(OR/"MANIFEST.json"), read(Q/"DESIGN.json")
    require(read(Q/"REGISTRATION.json")["design_sha256"] == Q_SHA, "Q design provenance")
    for registered in (original["input_hashes"], design["sha256"],
                       read(GROUP/"qaoa_postrouting_formal_20261201_v1/REGISTRATION.json")["initial_and_reference_pins"]):
        for source, digest in registered.items():
            require(sha(Path(source)) == digest, f"source hash: {source}")
    return original, design


def check_runtime(expected):
    require(platform.python_version() == expected and sys.flags.isolated and sys.dont_write_bytecode,
            "registered isolated Python")
    require(all(os.environ.get(n) == "1" for n in THREADS), "native single threading")


def cpu_topology(cpu):
    base = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology")
    return {name: (base/name).read_text().strip() for name in ("physical_package_id", "core_id", "thread_siblings_list")}


def snapshot():
    return monotonic_ns(), process_time_ns()


def children_cpu_ns():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((usage.ru_utime + usage.ru_stime) * 10**9)


def get_rss(pid):
    try:
        rss = int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        affinity = sorted(os.sched_getaffinity(pid))
        return dict(pid=pid, rss_bytes=rss, affinity=affinity)
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        return dict(pid=pid, rss_bytes=None, affinity=None)


def sample(pids):
    now = monotonic_ns()
    return dict(monotonic_ns=now, processes=[get_rss(pid) for pid in pids])


def existing_worker_samples():
    """Host load is context only and measured without modifying other jobs."""
    return Path("/proc/loadavg").read_text().strip()
