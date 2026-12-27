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

g() { sed -n "s/^$2[[:space:]]*=[[:space:]]*[\"']\([^\"']*\)[\"'].*/\1/p" "$1" | head -n1; }

# make_tree <dir> <version> <ramses> <helios>
make_tree() {
    mkdir -p "$1/src/stepss"
    cat > "$1/src/stepss/__init__.py" <<EOF
__package_name__ = "stepss"
__version__ = '$2'
__author__ = "Petros Aristidou"
EOF
    cat > "$1/src/stepss/_bundled.py" <<EOF
RAMSES_VERSION = "$3"
HELIOS_VERSION = "$4"
EOF
}

# run <dir> <tags> <args...>
run() {
    local d="$1" tags="$2"; shift 2
    STEPSS_ROOT="$d" STEPSS_TAGS="$tags" "$SCRIPT" "$@"
}

# --- usage errors --------------------------------------------------------
"$SCRIPT" >/dev/null 2>&1
[ $? -eq 2 ] && ok "no args exits 2" || fail "no args should exit 2"
"$SCRIPT" ramses >/dev/null 2>&1
[ $? -eq 2 ] && ok "ramses without a tag exits 2" || fail "ramses without a tag should exit 2"
STEPSS_ROOT="$TMPD" "$SCRIPT" banana v1.0 >/dev/null 2>&1
[ $? -eq 2 ] && ok "unknown source exits 2" || fail "unknown source should exit 2"
STEPSS_ROOT="$TMPD" "$SCRIPT" manual v1.0 >/dev/null 2>&1
[ $? -eq 2 ] && ok "manual with a tag exits 2" || fail "manual takes no tag"

# --- the documented sequence, end to end ---------------------------------
# ramses publishes 3.57: first release on that base, so the bare version.
D="$TMPD/seq"; make_tree "$D" "0.3.5" "v3.56" "v1.4.1"
OUT="$(run "$D" "v0.3.4
v0.3.5" ramses v3.57)"
[ "$OUT" = "3.57" ] && ok "ramses bump takes the RAMSES version" || fail "printed '$OUT', want '3.57'"
[ "$(g "$D/src/stepss/_bundled.py" RAMSES_VERSION)" = "v3.57" ] \
    && ok "RAMSES_VERSION updated" || fail "RAMSES_VERSION not updated"
[ "$(g "$D/src/stepss/_bundled.py" HELIOS_VERSION)" = "v1.4.1" ] \
    && ok "HELIOS_VERSION carried forward" || fail "HELIOS_VERSION not carried forward"

# helios publishes next: same base, first counter.
OUT="$(run "$D" "v0.3.5
v3.57" helios v1.5.0)"
[ "$OUT" = "3.57.1" ] && ok "helios bump takes the first counter" || fail "printed '$OUT', want '3.57.1'"
[ "$(g "$D/src/stepss/_bundled.py" RAMSES_VERSION)" = "v3.57" ] \
    && ok "helios bump keeps the RAMSES base" || fail "RAMSES_VERSION changed on a helios bump"

# a python-only release after that: next counter, neither upstream moves.
OUT="$(run "$D" "v3.57
v3.57.1" manual)"
[ "$OUT" = "3.57.2" ] && ok "manual release takes the next counter" || fail "printed '$OUT', want '3.57.2'"
[ "$(g "$D/src/stepss/_bundled.py" RAMSES_VERSION)" = "v3.57" ] \
    && ok "manual keeps RAMSES_VERSION" || fail "manual changed RAMSES_VERSION"
[ "$(g "$D/src/stepss/_bundled.py" HELIOS_VERSION)" = "v1.5.0" ] \
    && ok "manual keeps HELIOS_VERSION" || fail "manual changed HELIOS_VERSION"

# the next RAMSES restarts the sequence, because no tag on that base exists.
OUT="$(run "$D" "v3.57
v3.57.1
v3.57.2" ramses v3.58)"
[ "$OUT" = "3.58" ] && ok "a new RAMSES restarts the sequence" || fail "printed '$OUT', want '3.58'"

# --- counter selection ---------------------------------------------------
D2="$TMPD/max"; make_tree "$D2" "3.57.2" "v3.57" "v1.4.1"
OUT="$(run "$D2" "v3.57
v3.57.1
v3.57.5
v3.57.2" manual)"
[ "$OUT" = "3.57.6" ] && ok "counter follows the maximum, not the count" || fail "printed '$OUT', want '3.57.6'"

