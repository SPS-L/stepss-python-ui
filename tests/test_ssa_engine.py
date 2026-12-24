"""The two engine entries: run_ssa and get_state_matrix, through stepss.sim."""

import gc
import shutil
from pathlib import Path

import numpy as np
import pytest

import stepss
from stepss import ssa
from stepss.globals import RAMSESError

# sim.__del__ warns on every collection by design, and each test here creates a
# simulator, so without this the suite reports one warning per test. The filter
# is narrow on purpose: the point of a pristine test log is that a genuinely
# new warning is visible in it, and only this one notice is silenced.
pytestmark = pytest.mark.filterwarnings(
    "ignore:Simulator with number:UserWarning")

CASE_DIR = Path(__file__).resolve().parents[1] / "examples" / "eigenanalysis"
CASE_FILES = ("lf.dat", "dyn_noPSS.dat", "solveroptions.dat", "nothing.dst",
              "obs.dat")


@pytest.fixture
def kundur(tmp_path, monkeypatch):
    """The Kundur no-PSS case, copied into a fresh directory and paused at t = 0.

    solveroptions.dat already carries $SCHEME DE, the engine's only scheme,
    which ssa.run() also supplies for a case that does not.
    """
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
    # The engine keeps its state in the shared library, which is unloaded only
    # once no simulator in the process is alive. Collect any simulator an
    # earlier test left in a reference cycle, so this one starts from a fresh
    # load rather than from wherever the last run stopped.
    gc.collect()
    assert stepss.sim.ramsesCount == 0, (
        "%d simulator(s) still alive; the engine state would carry over"
        % stepss.sim.ramsesCount)
    ram = stepss.sim()
    ram.execSim(case, 0.0)
    yield ram, tmp_path


def test_runSsa_writes_the_three_files(kundur):
    ram, work = kundur
    assert ram.runSsa("ssa") == "ssa"
    for suffix in ssa.RESULT_SUFFIXES:
        assert (work / ("ssa" + suffix)).is_file()


def test_runSsa_does_not_write_the_jacobian(kundur):
    """dumpjac and dumpeig are independent flags; run_ssa sets only dumpeig."""
    ram, work = kundur
    ram.runSsa("ssa")
    for suffix in ssa.JACOBIAN_SUFFIXES:
        assert not (work / ("ssa" + suffix)).exists()


@pytest.mark.parametrize("bad", ["it's", "sub/dir", ""])
def test_runSsa_refuses_a_basename_that_would_close_the_record(kundur, bad):
    ram, _ = kundur
    with pytest.raises(RAMSESError, match="basename"):
        ram.runSsa(bad)


def test_runSsa_refuses_a_time_below_the_floor(kundur):
    ram, _ = kundur
    with pytest.raises(RAMSESError, match="0.001"):
        ram.runSsa("ssa", t=0.0)


def test_runSsa_advances_to_a_later_time(kundur):
    ram, work = kundur
    ram.runSsa("ssa", t=0.5)
    assert ram.getSimTime() >= 0.5
    assert (work / "ssa_modes.dat").is_file()


def test_runSsa_refuses_a_time_already_passed(kundur):
    ram, _ = kundur
    ram.contSim(0.5)
    with pytest.raises(RAMSESError, match="already passed"):
        ram.runSsa("ssa", t=0.1)


def test_getStateMatrix_matches_the_modes_file(kundur):
    ram, work = kundur
    ram.runSsa("ssa")
    a_sys = ram.getStateMatrix()
    res = ssa.load(work, "ssa")
    assert a_sys.shape == (res.nstates, res.nstates)
    # The engine's own spectrum, recomputed here from the retained matrix. A
    # transposed or row-major read would give a different set.
    mine = np.sort_complex(np.linalg.eigvals(a_sys))
    theirs = np.sort_complex(res.modes["re"] + 1j * res.modes["im"])
    assert np.allclose(mine, theirs, atol=1e-6, rtol=1e-6)


def test_getStateMatrix_raises_before_any_analysis(kundur):
    ram, _ = kundur
    with pytest.raises(RAMSESError, match="no small-signal"):
        ram.getStateMatrix()


def test_getStateMatrix_is_that_of_the_last_analysis(kundur):
    ram, work = kundur
    ram.runSsa("first")
    first = ram.getStateMatrix()
    ram.addDisturb(0.5, "BREAKER BRANCH 7-8#1 0 0")
    ram.runSsa("second", t=1.0)
    second = ram.getStateMatrix()
    assert not np.array_equal(first, second)
    res = ssa.load(work, "second")
    assert _worst(np.linalg.eigvals(second),
                  res.modes["re"] + 1j * res.modes["im"]) < 1e-6


