"""Column arithmetic of the trajectory-file extractor.

The fixture is written here with scipy's FortranFile, in the record layout
RAMSES writes and stepss-dyngraph's tests/make_fixture.f90 also produces, so
it is valid for whatever platform runs the test rather than for the one that
wrote a committed binary.

Observable i (1-based, in file order) holds the value i + t at time t, so
every accessor's column is identifiable on sight and an off-by-one in an
offset shows up as a wrong number, never as a coincidence. Two machines with
different exciter and governor counts make the per-machine offsets differ.
"""

import numpy as np
import pytest
from scipy.io import FortranFile

from stepss import extractor

TIMES = [0.0, 0.25, 0.5]

SYNC_FIXED = ['P', 'Q', 'A', 'S', 'FW', 'DD', 'QD', 'QW', 'FC', 'FV',
              'T', 'ET', 'SC', 'EQ', 'ED']

# Per machine: (name, exciter observables, governor observables).
MACHINES = [('G1', ['vf', 've'], ['tm']),
            ('G2', ['vf'], ['tm', 'pc', 'z'])]


def _name(text, width):
    return np.array(text.ljust(width).encode(), dtype='S%d' % width)


@pytest.fixture
def trj(tmp_path):
    """A trajectory file with one element of every category."""
    path = tmp_path / 'fixture.trj'
    f = FortranFile(str(path), 'w')
    for count, names, width in [(1, ['B1'], 18), (1, ['SH1'], 20),
                                (1, ['L1'], 20), (1, ['BR1'], 20)]:
        f.write_record(np.array([count], dtype=np.int32))
        for n in names:
            f.write_record(_name(n, width))
    f.write_record(np.array([len(MACHINES)], dtype=np.int32))
    for name, exc, tor in MACHINES:
        f.write_record(_name(name, 20))
        for obs in (exc, tor):
            f.write_record(np.array([len(obs)], dtype=np.int32))
            for o in obs:
                f.write_record(_name(o, 10))
    for name, obs in [('I1', ['ix']), ('W1', ['wa', 'wb']), ('D1', ['dz'])]:
        f.write_record(np.array([1], dtype=np.int32))
        f.write_record(_name(name, 20))
        f.write_record(np.array([len(obs)], dtype=np.int32))
        for o in obs:
            f.write_record(_name(o, 10))

    nobs = (2 + 1 + 2 + 6
            + sum(len(SYNC_FIXED) + len(e) + len(t) for _, e, t in MACHINES)
            + 1 + 2 + 1)
    step = lambda t: [t] + [i + t for i in range(1, nobs + 1)]
    data = np.array([v for t in TIMES for v in step(t)], dtype=np.float64)
    f.write_record(np.array([data.size], dtype=np.int64))
    f.write_record(data)
    f.write_record(np.array([0], dtype=np.int64))
    f.close()
    return str(path)


def column(curve):
    """The observable index a curve was read from, recovered from i + t."""
    index = curve.value - np.array(TIMES)
    assert np.all(index == index[0]), curve.msg
    np.testing.assert_array_equal(curve.time, TIMES)
    return int(index[0])


def test_network_elements(trj):
    ext = extractor(trj)
    assert [column(ext.getBus('B1').mag), column(ext.getBus('B1').pha)] == [1, 2]
    assert column(ext.getShunt('SH1').Q) == 3
    assert [column(ext.getLoad('L1').P), column(ext.getLoad('L1').Q)] == [4, 5]
    bra = ext.getBranch('BR1')
    assert [column(getattr(bra, n)) for n in
            ['PF', 'QF', 'PT', 'QT', 'RM', 'RA']] == list(range(6, 12))


def test_every_fixed_machine_observable_is_exposed(trj):
    """All fifteen fixed quantities, including the transient emfs EQ and ED."""
    sync = extractor(trj).getSync('G2')
    assert list(sync.obsdict) == SYNC_FIXED
    # G1 occupies 15 + 2 + 1 = 18 columns after the 11 network ones.
    assert [column(getattr(sync, n)) for n in SYNC_FIXED] == \
        list(range(30, 45))
    assert sync.EQ.msg == "G2: q-axis transient emf E'q (pu)"
    assert sync.ED.msg == "G2: d-axis transient emf E'd (pu)"


def test_controllers_follow_their_machine(trj):
    ext = extractor(trj)
    g1 = ext.getSync('G1')
    assert [column(g1.EQ), column(g1.ED)] == [25, 26]
    assert [column(ext.getExc('G1').vf), column(ext.getExc('G1').ve)] == [27, 28]
    assert column(ext.getTor('G1').tm) == 29
    assert column(ext.getExc('G2').vf) == 45
    assert [column(getattr(ext.getTor('G2'), n)) for n in
            ['tm', 'pc', 'z']] == [46, 47, 48]


def test_injector_link_dctl(trj):
    ext = extractor(trj)
    assert column(ext.getInj('I1').ix) == 49
    assert [column(ext.getTwop('W1').wa), column(ext.getTwop('W1').wb)] == [50, 51]
    assert column(ext.getDctl('D1').dz) == 52
