"""endSim() with no run paused: before any run, after a run ended, after a refusal.

Engines after RAMSES v4.00 return -2 from continue_simul when no simulation
is paused (SPS-L/stepss-ramses#45); v4.00 and earlier take the standalone
route and fail with -1 on "Load records". endSim() must not reach the engine
in either case: ending a run that is not paused has nothing to do, and
returns 0.

Set STEPSS_RAMSES_LIB_DIR to run these against a locally built ramses.so
instead of the bundled one.
"""

import gc
import os
import shutil
from pathlib import Path

import pytest

import stepss
from stepss.globals import RAMSESError

pytestmark = [
    pytest.mark.filterwarnings("ignore:Simulator with number:UserWarning"),
    pytest.mark.filterwarnings("ignore:Overwriting the internal DLL:UserWarning"),
]

LIB_DIR = os.environ.get("STEPSS_RAMSES_LIB_DIR") or None
CASE_DIR = Path(__file__).resolve().parents[1] / "examples" / "eigenanalysis"
CASE_FILES = ("lf.dat", "dyn_noPSS.dat", "solveroptions.dat", "nothing.dst",
              "obs.dat")


@pytest.fixture
def kundur(tmp_path, monkeypatch):
    """A fresh simulator and the Kundur no-PSS case in its own directory."""
    for name in CASE_FILES:
        shutil.copy(CASE_DIR / name, tmp_path / name)
    monkeypatch.chdir(tmp_path)
    case = stepss.cfg()
    case.addData("lf.dat")
    case.addData("dyn_noPSS.dat")
    case.addData("solveroptions.dat")
    case.addDst("nothing.dst")
    case.addObs("obs.dat")
    case.addTrj("out.trj")
    case.addOut("out.trace")
    # The engine state lives in the shared library, which is unloaded only
    # once no simulator in the process is alive.
    gc.collect()
    assert stepss.sim.ramsesCount == 0
    ram = stepss.sim(LIB_DIR)
    yield ram, case, tmp_path
    del ram
    gc.collect()


def test_endSim_before_any_run_returns_0(kundur):
    ram, _, _ = kundur
    assert ram.endSim() == 0


def test_endSim_after_a_run_that_ended_returns_0(kundur):
    ram, case, _ = kundur
    ram.execSim(case)
    assert ram.endSim() == 0


def test_endSim_after_a_runSsa_refusal_returns_0(kundur):
    ram, case, work = kundur
    # A state limit below the 70 states of the case makes the engine refuse
    # the analysis, and a refusal ends the run.
    options = work / "solveroptions.dat"
    text = options.read_text()
    assert "$SCHEME DE" in text
    options.write_text(text.replace("$SCHEME DE", "$EIG_MAX_STATES 1 ;\n$SCHEME DE"))
    ram.execSim(case, 0.0)
    with pytest.raises(RAMSESError, match="EIG_MAX_STATES"):
        ram.runSsa("ssa")
    assert ram.endSim() == 0


def test_endSim_twice_on_a_paused_run_returns_0(kundur):
    ram, case, _ = kundur
    ram.execSim(case, 1.0)
    assert ram.endSim() == 0
    assert ram.getEndSim() == 1
    assert ram.endSim() == 0


def test_contSim_after_a_run_that_ended_still_raises(kundur):
    """Resuming nothing is a caller error, unlike ending nothing."""
    ram, case, _ = kundur
    ram.execSim(case)
    with pytest.raises(RAMSESError):
        ram.contSim(ram.getInfTime())
