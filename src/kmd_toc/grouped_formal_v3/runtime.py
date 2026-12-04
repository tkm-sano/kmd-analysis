"""Python and dependency binding for formal controller, guard and workers."""
import importlib.util
import json
import os
from pathlib import Path
import site
import subprocess
import sys

from kmd_toc.iterative_v3.io import sha

FLAGS=("-I","-B")
ISOLATION=dict(isolated=1,no_user_site=1,dont_write_bytecode=True,ignore_environment=1,optimize=0)
THREADS=("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","BLIS_NUM_THREADS","NUMEXPR_NUM_THREADS")
PACKAGES=("numpy","scipy","ortools","qiskit","qiskit_aer","pandas","matplotlib")
IMPORTS={
    "analysis":("numpy","scipy","matplotlib"),
    "classical":("numpy","scipy","ortools.constraint_solver.pywrapcp","ortools.sat.python.cp_model"),
    "branch":("numpy","scipy","qiskit","qiskit_aer"),
}
FOREIGN=("LD_LIBRARY_PATH","LD_PRELOAD","PYTHONPATH","PYTHONHOME","PYTHONUSERBASE","CONDA_PREFIX")


def clean_env():
    return {k:v for k,v in os.environ.items() if k not in FOREIGN} | dict.fromkeys(THREADS,"1")


def options():
    return dict(isolated=sys.flags.isolated,no_user_site=sys.flags.no_user_site,
                dont_write_bytecode=sys.dont_write_bytecode,ignore_environment=sys.flags.ignore_environment,
                optimize=sys.flags.optimize)


def provenance():
    origins={name:spec.origin if (spec:=importlib.util.find_spec(name)) else None for name in PACKAGES}
    return dict(options=options(),user_site_enabled=site.ENABLE_USER_SITE,
                origins=origins,threads={k:os.environ.get(k) for k in THREADS})


def require_isolated():
    if options()!=ISOLATION or site.ENABLE_USER_SITE:
        raise ValueError("FORMAL_ISOLATED_PYTHON_REQUIRED")


def check(role, metadata, expected, view, modules):
    require_isolated()
    exe=Path(sys.executable)
    if str(exe)!=metadata["executable"] or sha(exe.resolve())!=metadata["executable_sha256"]:
        raise ValueError(f"CHILD_EXECUTABLE_FINGERPRINT:{role}")
    if provenance()!=expected:
        raise ValueError(f"FORMAL_PROCESS_IMPORT_ORIGIN:{role}")
    view=Path(view)
    std=Path(sys.base_prefix).resolve()
    prefix=Path(sys.prefix).resolve()
    local={view/"scripts",view/"src"}
    for element in sys.path:
        path=Path(element)
        if (not element or (path.resolve() not in local and not path.resolve().is_relative_to(std)
                            and not path.resolve().is_relative_to(prefix))):
            raise ValueError("FORMAL_EXTERNAL_IMPORT_PATH")
    for module in modules:
        path=Path(module.__file__).resolve()
        if not any(path.is_relative_to(x) for x in local):
            raise ValueError(f"FORMAL_RESEARCH_MODULE_OUTSIDE_MIRROR:{module.__name__}")


def probe(executable, role, view, *, imports=False):
    """Probe through the same flags and native-thread environment as launch."""
    code="""
import importlib, json, sys
from pathlib import Path
view=Path(sys.argv[1])
sys.path[:0]=[str(view/'src'),str(view/'scripts')]
from kmd_toc.grouped_formal_v3 import runtime
runtime.require_isolated()
result=runtime.provenance()
prefix=Path(sys.prefix).resolve()
if any(not Path(path).resolve().is_relative_to(prefix) for path in result['origins'].values() if path):
    raise ValueError('FORMAL_DEPENDENCY_OUTSIDE_ENVIRONMENT')
if not Path(runtime.__file__).resolve().is_relative_to(view/'src'):
    raise ValueError('FORMAL_RUNTIME_MODULE_OUTSIDE_MIRROR')
for name in json.loads(sys.argv[2]):
    importlib.import_module(name)
print(json.dumps(result))
"""
    value=subprocess.check_output([executable,*FLAGS,"-c",code,str(view),
                                    json.dumps(IMPORTS[role] if imports else ())],env=clean_env(),text=True,timeout=90)
    return json.loads(value)