# ---------------------------------------------------------------------------
# Reference frames. From RAMSES 3.88 the linearised model carries the
# centre-of-inertia speed of every island as an algebraic variable with its
# own equation, under $OMEGA_REF SYN and $OMEGA_REF COI alike. Before that the
# analysis was refused under COI and the Jacobian export wrote nothing there.
# ---------------------------------------------------------------------------

def _bundled_ramses():
    from stepss import _bundled
    return tuple(int(part) for part in
                 _bundled.RAMSES_VERSION.lstrip("v").split(".")[:2])


either_frame = pytest.mark.skipif(
    _bundled_ramses() < (3, 88),
    reason="the bundled RAMSES analyses $OMEGA_REF SYN only before 3.88")


def _paused_kundur(tmp_path, frame):
    """The Kundur no-PSS case under the given frame, paused at t = 0."""
    for name in CASE_FILES:
        shutil.copy(CASE_DIR / name, tmp_path / name)
    text = (tmp_path / "solveroptions.dat").read_text()
    assert "$OMEGA_REF SYN" in text, "the example no longer sets $OMEGA_REF SYN"
    (tmp_path / "solveroptions.dat").write_text(
        text.replace("$OMEGA_REF SYN", "$OMEGA_REF " + frame))
    case = stepss.cfg()
    case.addData("lf.dat")
    case.addData("dyn_noPSS.dat")
    case.addData("solveroptions.dat")
    case.addDst("nothing.dst")
    case.addObs("obs.dat")
    case.addTrj("out.trj")
    gc.collect()
    assert stepss.sim.ramsesCount == 0
    ram = stepss.sim()
    ram.execSim(case, 0.0)
    return ram


def _spectrum(tmp_path, monkeypatch, frame):
    work = tmp_path / frame
    work.mkdir()
    monkeypatch.chdir(work)
    ram = _paused_kundur(work, frame)
    try:
        ram.runSsa("ssa")
        res = ssa.load(work, "ssa")
        return res.modes["re"] + 1j * res.modes["im"]
    finally:
        ram.endSim()
        del ram
        gc.collect()


def _worst(left, right):
    """Largest distance between matched eigenvalues, relative to max(1, |lambda|)."""
    assert len(left) == len(right)
    rest, worst = list(right), 0.0
    for lam in sorted(left, key=lambda z: -abs(z)):
        k = int(np.argmin([abs(lam - other) for other in rest]))
        worst = max(worst, abs(lam - rest[k]) / max(1.0, abs(lam)))
        rest.pop(k)
    return worst


@either_frame
def test_runSsa_gives_one_spectrum_in_both_reference_frames(tmp_path, monkeypatch):
    syn = _spectrum(tmp_path, monkeypatch, "SYN")
    coi = _spectrum(tmp_path, monkeypatch, "COI")
    # The engine differentiates by forward differences with the $FIN_DIFFER
    # step, 1e-5 here, and the two frames differ by that error and no more:
    # 8e-5 on this case. 1e-3 is far below any difference in the model, which
    # was 0.2 when the damping torque depended on the frame.
    assert _worst(syn, coi) < 1e-3


@either_frame
@pytest.mark.parametrize("frame", ["SYN", "COI"])
def test_getJac_carries_the_omegaCOI_equation(tmp_path, monkeypatch, frame):
    monkeypatch.chdir(tmp_path)
    ram = _paused_kundur(tmp_path, frame)
    try:
        A, E = ram.getJac()
        ram.runSsa("ssa")
        res = ssa.load(tmp_path, "ssa")
    finally:
        ram.endSim()
        del ram
        gc.collect()
    eqs = [line.split() for line in
           (tmp_path / "py_eqs.dat").read_text().splitlines() if line.strip()]
    coi = [row for row in eqs if row[2] == "COI"]
    assert len(coi) == 1, "Kundur is one island, so one omegaCOI equation"
    assert eqs[-1][2] == "COI" and eqs[-1][1] == "a", (
        "the omegaCOI equation is the last one, and algebraic")
    n = len(eqs)
    assert A.shape == (n, n) and E.shape == (n, n)
    assert E[n - 1, :].nnz == 0, "an algebraic row differentiates nothing"
    assert A[n - 1, :].nnz > 0 and A[:, n - 1].nnz > 0
    # The matrix returned is the one the analysis reduces: every equation is
    # either a state or an algebraic constraint of that run.
    assert n == res.nstates + res.nalg
