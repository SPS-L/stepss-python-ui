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


def kundur_case(tag="out"):
    """The Kundur no-PSS case, writing <tag>.trj and <tag>.trace."""
    case = stepss.cfg()
    case.addData("lf.dat")
    case.addData("dyn_noPSS.dat")
    case.addData("solveroptions.dat")
    case.addDst("nothing.dst")
    case.addObs("obs.dat")
    case.addTrj(tag + ".trj")
    case.addOut(tag + ".trace")
    return case


@pytest.fixture
def work(tmp_path, monkeypatch):
    """The Kundur no-PSS case files in their own directory, and no simulator alive."""
    for name in CASE_FILES:
        shutil.copy(CASE_DIR / name, tmp_path / name)
    monkeypatch.chdir(tmp_path)
    # The engine state lives in the shared library, which is unloaded only
    # once no simulator in the process is alive.
    gc.collect()
    assert stepss.sim.ramsesCount == 0
    return tmp_path


@pytest.fixture
def kundur(work):
    """A fresh simulator and the Kundur no-PSS case in its own directory."""
    ram = stepss.sim(LIB_DIR)
    yield ram, kundur_case(), work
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


# Two simulators alive at once on one library drive one engine: loading a
# path that is already loaded returns the same library, whose module
# variables are the engine's state. Whether a run is paused is a fact about
# that engine, so every simulator on it must see the same answer.

@pytest.fixture
def two(kundur):
    """A second simulator on the same library, and a case for it."""
    ram, case, _ = kundur
    other = stepss.sim(LIB_DIR)
    assert other._ramseslib._handle == ram._ramseslib._handle
    yield ram, other, case, kundur_case("other")
    del other
    gc.collect()


def test_endSim_ends_a_run_paused_through_another_simulator(two):
    a, b, case, _ = two
    a.execSim(case, 1.0)
    assert b.endSim() == 0
    assert a.getEndSim() == 1


def test_endSim_after_another_simulator_ran_to_the_end_returns_0(two):
    a, b, case, case2 = two
    a.execSim(case, 1.0)
    # Loading a case ends the run the engine had paused.
    b.execSim(case2, b.getInfTime())
    assert a.endSim() == 0


# The STOP time a run is checked against, and the trace file quoted when it
# falls short, belong to the case the engine has loaded, whichever simulator
# loaded it.

def stopping_at(case, work, stop):
    """*case* with a disturbance file that does nothing until *stop* seconds."""
    dst = work / ("stop%g.dst" % stop)
    dst.write_text("0.000 CONTINUE SOLVER BD 0.01 0.0001 0. ALL\n"
                   "%.3f STOP\n" % stop)
    case.clearDst()
    case.addDst(dst.name)
    return case


def test_contSim_checks_the_STOP_of_a_case_another_simulator_loaded(two, work):
    a, b, case, case2 = two
    b.execSim(stopping_at(case2, work, 3.0))
    a.execSim(stopping_at(case, work, 1.0), 0.5)
    assert b.contSim(b.getInfTime()) == 0
    assert b.getSimTime() == pytest.approx(1.0)


def test_a_STOP_added_through_another_simulator_moves_the_check(two, work):
    a, b, case, _ = two
    a.execSim(stopping_at(case, work, 3.0), 0.5)
    b.addDisturb(1.0, "STOP")
    assert a.contSim(a.getInfTime()) == 0
    assert a.getSimTime() == pytest.approx(1.0)


def test_making_a_simulator_keeps_the_STOP_and_trace_of_a_paused_run(kundur):
    ram, case, work = kundur
    ram.execSim(stopping_at(case, work, 3.0), 0.5)
    other = stepss.sim(LIB_DIR)
    for each in (ram, other):
        assert each._stopTime == 3.0
        assert each._traceFile == "out.trace"
    ram.endSim()


def test_a_reloaded_library_has_no_STOP_to_check(work):
    ram = stepss.sim(LIB_DIR)
    ram.execSim(kundur_case(), 1.0)
    del ram
    gc.collect()
    fresh = stepss.sim(LIB_DIR)
    assert fresh._stopTime is None
    assert fresh._traceFile is None
    del fresh
    gc.collect()


def test_endSim_after_the_library_was_reloaded_returns_0(work):
    """Unloading the library discards its paused run, and a reload of the
    same path can be given the same handle."""
    ram = stepss.sim(LIB_DIR)
    ram.execSim(kundur_case(), 1.0)
    del ram
    gc.collect()
    assert stepss.sim.ramsesCount == 0
    fresh = stepss.sim(LIB_DIR)
    assert fresh.endSim() == 0
    del fresh
    gc.collect()
