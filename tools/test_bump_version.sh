#!/usr/bin/env bash
# Local test for tools/bump_version.sh.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="$ROOT/tools/bump_version.sh"
FAILURES=0
fail() { echo "FAIL: $*"; FAILURES=$((FAILURES + 1)); }
ok()   { echo "ok: $*"; }

# An empty STEPSS_ROOT makes bump_version.sh edit the repository it lives in, so
# the test stops when it has no directory to point it at.
no_tmpdir() { echo "FAIL: mktemp made no temporary directory" >&2; exit 1; }

TMPD="$(mktemp -d)" || no_tmpdir
trap 'rm -rf "$TMPD"' EXIT

# make_tree <version>: prints the directory of a new tree at that version
make_tree() {
    local d
    d="$(mktemp -d "$TMPD/tree.XXXXXX")" || no_tmpdir
    mkdir -p "$d/src/stepss"
    printf '__package_name__ = "stepss"\n__version__ = '"'%s'"'\n' "$1" > "$d/src/stepss/__init__.py"
    printf 'RAMSES_VERSION = "v4.7"\nHELIOS_VERSION = "v1.7.2"\n' > "$d/src/stepss/_bundled.py"
    echo "$d"
}

# accept <current> <stepss> <ramses> <helios>
accept() {
    local d out
    d="$(make_tree "$1")"; [ -n "$d" ] || no_tmpdir
    out="$(STEPSS_ROOT="$d" bash "$SCRIPT" "$2" "$3" "$4")"
    [ "$out" = "${2#v}" ] && ok "$2 after $1" || fail "$2 after $1 printed '$out'"
    out="$(cd "$d/src/stepss" && python3 -c "
import runpy
i, b = runpy.run_path('__init__.py'), runpy.run_path('_bundled.py')
print(i['__version__'], b['RAMSES_VERSION'], b['HELIOS_VERSION'])")"
    [ "$out" = "${2#v} $3 $4" ] && ok "$2 is recorded" || fail "$2 recorded '$out'"
}

# refuse <current> <stepss> <ramses> <helios> <word of the reason>
refuse() {
    local d out rc
    d="$(make_tree "$1")"; [ -n "$d" ] || no_tmpdir
    cp -R "$d/src" "$d/before"
    out="$(STEPSS_ROOT="$d" bash "$SCRIPT" "$2" "$3" "$4" 2>"$d/err")"; rc=$?
    [ "$rc" -eq 1 ] && [ -z "$out" ] && grep -q "^FAIL: .*$5" "$d/err" \
        && diff -r "$d/before" "$d/src" >/dev/null \
        && ok "$(printf '%q' "$2") after $1 is refused" \
        || fail "$(printf '%q' "$2") after $1: exit $rc, '$out', $(cat "$d/err")"
}

"$SCRIPT" v4.7.2 >/dev/null 2>&1
[ $? -eq 2 ] && ok "missing tags exit 2" || fail "missing tags should exit 2"

accept 4.7   v4.7.1  v4.7  v1.7.3
accept 4.7   v4.7.2  v4.7  v1.7.2   # a skipped number and unchanged engines
accept 4.7.2 v4.7.2  v4.7  v1.7.3   # a rehearsal of the current version
accept 4.7.2 v4.8    v4.8  v1.7.3
accept 4.9.3 v4.10   v4.10 v1.7.3
accept 4.10  v4.10.1 v4.10 v1.7.3

refuse 4.7.2 v4.7.1  v4.7 v1.7.3 "is older"
refuse 4.10  v4.9    v4.9 v1.7.3 "is older"
refuse 4.7   v4.7.1  v4.8 v1.7.3 "does not carry"
refuse 4.7   v4.71   v4.7 v1.7.3 "does not carry"
refuse 4.7   4.7.1   v4.7 v1.7.3 "not a numeric version"
refuse 4.7   v4.8-rc1 v4.8 v1.7.3 "not a numeric version"
refuse 4.7   v4.7.1  v4.7 ""     "not a numeric version"
refuse 4.7   "v4.7.1
v4.7.1"              v4.7 v1.7.3 "not a numeric version"

# Two assignments: neither file may change.
D="$(make_tree 4.7)"; [ -n "$D" ] || no_tmpdir
echo "__version__ = '4.7'" >> "$D/src/stepss/__init__.py"
cp -R "$D/src" "$D/before"
STEPSS_ROOT="$D" bash "$SCRIPT" v4.7.1 v4.7 v1.7.3 >/dev/null 2>&1
[ $? -eq 1 ] && diff -r "$D/before" "$D/src" >/dev/null \
    && ok "a duplicated __version__ changes no file" || fail "a duplicated __version__ was accepted"

echo ""
if [ "$FAILURES" -eq 0 ]; then echo "PASS: all assertions held"; exit 0; fi
echo "$FAILURES failure(s)"; exit 1
