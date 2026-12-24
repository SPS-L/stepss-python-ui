"""The run driver: settings override, generated disturbance, clearing, loading."""

import shutil
from pathlib import Path

import numpy as np
import pytest

import stepss
from stepss import ssa
from stepss.globals import RAMSESError

# sim.__del__ warns on every collection by design, and ssa.run() creates a
# simulator per call, so without this the suite reports one warning per test.
# The filter is narrow on purpose: the point of a pristine test log is that a
# genuinely new warning is visible in it, and only this one notice is silenced.
pytestmark = pytest.mark.filterwarnings(
    "ignore:Simulator with number:UserWarning")

CASE_DIR = Path(__file__).resolve().parents[1] / "examples" / "eigenanalysis"


def kundur_case(work, dynfile):
    """Copy the Kundur case into *work* and return a cfg naming it by absolute path."""
    for name in ("lf.dat", dynfile, "solveroptions.dat", "nothing.dst", "obs.dat"):
        shutil.copy(CASE_DIR / name, work / name)
    case = stepss.cfg()
    case.addData(str(work / "lf.dat"))
    case.addData(str(work / dynfile))
    case.addData(str(work / "solveroptions.dat"))
    case.addDst(str(work / "nothing.dst"))
    case.addObs(str(work / "obs.dat"))
    case.addTrj("out.trj")
    return case


def interarea(res):
    band = [m for m in res.electromechanical().rows if 0.4 < m["freq"] < 0.9]
    assert len(band) == 1
    return band[0]


def interarea_eigenvalue(matrix):
    """The one eigenvalue of *matrix* in the inter-area band, above the axis."""
    values = np.linalg.eigvals(matrix)
    band = [v for v in values if 0.4 < v.imag / (2 * np.pi) < 0.9
            and abs(v.real) < 1.0]
    assert len(band) == 1
    return band[0]


def test_run_reproduces_kundur_example_12_6(tmp_path):
    """Without the stabilisers the inter-area mode is unstable; with them it is not.

    The numbers are the ones examples/eigenanalysis/README.md records.
    """
    modes = {}
    for tag, dynfile in (("nopss", "dyn_noPSS.dat"), ("pss", "dyn.dat")):
        work = tmp_path / tag
        work.mkdir()
        modes[tag] = interarea(ssa.run(kundur_case(work, dynfile),
                                       basename="ssa", workdir=work))

    assert modes["nopss"]["freq"] == pytest.approx(0.625, abs=5e-3)
    assert modes["nopss"]["zeta"] == pytest.approx(-0.0233, abs=5e-3)
    assert modes["pss"]["freq"] == pytest.approx(0.624, abs=5e-3)
    assert modes["pss"]["zeta"] == pytest.approx(0.1087, abs=5e-3)


def test_run_does_not_mutate_the_callers_case(tmp_path):
    case = kundur_case(tmp_path, "dyn_noPSS.dat")
    before_data = list(case.getData())
    before_dst = case.getDst()
    ssa.run(case, basename="ssa", workdir=tmp_path)
    assert list(case.getData()) == before_data
    assert case.getDst() == before_dst


def test_run_resolves_relative_input_paths_against_the_callers_directory(
        tmp_path, monkeypatch):
    """This is the whole reason _absolutise exists.

    Every other test names its inputs absolutely, so a wrong entry in
    _INPUT_LISTS would go unnoticed. Here the case is built with bare file
    names from one directory and run in another, which only works if the
    inputs were made absolute before the working directory changed, and only
    if the outputs were left alone so they land where the run does.

    The initialisation trace is the output most easily mistaken for an input,
    on its name alone, so this gives the case one and checks where it lands.
    """
    data = tmp_path / "data"
    data.mkdir()
    for name in ("lf.dat", "dyn_noPSS.dat", "solveroptions.dat", "nothing.dst",
                 "obs.dat"):
        shutil.copy(CASE_DIR / name, data / name)
    monkeypatch.chdir(data)

    case = stepss.cfg()
    case.addData("lf.dat")
    case.addData("dyn_noPSS.dat")
    case.addData("solveroptions.dat")
    case.addDst("nothing.dst")
    case.addObs("obs.dat")
    case.addTrj("out.trj")
    case.addInit("init.trace")

    elsewhere = tmp_path / "run"
    res = ssa.run(case, basename="ssa", workdir=elsewhere)
    assert (elsewhere / "ssa_modes.dat").is_file()
    assert len(res.modes) > 0
    # Both are outputs and are deliberately not absolutised, so they land in
    # the run's directory rather than beside the caller. The init.trace pair
    # is what fails if the initialisation trace is ever classified as an input
    # again: absolutising it would resolve it against `data`.
    assert (elsewhere / "out.trj").is_file()
    assert not (data / "out.trj").exists()
    assert (elsewhere / "init.trace").is_file()
    assert not (data / "init.trace").exists()


