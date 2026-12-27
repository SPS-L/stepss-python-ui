# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

stepss is the Python interface to RAMSES, the time-domain dynamic simulator
in the STEPSS platform, plus `stepss.helios`, a wrapper over the Helios AC
power-flow engine. It builds neither native component: it **bundles** shared
libraries built by `stepss-ramses` and `stepss-helios` (both private) and
ships them inside a single fat `py3-none-any` wheel on PyPI.

Package source lives under `src/`; `src/setup.py` parses `__version__` out of
`src/stepss/__init__.py` by regex rather than importing it, so that
assignment must stay a plain `__version__ = 'x.y.z'` at the start of a line.

## CI-managed paths: do not hand-edit

- `src/stepss/libs/{lin,win,mac}/`: the bundled binaries
- `src/stepss/_bundled.py`: records which upstream versions are bundled
- `src/stepss/__init__.py`'s `__version__`: bumped by the automation

These are written by `.github/workflows/sync-upstream-release.yml`. A manual
edit is silently overwritten by the next sync, and editing `_bundled.py` by
hand will make a genuine sync look like a duplicate and be skipped.

To refresh binaries deliberately, run the same scripts CI runs:

```sh
tools/update_ramses_libs.sh v3.55     # needs gh auth for SPS-L/stepss-ramses
tools/update_helios_libs.sh v1.2.0    # needs gh auth for SPS-L/stepss-helios
```

## Version numbers

The version is `<bundled RAMSES version>[.<counter>]`, so its leading
components always name the RAMSES shared library inside the wheel. Same rule
and same algorithm as `next_version` in stepss-java-ui's `tools/ci/release.py`:

| Trigger | Version |
|---|---|
| ramses publishes v4.9 | `4.9` |
| helios publishes after that | `4.9.1` |
| python-only release after that | `4.9.2` |
| ramses publishes v4.10 | `4.10` |

A RAMSES tag is `vMAJOR.MINOR` without zero padding, and its parts are whole
numbers: v4.10 follows v4.9 and is newer than v4.1. `tools/bump_version.sh`
refuses a new RAMSES tag of any other shape (`v4.07`, `v4.7.1`, `v5.00`) and one
that is not newer than the bundled tag, before it writes a file. That includes a
rehearsal of an older tag. The tag already bundled is accepted as it is spelled,
so a forced re-run or a rehearsal of `v4.06` works. `v4.00` to `v4.06` are padded
and stay valid; PyPI drops the leading zero and lists them as 4.0 to 4.6, so
`v4.6` would be the same release as `v4.06` and is refused after it.

`tools/bump_version.sh` derives the counter from **the tags that already
exist**, not from a stored number, so there is nothing to drift out of step: a
RAMSES bump restarts the sequence by itself, because no tag on the new base
exists yet, and re-running a failed release recomputes the same value. The
checkout it runs under therefore needs the tags, hence `fetch-depth: 0`.

The bare version goes to whichever release is *first* on a given RAMSES base,
whatever triggered it; a helios release is `.1` only if a release on that base
already happened.

Versions up to and including `0.3.5` predate this scheme: they were a plain
incrementing patch with no relation to the bundled RAMSES. `0.3.5` already
bundled v3.57, and no release was cut on that base afterwards, so the scheme
opens at `3.58`.

**The `stepss` distribution on PyPI starts at `3.59`**: every earlier version
was published under the retired name, so nothing below `3.59` is installable as
`stepss`. Check that before writing a pin or an install command, here, in
`README.rst` or on the docs site. The docs site published `pip install
"stepss~=3.58.0"` for a while, which resolves to nothing.

## Release automation

Publishing a release in either upstream fires `repository_dispatch` at this
repo (`ramses-release` / `helios-release`). The sync workflow then refreshes
only that upstream's binaries, computes the version, builds the wheel
**once**, and gates *that exact wheel* with the full pytest suite on
`ubuntu-24.04`, `windows-latest` and `macos-15`. Only if all three pass does it
fast-forward `master`, cut a release, and publish to PyPI.

A **python-only release** takes the same path, triggered by hand:
`workflow_dispatch` with source `manual` and `publish` ticked. It refreshes no
binaries and changes no bundled version; it just takes the next counter on the
current base and puts the package through the identical build-and-gate.

Things that are easy to get wrong here:

- **PyPI runs last, deliberately.** A version number can never be reclaimed, so
  every recoverable step happens first. If the upload alone fails, the tested
  wheel is already attached to the GitHub release and
  `python-publish.yml` (break-glass, `workflow_dispatch` with a tag input)
  uploads that file. It does **not** rebuild: rebuilding would ship bytes no
  gate ever saw.