# A counter with no bare tag still works: the sequence continues from it.
D3="$TMPD/nobare"; make_tree "$D3" "3.57.3" "v3.57" "v1.4.1"
OUT="$(run "$D3" "v3.57.3" manual)"
[ "$OUT" = "3.57.4" ] && ok "a counter without the bare tag continues" || fail "printed '$OUT', want '3.57.4'"

# --- tags on other bases must not be counted -----------------------------
# 'v3.5.1' must not be read as base 3.5 + counter 1 when the base is 3.57,
# and 'v3.571' must not match base 3.57 either.
D4="$TMPD/other"; make_tree "$D4" "0.3.5" "v3.57" "v1.4.1"
OUT="$(run "$D4" "v0.3.5
v3.5.1
v3.56
v3.56.9
v3.571" manual)"
[ "$OUT" = "3.57" ] && ok "tags on other bases are ignored" || fail "printed '$OUT', want '3.57'"

# A dot in the base must be a literal, not a regex wildcard.
D5="$TMPD/dot"; make_tree "$D5" "0.1.0" "v3.5" "v1.4.1"
OUT="$(run "$D5" "v375.1" manual)"
[ "$OUT" = "3.5" ] && ok "the base dot is matched literally" || fail "printed '$OUT', want '3.5'"

# --- a two-component current version is normal, not an error -------------
# Going 3.57 -> 3.57.1 means __version__ legitimately has two components.
D6="$TMPD/twocomp"; make_tree "$D6" "3.57" "v3.57" "v1.4.1"
OUT="$(run "$D6" "v3.57" manual)"
[ "$OUT" = "3.57.1" ] && ok "a two-component current version bumps cleanly" || fail "printed '$OUT', want '3.57.1'"
[ "$(g "$D6/src/stepss/__init__.py" __version__)" = "3.57.1" ] \
    && ok "__version__ rewritten" || fail "__version__=$(g "$D6/src/stepss/__init__.py" __version__)"

# --- a non-numeric RAMSES_VERSION must fail, not produce a junk version ---
D7="$TMPD/junk"; make_tree "$D7" "3.57" "not-a-version" "v1.4.1"
OUT="$(run "$D7" "" manual 2>/dev/null)"
RC=$?
[ "$RC" -ne 0 ] && ok "non-numeric RAMSES_VERSION exits non-zero" \
    || fail "non-numeric RAMSES_VERSION should exit non-zero, got $RC"
[ -z "$OUT" ] && ok "non-numeric RAMSES_VERSION prints nothing" \
    || fail "printed '$OUT'"

# --- the shape and order of a new RAMSES tag -----------------------------
# expect_ramses <bundled> <tag> <want> <stepss-tags>
expect_ramses() {
    local d out
    d="$(mktemp -d "$TMPD/new.XXXXXX")" || no_tmpdir
    make_tree "$d" "0.3.5" "$1" "v1.7.2"
    out="$(run "$d" "$4" ramses "$2")"
    [ "$out" = "$3" ] && ok "ramses $2 after '$1' gives $3" \
        || fail "ramses $2 after '$1' printed '$out', want '$3'"
    [ "$(g "$d/src/stepss/_bundled.py" RAMSES_VERSION)" = "$2" ] \
        && ok "ramses $2 after '$1' is recorded" || fail "ramses $2 after '$1' not recorded"
}

# refuse_ramses <bundled> <tag> <word of the reason>
refuse_ramses() {
    local d out rc label
    label="ramses $(printf '%q' "$2") after '$1'"
    d="$(mktemp -d "$TMPD/ref.XXXXXX")" || no_tmpdir
    make_tree "$d" "0.3.5" "$1" "v1.7.2"
    cp -R "$d/src" "$d/before"
    out="$(run "$d" "v4.06" ramses "$2" 2>"$d/err")"; rc=$?
    [ "$rc" -eq 1 ] && ok "$label exits 1" || fail "$label exited $rc, want 1"
    [ -z "$out" ] && ok "$label prints nothing on stdout" || fail "$label printed '$out'"
    grep -q "^FAIL: .*$3" "$d/err" && ok "$label says '$3'" \
        || fail "$label does not say '$3': $(cat "$d/err")"
    diff -r "$d/before" "$d/src" >/dev/null && ok "$label changes no file" \
        || fail "$label changed a file"
}