def test_a_refused_run_leaves_the_previous_run_intact(tmp_path):
    """The refusals must all happen before the clearing step, not after.

    Moving clear_previous_run above the collision refusal would pass every
    other test in this file: a run that never starts must leave the previous
    run's results where they were.
    """
    ssa.run(kundur_case(tmp_path, "dyn_noPSS.dat"), basename="ssa",
            workdir=tmp_path)
    good = (tmp_path / "ssa_modes.dat").read_text()

    case = kundur_case(tmp_path, "dyn_noPSS.dat")
    collision = tmp_path / ssa.settings_name("ssa")
    case.addData(str(collision))
    with pytest.raises(RAMSESError, match="loaded data file"):
        ssa.run(case, basename="ssa", workdir=tmp_path)
    assert (tmp_path / "ssa_modes.dat").read_text() == good


def test_run_writes_the_settings_override_and_leaves_the_case_alone(tmp_path):
    case = kundur_case(tmp_path, "dyn_noPSS.dat")
    original = (tmp_path / "solveroptions.dat").read_text()
    ssa.run(case, basename="ssa", workdir=tmp_path)
    assert (tmp_path / ssa.settings_name("ssa")).is_file()
    assert (tmp_path / "solveroptions.dat").read_text() == original


def test_run_clears_a_previous_run_before_starting(tmp_path):
    """A run that produces nothing must not read the previous run's spectrum."""
    ssa.run(kundur_case(tmp_path, "dyn_noPSS.dat"), basename="ssa", workdir=tmp_path)
    assert (tmp_path / "ssa_modes.dat").is_file()

    broken = kundur_case(tmp_path, "dyn_noPSS.dat")
    broken.clearData()
    broken.addData(str(tmp_path / "lf.dat"))  # no dynamic data to linearise
    with pytest.raises(RAMSESError):
        ssa.run(broken, basename="ssa", workdir=tmp_path)
    assert not (tmp_path / "ssa_modes.dat").exists(), (
        "the previous run's file survived and would have been read as this run's")


def test_run_refuses_a_basename_colliding_with_a_data_file(tmp_path):
    case = kundur_case(tmp_path, "dyn_noPSS.dat")
    collision = tmp_path / ssa.settings_name("ssa")
    collision.write_text("$SCHEME DE                         ;\n")
    case.addData(str(collision))
    with pytest.raises(RAMSESError, match="loaded data file"):
        ssa.run(case, basename="ssa", workdir=tmp_path)
    assert collision.read_text() == "$SCHEME DE                         ;\n"


def test_run_refuses_a_basename_colliding_with_a_results_member(tmp_path):
    """clear_previous_run must not be allowed to delete a caller's own data file."""
    case = kundur_case(tmp_path, "dyn_noPSS.dat")
    collision = tmp_path / "ssa_modes.dat"
    collision.write_text("not really a results file\n")
    case.addData(str(collision))
    with pytest.raises(RAMSESError, match="loaded data file"):
        ssa.run(case, basename="ssa", workdir=tmp_path)
    assert collision.read_text() == "not really a results file\n"


def test_run_generates_a_disturbance_file_when_the_case_has_none(tmp_path):
    case = kundur_case(tmp_path, "dyn_noPSS.dat")
    case.clearDst()
    ssa.run(case, basename="ssa", workdir=tmp_path)
    assert (tmp_path / ssa.disturbance_name("ssa")).is_file()
    assert (tmp_path / "ssa_modes.dat").is_file()


def test_run_with_jacobian_writes_all_seven_members(tmp_path):
    case = kundur_case(tmp_path, "dyn_noPSS.dat")
    res = ssa.run(case, basename="ssa", workdir=tmp_path, jacobian=True)
    for name in ssa.members("ssa"):
        assert (tmp_path / name).is_file(), name
    # The disturbance route does not go through runSsa, and its result carries
    # the state matrix all the same.
    assert res.state_matrix.shape == (res.nstates, res.nstates)


def test_run_without_jacobian_writes_only_the_results(tmp_path):
    case = kundur_case(tmp_path, "dyn_noPSS.dat")
    ssa.run(case, basename="ssa", workdir=tmp_path)
    for suffix in ssa.JACOBIAN_SUFFIXES:
        assert not (tmp_path / ("ssa" + suffix)).exists()


def test_run_makes_the_working_directory_if_it_is_missing(tmp_path):
    case = kundur_case(tmp_path, "dyn_noPSS.dat")
    target = tmp_path / "fresh"
    res = ssa.run(case, basename="ssa", workdir=target)
    assert (target / "ssa_modes.dat").is_file()
    assert Path(res.directory) == target


def test_run_restores_the_working_directory(tmp_path):
    case = kundur_case(tmp_path, "dyn_noPSS.dat")
    import os
    before = os.getcwd()
    ssa.run(case, basename="ssa", workdir=tmp_path / "elsewhere")
    assert os.getcwd() == before


