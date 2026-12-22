# disslucc-benchmark

[![CI](https://github.com/LambdaGeo/disslucc-benchmark/actions/workflows/ci.yml/badge.svg)](https://github.com/LambdaGeo/disslucc-benchmark/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![disslucc-benchmark: Zenodo DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.23169807.svg)](https://doi.org/10.5281/zenodo.23169807)
[![luccme-goldens v1.1.0: Zenodo DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.23161342.svg)](https://doi.org/10.5281/zenodo.23161342)
[![Engine: disslucc](https://img.shields.io/badge/Engine-disslucc-green.svg)](https://github.com/DisSModel/disslucc)

**How much of LuccME does disslucc implement? This repository measures it, lab by lab, against TerraME reference outputs.**

It runs `disslucc` on the LuccME 3.1 functional labs and compares, for every cell and every simulated year, land use (`<lu>_out`), potential (`<lu>_pot`), the number of iterations of the allocation's convergence loop and, where the lab reports it, the maximum error against the demand, with the goldens that TerraME 2.0.1 produced. No TerraME installation is needed.

No reference data is stored here. Goldens, lab scripts and input layers are downloaded from one exact release of [`luccme-goldens`](https://github.com/LambdaGeo/luccme-goldens) (`v1.1.0`) and verified by SHA-256 before use.

---

## 1. Quick start

Requires Python 3.11 or later (tested with 3.11, 3.12 and 3.13); a virtual environment is recommended.

```bash
git clone https://github.com/LambdaGeo/disslucc-benchmark && cd disslucc-benchmark
python3 -m venv .venv && source .venv/bin/activate
make install        # disslucc 0.6.0 (PyPI) + dependencies
make install-lock   # or: exact versions verified to reproduce the README (requirements.lock)
make benchmark      # downloads the references (~40 MB, once), runs, prints the table; exit 1 if a criterion is missed
make coverage       # which of the 21 labs disslucc covers
make timing         # time and peak memory of each scenario (informational; about 5 minutes)
make benchmark LAB=lab03   # one scenario
```

The first run takes about a minute, most of it the download; later runs take about 10 seconds. Every scenario prints one row (section 3) and the tables are also written to `reports/luccme_labs.json` and, in CI, to the job summary.

## 2. What is checked, and why it can be trusted

For each scenario `benchmarks/luccme_labs/run.py`:

1. **Verifies provenance.** The golden's `manifest.json` must say `status: ok` and carry the SHA-256 of the Lua script pinned here, so the golden really comes from that lab. Every number transcribed from the Lua into `scenarios.py` (demand, coefficients, `maxDifference`...) is looked up in the Lua text, so a value that does not appear in the script fails before any simulation is compared. (The check does not tie a value to its parameter name: two coefficients swapped with each other pass it and are caught by the comparison in step 3.)
2. **Runs the lab with disslucc** on the same cells the lab used (by each cell's own `row`/`col`; no resampling, so no alignment error).
3. **Compares with the golden**, cell by cell and year by year: largest and mean absolute error per column, iterations per year (must be equal) and, in lab03 and lab06, the "Maximum error" per year against `terrame.log`. TerraME's log also reports that value for the other continuous labs, but disslucc's `AllocationCClueLike` does not expose it yet, so it is not compared there.
4. **Applies the criterion** declared in `labs.toml`. `expect = "match"` scenarios make the run exit 1 if missed; `expect = "differs"` scenarios are reported only.

The thresholds are **regression guards**, set just above what was measured, not claims of equivalence beyond that. The tests of the checker itself: tightening a threshold fails the run, and a mistyped coefficient fails the provenance check (see `tests/`).

## 3. Results

disslucc 0.6.0 · dissmodel 0.7.0 · goldens: `luccme-goldens` `v1.1.0` (TerraME 2.0.1 + LuccME 3.1).

| Scenario | Components | Cells | Years | Iterations vs TerraME | MAE (worst column) | Max abs error | Criterion | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `lab01` | PreComputed + CLinearRegression + CClueLike (`maxDifference` 5000) | 6,574 | 2008–2014 | identical | 3.0e-08 | 5.1e-07 | iterations exact, max ≤ 1e-6 | match |
| `lab02` | PreComputed + CSpatialLagRegression + CClueLike (1643) | 6,574 | 2008–2014 | identical | 1.5e-08 | 2.3e-06 | iterations exact, max ≤ 1e-5 | match |
| `lab03` | PreComputed + CSpatialLagRegression + CClueLikeSaturation (1643) | 6,574 | 2008–2014 | identical | 2.3e-13 | 5.0e-13 | iterations exact, max ≤ 1e-9, log max error rel ≤ 1e-9 | match |
| `lab04` | lab02 with `DemandComputeTwoDates` (final year 2014, layers `f2014`/`d2014`) instead of a demand table | 6,574 | 2008–2014 | identical | 1.5e-08 | 2.4e-06 | iterations exact, max ≤ 1e-5 | match |
| `lab05` | lab04 with `DemandComputeThreeDates` (middle year 2011, final year 2014) | 6,574 | 2008–2014 | identical | 1.5e-08 | 2.3e-06 | iterations exact, max ≤ 1e-5 | match |
| `lab06` | same as lab03 + `updateYears = {2009}` (`ti` from `csAC_2009`) | 6,574 | 2008–2014 | identical | 2.3e-13 | 5.0e-13 | same as lab03 | match |
| `lab07` | same as lab02 to 2025, `updateYears = {2009, 2020}` (`ti` from `csAC_2009`; `uc_us`, `uc_pi` from `csAC_cenarioA_2020`) | 6,574 | 2008–2025 | identical | 1.7e-08 | 3.0e-06 | iterations exact, max ≤ 1e-5 | match |
| `lab08` | lab02 with CSpatialLagLinearRegressionMix (a `rodovias` term in `d`'s regression; the roads model never switches: no `updateYears`) | 6,574 | 2008–2014 | identical | 1.4e-08 | 2.3e-06 | iterations exact, max ≤ 1e-5 | match |
| `lab09` | PreComputed + CSampleBased + CClueLike (5000) | 6,574 | 2008–2014 | identical | 1.4e-08 | 4.5e-07 | iterations exact, max ≤ 1e-6 | match |
| `lab10` | PreComputed + DNeighSimpleRule + DSimpleOrdering | 5,914 | 1999–2004 | n/a (no loop) | 9.2e-16 | 4.3e-13 | max ≤ 1e-9 | match |
| `lab11` | PreComputed + DInverseDistanceRule + DSimpleOrdering | 5,914 | 1999–2004 | n/a (no loop) | 2.9e-08 | 8.2e-06 | max ≤ 1e-4 | match |
| `lab12` | PreComputed + DNeighInverseDistanceRule + DSimpleOrdering | 5,914 | 1999–2004 | n/a (no loop) | 2.9e-08 | 8.2e-06 | max ≤ 1e-4 | match |
| `lab13` | PreComputed + DLogisticRegression + DSimpleOrdering | 5,914 | 1999–2004 | n/a (no loop) | 3.0e-08 | 1.2e-07 | max ≤ 1e-6 | match |
| `lab14` | PreComputed + DLogisticRegressionNeighAttract + DClueSLike (500) | 5,914 | 1999–2004 | identical | 9.0e-08 | 3.0e-07 | iterations exact, max ≤ 1e-6 | match |
| `lab15` | PreComputed + DLogisticRegression + DClueSLike (300) | 5,914 | 1999–2004 | identical | 3.0e-08 | 1.2e-07 | iterations exact, max ≤ 1e-6 | match |
| `lab16` | lab15 with `DemandComputeTwoDates` (final year 2004, layers `f04`/`d04`) | 5,914 | 1999–2004 | identical | 3.0e-08 | 1.2e-07 | iterations exact, max ≤ 1e-6 | match |
| `lab17` | lab16 with `DemandComputeThreeDates` (middle year 2004, final year 2007) | 5,914 | 1999–2004 | identical | 3.0e-08 | 1.2e-07 | iterations exact, max ≤ 1e-6 | match |
| `lab18` | PreComputed + DSampleBased + DClueSLike (5000) | 5,914 | 1999–2004 | identical | 1.1e-08 | 5.6e-08 | iterations exact, max ≤ 1e-6 | match |
| `lab19` | lab20 with DClueSNeighOrdering | 5,914 | 1999–2004 | identical | 6.7e-08 | 2.7e-07 | iterations exact, max ≤ 1e-6 | match (36 values NaN in both) |
| `lab20` | ComputeTwoDates + DLogisticRegressionNeighAttractRepulsion + DClueSLike | 5,914 | 1999–2004 | identical | 6.7e-08 | 2.7e-07 | iterations exact, max ≤ 1e-6 | match (36 values NaN in both) |
| `lab21` | PreComputed + DLogisticRegression + DClueSNeighOrdering (500) | 5,914 | 1999–2004 | identical | 3.0e-08 | 1.2e-07 | iterations exact, max ≤ 1e-6 | match |
| `lab01_md1643` | `lab01` with `maxDifference` 1643 (`MD=1643`): the convergence loop runs, **0,0,8,26,18,17,17** iterations per year | 6,574 | 2008–2014 | identical | 3.0e-08 | 5.1e-07 | iterations exact, max ≤ 1e-6 | match |
| `lab15_md10` | `lab15` with `maxDifference` 10 (`MD=10`): **0,67,56,56,61,61** iterations per year | 5,914 | 1999–2004 | identical | 3.0e-08 | 1.2e-07 | iterations exact, max ≤ 1e-6 | match |
| `lab01_md1643/cell_correction` | `lab01_md1643` with disslucc's default: **0,0,0,14,17,16,16** iterations per year (TerraME: 0,0,8,26,18,17,17) | 6,574 | 2008–2014 | differ | 2.6e-03 | 2.8e-02 | reported only | differs (by design) |
| `lab01/cell_correction` | `lab01` with disslucc's default | 6,574 | 2008–2014 | identical | 1.4e-03 | 3.9e-02 | reported only | differs (by design) |

The 5e-13 of lab03/lab06 is the precision of the goldens (12 decimals). The 1e-7 of lab01/lab15/lab16/lab17 and the up to 3e-6 of lab02/lab04/lab05/lab07 (almost all in the `f` potential) are float32 noise of the raster backend and of the CClueLike path.

The discrete labs with `DSimpleOrdering` (lab10–lab13) have no convergence loop, so TerraME logs no iterations. Their allocation sorts cells by potential and takes them in order; ties are broken as TerraME does, with a port of Lua 5.3's `table.sort` on the cells in `cs.cells` order (cell ids `"C{col}L{row}"` sorted as text), so a single cell allocated differently would show as an error of 1. lab11/lab12 allow 1e-4 because the inverse-distance potential reaches −489 where a distance is near zero and the drivers are read as float32. In lab19/lab20, two cells divide by zero in the neighbour repulsion term and are NaN in TerraME too (36 values over the years and columns); NaN in both counts as agreement and is reported in the status.

### What the results look like

<p align="center">
  <img src="docs/fig_models.png" width="92%" alt="A continuous and a discrete LuccME model, disslucc above and TerraME below, same cells and same colour limits" />
</p>

*Figure: one continuous and one discrete model, disslucc 0.6.0 on the top row and the TerraME 2.0.1 golden on the bottom row, on the same cells and with the same colour limits. Left, `lab01` (PreComputed + CLinearRegression + CClueLike, 6,574 cells): the deforested fraction `d` in 2014 and its change since 2008. Right, `lab15_md10` (PreComputed + DLogisticRegression + DClueSLike with `maxDifference` 10, 5,914 cells): the class of each cell in 2004 and the cells that changed class since 1999, coloured by the new class (237 cells). Under the continuous model, the largest absolute difference (5e-07, float32 noise); under the discrete model, the share of cells whose class agrees (100%); under both, whether the iterations of the allocation match TerraME's. The two rows are not expected to be distinguishable by eye; the table above has the numbers. `lab15` itself is not drawn because with `maxDifference` 300 no cell changes class (section 5). Regenerate with `make figure`.*

### Where disslucc differs from LuccME on purpose

`lab01/cell_correction` and `lab01_md1643/cell_correction`: LuccME's `AllocationCClueLike` never runs `correctCellChange`: its guard reads the field `cell.regionregionAloc` instead of `regionAloc`, so it is always false. disslucc runs the correction by default (the intended algorithm). The `lab01` and `lab01_md1643` scenarios set `cell_correction=False`, which reproduces TerraME in every year and every iteration count; the two extra scenarios pin the size of the deviation with the default.

In `lab01_md1643/cell_correction` the 2014 MAE is **0.0036** in `f` and in `d` (0 in `outros`, max 0.027): the figure `docs/validation.md` of disslucc reports as within the official 0.01 tolerance. All of it is the cell correction that TerraME skips, and the iteration counts also change (0,0,0,14,17,16,16 instead of 0,0,8,26,18,17,17).

## 4. Coverage of the 21 labs

`make coverage` prints the table; the source is `benchmarks/luccme_labs/catalog.toml`, read from each lab's Lua script.

**Validated: 21 of 21 labs at their published parameters**, plus two `maxDifference` variants that exercise the convergence loop. At the published parameters the loop accepts the first pass in every lab, so the loop itself is compared only in two allocations, `AllocationCClueLike` (`lab01_md1643`) and `AllocationDClueSLike` (`lab15_md10`); see section 5. Every component the labs use is implemented in disslucc (0.6.0 added the eleven that were missing: lab08–lab14 and lab18–lab21). Not ported, because no lab uses them: `DemandExternalModel` and GAL neighbourhood files.

> `catalog.toml` differs from the table in the `luccme-goldens` README in some labs (for example lab09 and lab13). The catalog follows the Lua scripts, which are what TerraME ran.

## 5. Limits of this evidence

- **The package labs barely exercise the convergence loop.** In every lab with a loop (lab01–lab09, lab14–lab21) the allocation is accepted at the first pass every year (iterations are `0`), so "iterations identical" says little there. That is why the two variants exist: with a smaller `maxDifference` the loop runs 8 to 67 times per year, and disslucc reproduces TerraME's iteration count in every year.
- **The variants are the same lab with `MD=` overriding `maxDifference`.** The golden's manifest records the override and the benchmark checks it against the scenario. They reproduce, to 1e-12, the copies kept in the disslucc repository, which came from the original scripts (`lab1_main.lua` and `lab6_main.lua`).
- **lab04, lab05, lab16 and lab17 check the demand components, not new allocation behaviour.** Each is lab02 or lab15 with the demand computed from the layers, so their outputs are close to those of the lab they derive from (compare the errors in the table). lab17 ends in 2004, before its final year 2007, so it uses only the first segment and gives the same result as lab16.
- **lab15 (package) is nearly non-discriminative.** With `maxDifference` 300 a static ranking by `prob_d − prob_f` already reproduces its output; the match shows the regression coefficients were transcribed correctly. `lab15_md10` is the one that exercises CLUE-S.
- **lab03 and lab06 do not reach `correctCellChange` nor saturation** (`changeLimiarValue = 1`). Those branches are checked against the original Lua on synthetic cases in the disslucc repository (`tests/test_lua_differential.py`), which are not part of this benchmark.
- **The scenarios do not exercise the executor or the rasterization.** They build each lab's model by hand and match cells by their own `row`/`col`; the executor and TOML path that a user runs rasterizes the layer at a `resolution` and, for `cs_moju`, loses cells (5,842 of 5,914 in the lab15 example), so it cannot be compared cell by cell with a TerraME golden.
- **`modify()` of the sample-based and Mix potentials is not checked here.** It runs only when the allocation iterates, and lab08/lab09 accept the first pass. disslucc has unit tests for it; a golden with a smaller `maxDifference` (as `lab01_md1643`) would check it.
- **Tie order depends on Lua's sort.** When Lua 5.3 would draw a clock-based pivot (very unbalanced partitions), not even TerraME reproduces its own order; disslucc warns. No lab reaches it.
- This is **engineering validation** (same results as a reference run), not scientific validation against observed data.

## 6. Timing (informational)

```bash
make timing REPS=5            # LAB=lab03 for one scenario
```

Each scenario runs in a fresh process, one warm-up repetition and `REPS` measured ones. The timed span is the whole scenario (reading the layers, building the model, simulating every year, recording each year's state); importing disslucc is not timed. `reports/timing_disslucc.json` gets the median, range, peak memory and a description of the machine. **Nothing here passes or fails**: times depend on the machine and on CI load.

Next to it the report shows the `Elapsed time` that TerraME printed in the golden's `terrame.log`. Read it as an order of magnitude, **not as a speed ratio**: it is a single run, at 1-second resolution, measured inside Docker on another machine, and it also includes the recorder that wrote every year's snapshot. `luccme-goldens` has a controlled TerraME measurement (repetitions, fixed CPU and memory limits, environment recorded) only for the `fill` datasets of [disscube-benchmark](https://github.com/LambdaGeo/disscube-benchmark); if one is added for the labs, this report can pin it the same way.

The scenarios call the disslucc models directly and **do not go through the executor** of dissmodel, so the per-phase times (`time_load_sec`, `time_run_sec`) that its lifecycle records are not available here.

## 7. Reproducibility chain

| Level | Artifact | Pinned version |
| --- | --- | --- |
| Engine | [`disslucc`](https://github.com/DisSModel/disslucc) | `0.6.0` on PyPI (`requirements.txt`; DOI of each release on Zenodo, see disslucc's `CITATION.cff`) |
| Reference outputs, lab scripts, input layers | [`luccme-goldens`](https://github.com/LambdaGeo/luccme-goldens) | `v1.1.0`, DOI [10.5281/zenodo.23161342](https://doi.org/10.5281/zenodo.23161342) (`references.toml`, every file with its SHA-256) |
| Lua components (differential test) | [`terrame-docker`](https://github.com/profsergiocosta/terrame-docker) | `v0.4.2`, DOI [10.5281/zenodo.23160784](https://doi.org/10.5281/zenodo.23160784) (`[lua_files]` in `references.toml`, SHA-256) |
| Reference generator | [`terrame-docker`](https://github.com/LambdaGeo/terrame-docker) / `profsergiocosta/terrame-luccme` | TerraME 2.0.1 + LuccME 3.1, recorded in each golden's `manifest.json` |
| Benchmark | this repository | `v0.3.0`, DOI [10.5281/zenodo.24890370](https://doi.org/10.5281/zenodo.24890370); all versions: [10.5281/zenodo.23169807](https://doi.org/10.5281/zenodo.23169807) |

To use another version of the goldens: `make pins REF=<tag> GOLDENS=../luccme-goldens [DOI=...]`. It rewrites `references.toml` with the hashes read from `git show <ref>:<path>`, so nothing is copied by hand; a modified file fails with a hash mismatch.

## 8. Repository structure and what is still pending

```text
disslucc-benchmark/
├── Makefile                      # install, benchmark, coverage, references, timing, figure, test
├── requirements.txt              # disslucc pinned to the released 0.6.0
├── requirements.lock             # every package at a version verified to reproduce the README (make install-lock)
├── CHANGELOG.md
├── CITATION.cff
├── docs/fig_models.png           # figure of section 3 (make figure)
├── benchmarks/luccme_labs/
│   ├── references.toml           # luccme-goldens release + SHA-256 of every file used
│   ├── references.py             # download + hash check (pooch)
│   ├── pin_references.py         # re-pin to another luccme-goldens ref (make pins)
│   ├── timing.py                 # time and peak memory, informational (make timing)
│   ├── figure_models.py          # the figure of section 3 (make figure)
│   ├── scenarios.py              # the labs, as disslucc models (parameters from the Lua)
│   ├── labs.toml                 # criteria per scenario (match | differs)
│   ├── catalog.toml              # the 21 labs and their components, from the Lua
│   └── run.py                    # run, compare, provenance checks, tables
├── tests/test_labs.py            # pytest wrapper
├── tests/test_lua_differential.py # the Python ports against the original LuccME Lua (lupa)
├── .github/workflows/ci.yml      # runs on push, PR and weekly
└── .github/workflows/citation.yml # validates CITATION.cff as Zenodo reads it
```

Pending:

- Goldens with a smaller `maxDifference` for lab08/lab09, so `modify()` is compared too (section 5).
- Not migrated from disslucc: the discriminance tests and the Pontius & Millones metrics; they test the implementation rather than parity with a golden. (The finding of the lab15 test is recorded in section 5.)

## 9. Citation

See `CITATION.cff`. Upstream TerraME and LuccME are Copyright (C) 2001–2017 INPE and TerraLAB/UFOP.