- **`workflow_dispatch` rehearses unless `publish` is ticked.** Left off, it
  runs fetch → build → gate and stops, reaching neither `master` nor PyPI, which
  is how the pipeline is tested. `release` is gated on
  `needs.fetch.outputs.rehearsal == 'false'` alone, so ticking `publish` is what
  makes a hand-triggered run real. Do not "simplify" that guard: the quoting on
  the `'true'` / `'false'` string comparisons is load-bearing, since an
  unquoted comparison coerces an empty input and would fail *open*; an
  unset `publish` must land on rehearsal.
- **A duplicate dispatch is skipped**, by comparing the incoming tag against
  `_bundled.py`. `client_payload[force]=true` bypasses that one guard and
  nothing else, for the case where a bundle was refreshed outside the
  automation and never published. It is a deliberate human action; an upstream
  must never set it, or every re-run of its release workflow spends a PyPI
  version.
- **A superseded sync is silent.** GitHub keeps one pending run per concurrency
  group, and a run cancelled while queued executes *zero* jobs, so nothing
  inside the workflow can report it. `bundled-drift-check.yml` is the backstop:
  it compares bundled versions against each upstream's latest, and `master`'s
  version against PyPI, and files an issue on divergence.

## Testing

```sh
pip install ./src pytest
pytest tests/ -v
```

`tests/test_nordic.py` is the RAMSES regression gate: it drives the Nordic
voltage-collapse case through the shared library and compares the trajectory
against `tests/baselines/nordic_baseline.npz` via `tools/compare_trj.py`.

- **The baseline is shared byte-for-byte with `stepss-ramses`.** The shared
  library and the standalone executable reach the same trajectory bit-exactly
  on all three platforms, so one baseline serves both repos. Keep them in step;
  see `tests/baselines/README.md` before regenerating, and expect the gate to
  fail on a legitimate solver change: that is a reviewed baseline update, not
  an automatic pass.
- **The collapse trip is by design.** `execSim()` raises `RAMSESError` with flag
  `-1` and a message naming `sim_minmaxvolt`; a run that completes cleanly is
  the regression. `RAMSESError` is not exported at package level: import it
  from `stepss.globals`.
- **A 0 flag does not mean the run reached STOP.** Up to RAMSES 3.84 the
  engine ended a run on `Divergence. Simulation stopped` by setting its end
  flag alone, so `ramses()` returned 0 exactly as for a finished run; later
  engines return -1 with the message in `getLastErr()`. Older engines, and
  any other early end the engine does not flag, are why `execSim()` and
  `contSim()` also compare `getSimTime()` with the STOP time of the `.dst`
  and raise `RAMSESError`, quoting the engine's last `t = ...` line from the
  trace file, when the run fell short. Keep that check even once the bundled
  engine flags divergence. `endSim()` skips the check
  (ending early is its job), and so does `$LATENCY` early stopping, which the
  engine logs as `All equipment is latent`. `tests/test_divergence.py` drives
  the engine's divergence branch with an unreachable `$NEWTON_TOLER` and
  accepts either route, and pins the STOP-time check against a fake engine.
