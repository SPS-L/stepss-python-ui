#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Tell the user, once per Python session, that a newer stepss is on PyPI."""

import json
import multiprocessing
import os
import re
import sys
import threading
import time
import urllib.request

PYPI = "https://pypi.org/pypi/stepss/json"
UPDATING = "https://stepss.sps-lab.org/getting-started/updating/"
CHANGELOG = "https://stepss.sps-lab.org/resources/changelog/"
WAIT = 2.0  # seconds that the first use may be delayed
DAY = 24 * 3600.0

_done = False


def _cache_file():
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Caches")
    else:
        base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "stepss", "latest-version.json")


def _fetch(answer):
    try:
        with urllib.request.urlopen(PYPI, timeout=WAIT) as response:
            answer.append(str(json.load(response)["info"]["version"]))
    except Exception:
        pass


def _latest():
    """The newest version on PyPI, asked at most once a day, or None.

    A failed request is remembered too, so that a computer without internet
    waits once a day and not in every run.
    """
    path = _cache_file()
    try:
        with open(path, encoding="utf-8") as handle:
            known = json.load(handle)
        if 0 <= time.time() - known["checked"] < DAY:
            return known["version"]
    except Exception:
        pass
    # The timeout of urlopen does not cover the name lookup, so the wait is
    # bounded here.
    answer = []
    worker = threading.Thread(target=_fetch, args=(answer,), daemon=True)
    worker.start()
    worker.join(WAIT)
    version = answer[0] if answer else None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # Replaced in one step, because several runs may write it together.
        part = "%s.%d" % (path, os.getpid())
        with open(part, "w", encoding="utf-8") as handle:
            json.dump({"checked": time.time(), "version": version}, handle)
        os.replace(part, path)
    except OSError:
        pass
    return version


def _key(version):
    if not re.fullmatch(r"\d+(\.\d+)*", version or ""):
        return None
    return [int(part) for part in version.split(".")]


def notify():
    """Print a notice if PyPI has a newer version of stepss.

    Only the first call of a session does anything. It never raises, and it is
    silent in the worker processes of multiprocessing and when the environment
    variable STEPSS_NO_UPDATE_CHECK is set. The notice goes to the standard
    error, so that it does not mix with the output of a script.
    """
    global _done
    if _done:
        return
    _done = True
    try:
        if (os.environ.get("STEPSS_NO_UPDATE_CHECK")
                or multiprocessing.parent_process() is not None):
            return
        # Imported here, because the package imports the callers first.
        from . import __version__ as running
        latest = _latest()
        new, old = _key(latest), _key(running)
        if new and old and new > old:
            print("stepss %s is available. You are using %s.\n"
                  "  How to update: %s\n"
                  "  What changed:  %s" % (latest, running, UPDATING, CHANGELOG),
                  file=sys.stderr)
    except Exception:
        pass
