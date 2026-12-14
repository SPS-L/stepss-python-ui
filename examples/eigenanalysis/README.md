# Small-signal stability analysis: Kundur two-area system

`kundur_small_signal.ipynb` computes the eigenvalues, damping ratios,
participation factors and mode shapes of the Kundur two-area benchmark, with and
without its power system stabilisers, and shows that the inter-area mode is
unstable without them. The engine does the analysis itself.

```sh
pip install stepss notebook
jupyter notebook kundur_small_signal.ipynb
```

## Requires RAMSES 3.79 or newer

The analysis writes v2 results files from 3.79 onwards, which is what
`stepss.ssa` reads. An older bundle accepts the run and writes files this
notebook will not open.

The `stepss` version's leading components name the bundled RAMSES, so
`stepss.__version__` tells you directly:

```python
import stepss; print(stepss.__version__)   # needs >= 3.79
```

## What you should see

| | inter-area mode | area 1 local | area 2 local |
|---|---|---|---|
| **without PSS** | 0.625 Hz, zeta = **-0.0233** | 1.085 Hz, zeta = 0.099 | 1.116 Hz, zeta = 0.097 |
| **with PSS** | 0.624 Hz, zeta = **+0.1087** | 1.242 Hz, zeta = 0.288 | 1.295 Hz, zeta = 0.287 |

The sign of the inter-area damping ratio flips with the stabilisers: negative
means the 0.62 Hz oscillation between the two areas grows, so the operating
point is small-signal unstable. This reproduces Kundur, *Power System Stability
and Control*, Example 12.6.

Participation factors separate the two local modes on their own, without any
prior knowledge of the topology: the 1.085 Hz mode lists only G1 and G2, the
1.116 Hz mode only G3 and G4, and the inter-area mode lists all four.

## Files

| File | Purpose |
|---|---|
| `kundur_small_signal.ipynb` | The example, with commentary on each step |
| `lf.dat` | Power flow: buses, lines, transformers, operating point |
| `dyn.dat` | Dynamic data with the PSS enabled (`KSTAB = 20.0`) |
| `dyn_noPSS.dat` | Identical except `KSTAB = 0.0` on all four exciters |
| `solveroptions.dat` | Solver settings, including `$SCHEME DE`, which the analysis requires |
| `obs.dat` | Observables selection |
| `nothing.dst` | An empty disturbance set, required by the case format |

Running the notebook creates `run_pss/` and `run_nopss/`, one per variant, so
that the two sets of results files do not overwrite each other.

## The setting the analysis requires

`solveroptions.dat` already carries it, but it matters if you adapt this to
your own system:

- **`$SCHEME DE`.** Under the integrated scheme the pure differential-algebraic
  values exist only briefly inside the Newton loop, so the analysis refuses.

The refusal is loud: the process exits 78 and the reason is available from
`getLastErr()`.

`ssa.run()` supplies the record itself, in a generated file read after the
case's own data files, so a case of your own needs no edit. It is documented
here because a run driven by hand, through the `EIG` record or `sim.runSsa()`,
still needs it.

The reference frame is free. The linearised model carries the
centre-of-inertia speed of each island as an algebraic variable with its own
equation, under `$OMEGA_REF SYN` and `$OMEGA_REF COI` alike, so both frames
are accepted and give the same spectrum. Up to RAMSES 3.87 the analysis was
refused under the centre-of-inertia frame.

## Larger systems

The engine solves the reduced state matrix densely, which is tractable to a few
thousand states. Above `$EIG_MAX_STATES` (default 5000) it refuses and says so.
That regime needs sparse shift-invert methods, which
`scipy.sparse.linalg.eigs` can drive from the descriptor matrices `getJac()`
returns.

## Attribution

The Kundur data files are copied from
[SPS-L/stepss-test-systems](https://github.com/SPS-L/stepss-test-systems)
(Apache-2.0, `LICENSE` included here). The RAMSES implementation of the system
data is by Dr. Thierry Van Cutsem, University of Liege, 2024. Please cite the
original source of the system data:

> P. Kundur, *Power System Stability and Control*, McGraw-Hill, 1994
> (two-area system, Example 12.6).
