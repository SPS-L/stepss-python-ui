#!/usr/bin/env bash
# Give the package the version of a STEPSS release and record its engines.
#
#   bump_version.sh <stepss-tag> <ramses-tag> <helios-tag>
#
# stepss-java-ui decides the version (tools/ci next-version there), and this
# package is released under the same one, whether or not anything here changed.
# The version is <ramses-version>[.<counter>], so its leading components name
# the RAMSES library in the wheel; a tag that does not match is refused, and so
# is one older than the current version. Both checks come before a
# file is written.
#
# Rewrites __version__ and src/stepss/_bundled.py, and prints the version (no
# 'v' prefix) on stdout; the release workflow reads that.
#
# STEPSS_ROOT overrides the repository root, for tests.
set -u

[ $# -eq 3 ] || { echo "usage: $0 <stepss-tag> <ramses-tag> <helios-tag>" >&2; exit 2; }

ROOT="${STEPSS_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"

STEPSS_TAG="$1" RAMSES_TAG="$2" HELIOS_TAG="$3" ROOT="$ROOT" python3 - <<'PYEOF'
import os, re, sys

stepss, ramses, helios = (os.environ[n] for n in ("STEPSS_TAG", "RAMSES_TAG", "HELIOS_TAG"))
init = os.path.join(os.environ["ROOT"], "src/stepss/__init__.py")
bundled = os.path.join(os.environ["ROOT"], "src/stepss/_bundled.py")


def key(version):
    return [int(part) for part in version.split(".")]


for name, tag in (("STEPSS", stepss), ("RAMSES", ramses), ("Helios", helios)):
    if not re.fullmatch(r"v[0-9]+(\.[0-9]+)+", tag):
        sys.exit("FAIL: %s tag %r is not a numeric version" % (name, tag))
if not re.fullmatch(re.escape(ramses) + r"(\.[0-9]+)?", stepss):
    sys.exit("FAIL: STEPSS %s does not carry the version of RAMSES %s" % (stepss, ramses))

source = open(init, encoding="utf-8").read()
# Anchored to the start of the line, so a docstring that names __version__ is
# not taken for it.
pattern = r"(?m)^__version__\s*=\s*['\"]([^'\"]*)['\"]"
found = re.findall(pattern, source)
if len(found) != 1:
    sys.exit("FAIL: expected exactly one __version__ assignment, found %d" % len(found))
new = stepss[1:]
if key(new) < key(found[0]):
    sys.exit("FAIL: STEPSS %s is older than %s; the parts are compared as "
             "whole numbers" % (new, found[0]))

with open(init, "w", encoding="utf-8") as handle:
    handle.write(re.sub(pattern, "__version__ = '%s'" % new, source))
with open(bundled, "w", encoding="utf-8") as handle:
    handle.write('''"""Upstream component versions bundled in this stepss release.

Written by tools/bump_version.sh, which the release workflow runs for each
STEPSS release. Do not edit by hand: the next release overwrites it.
"""

RAMSES_VERSION = "%s"
HELIOS_VERSION = "%s"
''' % (ramses, helios))
print(new)
PYEOF
