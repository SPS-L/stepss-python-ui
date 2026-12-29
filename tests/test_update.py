"""The notice of a new version: when it is printed, and that it never disturbs."""

import io
import json
import time

import pytest

import stepss
from stepss import _update


@pytest.fixture
def pypi(monkeypatch, tmp_path):
    """A first use with an empty cache; returns a function that sets the answer."""
    monkeypatch.delenv("STEPSS_NO_UPDATE_CHECK", raising=False)
    monkeypatch.setattr(stepss, "__version__", "4.9.1")
    monkeypatch.setattr(_update, "_done", False)
    monkeypatch.setattr(_update, "_cache_file", lambda: str(tmp_path / "c" / "v.json"))
    calls = []

    def answer(version):
        def urlopen(url, timeout):
            calls.append(url)
            if isinstance(version, Exception):
                raise version
            return io.BytesIO(json.dumps({"info": {"version": version}}).encode())
        monkeypatch.setattr(_update.urllib.request, "urlopen", urlopen)
        return calls
    return answer


def test_a_newer_version_is_announced_once_with_both_links(pypi, capsys):
    pypi("4.10")
    _update.notify()
    _update.notify()
    out, err = capsys.readouterr()
    assert out == ""
    assert err.count("stepss 4.10 is available. You are using 4.9.1.") == 1
    assert _update.UPDATING in err and _update.CHANGELOG in err


@pytest.mark.parametrize("latest", ["4.9.1", "4.9", "4.8", "4.10rc1", "", OSError("offline")])
def test_nothing_is_printed_otherwise(pypi, capsys, latest):
    pypi(latest)
    _update.notify()
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("latest", ["4.10", OSError("offline")])
def test_the_internet_is_used_once_a_day(pypi, monkeypatch, latest):
    calls = pypi(latest)
    for _ in range(2):
        monkeypatch.setattr(_update, "_done", False)
        _update.notify()
    assert len(calls) == 1
    later = time.time() + _update.DAY + 1
    monkeypatch.setattr(_update.time, "time", lambda: later)
    monkeypatch.setattr(_update, "_done", False)
    _update.notify()
    assert len(calls) == 2


def test_a_slow_connection_does_not_hold_the_user(pypi, monkeypatch, capsys):
    pypi("4.10")
    monkeypatch.setattr(_update, "WAIT", 0.05)
    monkeypatch.setattr(_update, "_fetch", lambda answer: time.sleep(5))
    start = time.monotonic()
    _update.notify()
    assert time.monotonic() - start < 2
    assert capsys.readouterr().err == ""


def test_the_check_can_be_turned_off(pypi, monkeypatch, capsys):
    calls = pypi("4.10")
    monkeypatch.setenv("STEPSS_NO_UPDATE_CHECK", "1")
    _update.notify()
    assert calls == [] and capsys.readouterr().err == ""


@pytest.mark.parametrize("use", [stepss.sim, stepss.HeliosSession])
def test_the_first_use_of_either_engine_checks(pypi, capsys, use):
    pypi("999.0")
    use()
    assert "stepss 999.0 is available" in capsys.readouterr().err