def test_state_matrix_is_available_from_a_live_run(tmp_path):
    case = kundur_case(tmp_path, "dyn_noPSS.dat")
    res = ssa.run(case, basename="ssa", workdir=tmp_path)
    assert res.state_matrix.shape == (res.nstates, res.nstates)


def test_state_matrix_survives_a_later_run_of_another_case(tmp_path):
    """The engine retains one matrix, and both cases have 70 states.

    Each run makes its own simulator, and the two drive one engine, so the
    second analysis replaces the matrix the engine retained for the first.
    """
    results, matrices = [], []
    for tag, dynfile in (("pss", "dyn.dat"), ("nopss", "dyn_noPSS.dat")):
        work = tmp_path / tag
        work.mkdir()
        results.append(ssa.run(kundur_case(work, dynfile), basename="ssa",
                               workdir=work))
        matrices.append(results[-1].state_matrix)
    first, second = results
    assert first.nstates == second.nstates == 70

    assert np.array_equal(first.state_matrix, matrices[0])
    assert interarea_eigenvalue(first.state_matrix) == pytest.approx(
        -0.429 + 3.919j, abs=2e-3)
    assert interarea_eigenvalue(second.state_matrix) == pytest.approx(
        0.091 + 3.925j, abs=2e-3)


def test_state_matrix_survives_a_later_EIG_record(tmp_path, monkeypatch):
    """An EIG disturbance record runs an analysis that no method call announces."""
    monkeypatch.chdir(tmp_path)
    ram = stepss.sim()
    first = ssa.run(kundur_case(tmp_path, "dyn.dat"), basename="one",
                    workdir=tmp_path, ram=ram)
    before = first.state_matrix
    ram.endSim()

    work = tmp_path / "later"
    work.mkdir()
    monkeypatch.chdir(work)
    later = kundur_case(work, "dyn_noPSS.dat")
    later.clearDst()
    (work / "eig.dst").write_text(
        "0.000 CONTINUE SOLVER BD 0.01 0.0001 0. ALL\n"
        "0.010 EIG 'rec'\n"
        "0.100 STOP\n")
    later.addDst(str(work / "eig.dst"))
    ram.execSim(later)
    assert (work / "rec_modes.dat").is_file()
    assert not np.array_equal(ram.getStateMatrix(), before)

    assert np.array_equal(first.state_matrix, before)


def test_changing_the_returned_state_matrix_leaves_the_result_alone(tmp_path):
    res = ssa.run(kundur_case(tmp_path, "dyn_noPSS.dat"), basename="ssa",
                  workdir=tmp_path)
    before = res.state_matrix.copy()
    res.state_matrix[:] = 0.0
    assert np.array_equal(res.state_matrix, before)


class WithoutStateMatrix:
    """The loaded library, minus the two entries that hand over the matrix."""

    def __init__(self, library):
        self._library = library

    def __getattr__(self, name):
        if name.startswith("get_state_matrix"):
            raise AttributeError(name)
        return getattr(self._library, name)


@pytest.mark.parametrize("jacobian", [False, True])
def test_run_works_on_an_engine_without_the_state_matrix_entries(
        tmp_path, jacobian):
    """Only reading the matrix fails there; the modes are in the files."""
    ram = stepss.sim()
    ram._ramseslib = WithoutStateMatrix(ram._ramseslib)
    res = ssa.run(kundur_case(tmp_path, "dyn_noPSS.dat"), basename="ssa",
                  workdir=tmp_path, ram=ram, jacobian=jacobian)
    ram.endSim()
    assert len(res.modes) == res.nstates
    with pytest.raises(RAMSESError, match="exports no get_state_matrix_size"):
        res.state_matrix


def test_state_matrix_is_absent_from_results_read_from_disk(tmp_path):
    case = kundur_case(tmp_path, "dyn_noPSS.dat")
    ssa.run(case, basename="ssa", workdir=tmp_path)
    reloaded = ssa.load(tmp_path, "ssa")
    with pytest.raises(RAMSESError, match="live run"):
        reloaded.state_matrix


def test_ram_is_the_live_simulator_when_kept_open(tmp_path):
    """The caller's only handle for endSim() when keep_open=True is Results.ram."""
    case = kundur_case(tmp_path, "dyn_noPSS.dat")
    res = ssa.run(case, basename="ssa", workdir=tmp_path, keep_open=True)
    assert isinstance(res.ram, stepss.sim)
    res.ram.endSim()


def test_ram_is_none_for_a_run_read_from_disk(tmp_path):
    case = kundur_case(tmp_path, "dyn_noPSS.dat")
    ssa.run(case, basename="ssa", workdir=tmp_path)
    reloaded = ssa.load(tmp_path, "ssa")
    assert reloaded.ram is None