- **`endSim()` after the trip returns 0 and does nothing.** The trip ends
  the run, and `endSim()` calls the engine only while a run is paused: the
  last engine call returned 112. That is tracked in `sim._paused`, not read
  from `get_end_simul()`, which is 0 before any run as well as during one.
  The flag is kept per loaded library (`sim._engines`, keyed on the handle),
  not per object: two `sim` objects on one path get the same library and so
  drive one engine, and the record is dropped when the last of them closes
  the library, since a reload can reuse the handle value with fresh state.
  Without that guard `continue_simul` fails with -2 ("no simulation in
  progress") on engines after v4.00 (SPS-L/stepss-ramses#45), and with -1
  on "Load records" on v4.00 and earlier.
  `obs.trj` is complete after the trip either way. `contSim()`, `getJac()` and
  `runSsa()` still raise when nothing is paused; `tests/test_end_sim.py` pins
  both halves.

Helper scripts in `tools/` each have a `tools/test_*.sh` alongside them (the
convention `stepss-uramses` uses). Run them after any change:

```sh
bash tools/test_bump_version.sh
bash tools/test_update_ramses_libs.sh
bash tools/test_compare_versions.sh
```

**Logic that a workflow depends on belongs in `tools/`, not in a heredoc.**
`bundled-drift-check.yml` used to compare versions with an inlined Python
snippet that required exactly three numeric components, justified by a comment
claiming `bump_version.sh` enforced that shape. When the scheme changed to
`<ramses-version>[.<counter>]`, the commit updated `bump_version.sh`, its
tests, the sync workflow and this file, but not that snippet. Nothing tested
it, so the mismatch stayed invisible until the first bare release (`3.58`)
turned the scheduled run red. It now lives in `tools/compare_versions.py` with
a test beside it, which is the only reason that class of drift is catchable.

## Bundled binaries have system dependencies

`ramses.so` is dynamically linked against OpenBLAS and the GCC/gfortran
runtimes. A machine without them fails at library load, not at import:

- Linux: `libopenblas0 libgfortran5 libgomp1`
- macOS: `brew install openblas gcc`, and RAMSES on macOS is **arm64 only**
- Windows: nothing; that build is statically linked and self-contained

Every CI job that loads the library installs these. Windows needs no step, and
adding one is wasted time. `libhelios_api.so` needs only `libstdc++`, which is
why the Helios tests passed for a long time before any test exercised RAMSES.

## Conventions

- Never chain git commands with `&&`, `||` or `;`. Run each separately.
- Never use `gh api -F`; always `-f`. `-F` reads a value from a local file when
  it starts with `@`, and git permits a tag named `@evil`.
- The RAMSES API is camelCase (`addData`, `execSim`); `stepss.helios` is
  deliberately PEP 8 snake_case.
- **`pyramses` is a closed chapter, not a name to serve.** The project is
  archived on PyPI holding zero releases, so the name is held permanently and
  cannot receive uploads. `pip install pyramses` fails with a bare resolver
  error, which is the intended end state. Do not add a shim, a tombstone, a
  redirect package or a publish workflow back: an archived project rejects
  uploads, so none of it could reach PyPI, and a forwarding shim is what kept
  the old name alive long after the rename. This repo publishes `stepss` only.

## Trusted publishers bind to a workflow filename

A PyPI trusted publisher matches on (repository, **workflow filename**,
environment), so every workflow that uploads needs its own publisher entry on
the project. A *pending* publisher is the variant for a project PyPI has never
seen: the first upload through that exact publisher registers the project and
promotes the entry. It can only ever be promoted once.

The trap that already bit: `stepss` was registered by the upload in
`sync-upstream-release.yml`, so a pending publisher naming `python-publish.yml`
stayed pending forever and `python-publish.yml` was left with no usable
publisher at all. That workflow is the break-glass path for a failed upload, so
the failure would only surface at the moment it was needed. Once a project
exists, add publishers under the project's own publishing settings; a pending
entry will not attach to it.

## Cross-repo names move in lockstep

`tools/update_ramses_libs.sh` hard-fails unless every expected RAMSES asset
name is present in the release it is pointed at, and the upstreams dispatch
here under a named secret. Both are contracts with `stepss-ramses` and
`stepss-helios`: renaming either side alone breaks the sync, and a dispatch
under a dropped secret name 401s upstream without this repo hearing anything.
Change both sides in the same pass, and remember that a renamed asset only
exists on releases cut *after* the rename.

The small-signal results files are the same kind of contract, with two readers
rather than one build script. `src/stepss/ssa.py` here and `my.stepss.ssa` in
`stepss-java-ui` both parse `<basename>_modes.dat`, `<basename>_pf.dat` and
`<basename>_ms.dat` at the fixed column offsets the engine's `ssa.f90` writes
them at, and both read and write the same `.ssa` archive format. A change to a
field offset, the modes file's banner version, the archive's magic line or the
set of files a run's `members()` produces has to move the engine's writer in
`stepss-ramses/src/core/ssa.f90` and both readers in the same pass: the
`_MODES_FIELDS`, `_PF_FIELDS` and `_MS_FIELDS` offsets in `src/stepss/ssa.py`
here, the `FORMAT_VERSION` and `ARCHIVE_FORMAT_VERSION` constants and `members()`
in the same file, and on the Java side the column offsets in `SsaModes.java`,
`SsaParticipation.java` and `SsaModeShapes.java` (not `Columns.java`, which is a
shared field-extraction helper holding no offsets), the modes banner `FORMAT_VERSION`
in `SsaModes.java`, and the archive `FORMAT_VERSION` in `SsaArchive.java`: note that
the archive constant is a separate number. A reader left behind does not fail
loudly: it keeps parsing the old layout and reports whatever happens to fall in
the columns it is still reading.