# One tree through consecutive releases, so each step sees the files the
# previous one wrote.
D8="$TMPD/unpadded"; make_tree "$D8" "4.06" "v4.06" "v1.7.2"
TAGS8="v4.06"
step() {  # step <want> <args...>
    local want="$1" out; shift
    out="$(run "$D8" "$TAGS8" "$@")"
    [ "$out" = "$want" ] && ok "$* gives $want" || fail "$* printed '$out', want '$want'"
    TAGS8="$TAGS8
v$out"
}
step 4.7   ramses v4.7
step 4.7.1 helios v1.8.0
step 4.10  ramses v4.10
step 5.0   ramses v5.0

refuse_ramses v4.06 v4.07  "MAJOR.MINOR"
refuse_ramses v4.06 v4.7.1 "MAJOR.MINOR"
refuse_ramses v4.06 v5.00  "MAJOR.MINOR"
refuse_ramses v4.06 v04.7  "MAJOR.MINOR"
refuse_ramses v4.06 4.7    "MAJOR.MINOR"
refuse_ramses v4.06 "v4.7
v4.7"                      "MAJOR.MINOR"
refuse_ramses v4.06 v4.05  "MAJOR.MINOR"
refuse_ramses v4.06 v4.1   "not newer"
refuse_ramses v4.06 v4.6   "not newer"
refuse_ramses v4.10 v4.9   "not newer"
refuse_ramses junk  v4.7   "not a numeric version"

# The bundled tag itself is accepted whatever its shape: a forced re-run or a
# rehearsal names it again.
expect_ramses v4.06 v4.06 4.06.1 "v4.06"

# With nothing bundled there is nothing to compare, so only the shape counts.
expect_ramses "" v4.7 4.7 ""
refuse_ramses "" v4.07 "MAJOR.MINOR"

# The rule is for a new RAMSES tag only: a padded bundled version stays a
# valid base for the other two sources.
for ARGS in "helios v1.7.3" "manual"; do
    D9="$(mktemp -d "$TMPD/base.XXXXXX")" || no_tmpdir
    make_tree "$D9" "4.06" "v4.06" "v1.7.2"
    # shellcheck disable=SC2086  # the source and its tag are two arguments
    OUT="$(run "$D9" "v4.06" $ARGS)"
    [ "$OUT" = "4.06.1" ] && ok "$ARGS on v4.06 gives 4.06.1" \
        || fail "$ARGS on v4.06 printed '$OUT', want '4.06.1'"
done

# --- the files must stay importable --------------------------------------
python3 -c "
import ast
ast.parse(open('$D/src/stepss/_bundled.py').read())
ast.parse(open('$D/src/stepss/__init__.py').read())
" && ok "both files still parse as Python" || fail "a rewritten file is not valid Python"

# --- regression: a failed __version__ rewrite must not still publish ------
# Two identical __version__ lines make the rewrite's "exactly one match"
# guard fire. The script must detect that failure and abort *before*
# touching _bundled.py, print nothing on stdout, and exit non-zero.
DUPD="$TMPD/dup"
mkdir -p "$DUPD/src/stepss"
cat > "$DUPD/src/stepss/__init__.py" <<'EOF'
__package_name__ = "stepss"
__version__ = '3.57'
__version__ = '3.57'
__author__ = "Petros Aristidou"
EOF
cat > "$DUPD/src/stepss/_bundled.py" <<'EOF'
RAMSES_VERSION = "v3.57"
HELIOS_VERSION = "v1.4.1"
EOF
BUNDLED_BEFORE="$(cat "$DUPD/src/stepss/_bundled.py")"
OUT="$(run "$DUPD" "v3.57" ramses v3.60 2>/dev/null)"
RC=$?
[ "$RC" -ne 0 ] && ok "duplicated __version__ exits non-zero" \
    || fail "duplicated __version__ should exit non-zero, got $RC"
[ -z "$OUT" ] && ok "duplicated __version__ prints nothing on stdout" \
    || fail "duplicated __version__ printed '$OUT' on stdout"
BUNDLED_AFTER="$(cat "$DUPD/src/stepss/_bundled.py")"
[ "$BUNDLED_AFTER" = "$BUNDLED_BEFORE" ] && ok "duplicated __version__ leaves _bundled.py untouched" \
    || fail "_bundled.py was modified despite a failed rewrite"

echo ""
if [ "$FAILURES" -eq 0 ]; then echo "PASS: all assertions held"; exit 0; fi
echo "$FAILURES failure(s)"; exit 1
