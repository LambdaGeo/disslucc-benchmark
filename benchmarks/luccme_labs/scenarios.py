"""disslucc scenarios that mirror LuccME labs.

Each scenario builds the lab's model with disslucc (inputs from the pinned luccme-goldens
layers) and returns, for every year, `<lu>_out` and `<lu>_pot` of every cell, plus the
convergence-loop iterations and maximum error per year. Parameters are transcribed from the
lab's Lua script; `declared` lists every number transcribed so that `run.py` can check
each one against the Lua text (a typo fails before any simulation is compared).
"""
from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass, field

import geopandas as gpd
import numpy as np
import pandas as pd
from disslucc import (
    AllocationClueLike,
    AllocationClueLikeSaturation,
    AllocationDClueSLike,
    AllocationDClueSNeighOrdering,
    AllocationDSimpleOrdering,
    AllocationSpec,
    DemandComputeThreeDates,
    DemandComputeTwoDates,
    DemandPreComputedValues,
    InverseDistanceRuleSpec,
    LogisticRegressionSpec,
    NeighAttractSpec,
    PotentialCSampleBased,
    PotentialCSpatialLagLinearRegressionMix,
    PotentialDInverseDistanceRule,
    PotentialDLogisticRegression,
    PotentialDLogisticRegressionNeighAttract,
    PotentialDLogisticRegressionNeighAttractRepulsion,
    PotentialDNeighInverseDistanceRule,
    PotentialDNeighSimpleRule,
    PotentialDSampleBased,
    PotentialLinearRegression,
    PotentialSpatialLagRegression,
    RegressionSpec,
    RoadsModelSpec,
    SampleBasedSpec,
    SaturationAllocationSpec,
    SpatialLagMixSpec,
    SpatialLagRegressionSpec,
)
from dissmodel.core import Environment, Model
from dissmodel.geo.raster.backend import RasterBackend

import references as ref


@dataclass
class Run:
    table: pd.DataFrame            # index (year, row, col); columns <lu>_out, <lu>_pot
    iterations: list[int]          # per year
    max_error: list[float] | None  # per year (continuous allocations)


@dataclass
class Scenario:
    lab: str                       # lab whose Lua script the parameters come from
    run: Callable[[], Run]
    declared: list[float] = field(default_factory=list)  # numbers transcribed from the Lua
    golden: str | None = None      # golden directory; defaults to `lab` (a variant: lab01_md1643)
    max_difference: float | None = None  # `MD=` override the golden was generated with, if any

    @property
    def golden_name(self) -> str:
        return self.golden or self.lab


class _Recorder(Model):
    """Snapshots `<lu>` and `<lu>_pot` at the end of every step (create it after the allocation)."""

    def setup(self, backend, rows, cols, land_use_types):
        self.backend, self.rows, self.cols, self.lus = backend, rows, cols, land_use_types
        self.snaps: list[dict[str, np.ndarray]] = []

    def execute(self):
        snap = {}
        for lu in self.lus:
            # LuccME's <lu>_out where the allocation keeps it apart from the class (DClueSNeighOrdering).
            out = self.backend.arrays.get(f"{lu}_out", self.backend.get(lu))
            snap[f"{lu}_out"] = np.asarray(out, dtype=np.float64)[self.rows, self.cols].copy()
            snap[f"{lu}_pot"] = np.asarray(self.backend.get(f"{lu}_pot"), dtype=np.float64)[self.rows, self.cols].copy()
        self.snaps.append(snap)


def _table(rec: _Recorder, years: list[int]) -> pd.DataFrame:
    frames = []
    for year, snap in zip(years, rec.snaps, strict=True):
        f = pd.DataFrame(snap)
        f["year"], f["row"], f["col"] = year, rec.rows, rec.cols
        frames.append(f)
    return pd.concat(frames).set_index(["year", "row", "col"]).sort_index()


def _grid(cells: gpd.GeoDataFrame, columns: list[str], dtype=np.float32) -> tuple[RasterBackend, np.ndarray, np.ndarray]:
    """Raster by the cells' own (row, col): no resampling, so no alignment error."""
    rows, cols = cells["row"].astype(int).values, cells["col"].astype(int).values
    shape = (int(rows.max()) + 1, int(cols.max()) + 1)
    backend = RasterBackend(shape=shape)
    mask = np.zeros(shape, dtype=np.float32)
    mask[rows, cols] = 1.0
    backend.set("mask", mask)
    for c in columns:
        arr = np.zeros(shape, dtype=dtype)
        arr[rows, cols] = cells[c].astype(float).values
        backend.set(c, arr)
    return backend, rows, cols


def _finish(allocation, rec, years) -> Run:
    return Run(
        table=_table(rec, years),
        iterations=list(allocation.iterations_per_step),
        max_error=list(getattr(allocation, "max_error_per_step", []) or []) or None,
    )


# ── csAC labs (continuous, 2008-2014): lab01, lab03, lab06 ───────────────────────────────────

CSAC_LUS = ["f", "d", "outros"]
CSAC_YEARS = list(range(2008, 2015))
CSAC_DEMAND = [
    [137878.1691, 19982.62882, 6489.202049], [137622.2199, 20238.57805, 6489.202049],
    [137366.2707, 20494.52729, 6489.202049], [137110.3214, 20750.47652, 6489.202049],
    [136824.6853, 21036.11265, 6489.202049], [136539.0492, 21321.74879, 6489.202049],
    [136253.4130, 21607.38493, 6489.202049],
]
LAB01_DRIVERS = ["assentamen", "uc_us", "uc_pi", "ti", "dist_riobr", "fertilidad", "rodovias"]
_ALLOC_FLAGS = [(-1, 0, 1, 0, 1), (-1, 0, 1, 0, 1), (1, 0, 1, 0, 1)]  # static, minValue, maxValue, minChange, maxChange


def lab01(cell_correction: bool, max_difference: float = 5000.0) -> Run:
    """PreComputedValues + CLinearRegression + CClueLike (maxDifference 5000 in the lab script)."""
    cells = gpd.read_file(ref.layer("csAC"))
    backend, rows, cols = _grid(cells, CSAC_LUS + LAB01_DRIVERS)
    env = Environment(end_time=len(CSAC_YEARS) - 1)
    demand = DemandPreComputedValues(annual_demand=CSAC_DEMAND, land_use_types=CSAC_LUS)
    potential = PotentialLinearRegression(
        backend=backend, demand=demand, land_use_types=CSAC_LUS, land_use_no_data="outros",
        potential_data=[[
            RegressionSpec(const=0.7392, betas={
                "assentamen": -0.2193, "uc_us": 0.1754, "uc_pi": 0.09708, "ti": 0.1207,
                "dist_riobr": 0.0000002388, "fertilidad": -0.1313}),
            RegressionSpec(const=0.267, betas={
                "rodovias": -0.0000009922, "assentamen": 0.2294, "uc_us": -0.09867,
                "dist_riobr": -0.0000003216, "fertilidad": 0.1281}),
            RegressionSpec(const=0.0),
        ]],
    )
    allocation = AllocationClueLike(
        backend=backend, demand=demand, potential=potential, land_use_types=CSAC_LUS,
        static={"f": -1, "d": -1, "outros": 1}, complementar_lu="f", cell_area=25.0,
        allocation_data=[AllocationSpec(static=s, min_value=a, max_value=b, min_change=c, max_change=d)
                         for s, a, b, c, d in _ALLOC_FLAGS],
        max_difference=max_difference, cell_correction=cell_correction,
        land_use_no_data="outros",   # landUseNoData of lab01.lua (model level, so the allocation sees it too)
    )
    rec = _Recorder(backend=backend, rows=rows, cols=cols, land_use_types=CSAC_LUS)
    env.run()
    return _finish(allocation, rec, CSAC_YEARS)


LAB01_DECLARED = [
    *[v for row in CSAC_DEMAND for v in row],
    0.7392, -0.2193, 0.1754, 0.09708, 0.1207, 0.0000002388, -0.1313,
    0.267, -0.0000009922, 0.2294, -0.09867, -0.0000003216, 0.1281, 25.0,
]
LAB01_MAX_DIFFERENCE = 5000.0   # in lab01.lua; a variant overrides it (MD=) and says so in its manifest

# lab09: csAC with PotentialCSampleBased (a cell is in a class's sample when its share is >= 75%) and
# CClueLike (maxDifference 5000, maxIteration 10000, initialElasticity 0.01; f and d static 0, i.e. free,
# not -1 as in lab01 -- the two differ only when an elasticity falls below its minimum).
LAB09_DRIVERS = ["assentamen", "rodovias", "dist_riobr", "rios_todos", "uc_us", "ti", "ap", "uc_pi", "fertilidad"]
LAB09_SPECS = [SampleBasedSpec(cell_use_percentage=75, attributes_perc=list(LAB09_DRIVERS)),
               SampleBasedSpec(cell_use_percentage=75, attributes_perc=list(LAB09_DRIVERS)),
               SampleBasedSpec(cell_use_percentage=75)]
LAB09_DECLARED = [*[v for row in CSAC_DEMAND for v in row], 25.0, 75.0, 5000.0, 10000.0, 0.01, 0.001, 1.5]


def lab09() -> Run:
    cells = gpd.read_file(ref.layer("csAC"))
    backend, rows, cols = _grid(cells, CSAC_LUS + LAB09_DRIVERS)
    env = Environment(end_time=len(CSAC_YEARS) - 1)
    demand = DemandPreComputedValues(annual_demand=CSAC_DEMAND, land_use_types=CSAC_LUS)
    potential = PotentialCSampleBased(backend=backend, potential_data=[copy.deepcopy(LAB09_SPECS)],
                                      land_use_types=CSAC_LUS)
    allocation = AllocationClueLike(
        backend=backend, demand=demand, potential=potential, land_use_types=CSAC_LUS,
        static={"f": 0, "d": 0, "outros": 1}, complementar_lu="f", cell_area=25.0,
        allocation_data=[AllocationSpec(static=st, min_value=0, max_value=1, min_change=0, max_change=1)
                         for st in (0, 0, 1)],
        max_difference=5000.0, max_iteration=10000, initial_elasticity=0.01, min_elasticity=0.001,
        max_elasticity=1.5, cell_correction=False,
        land_use_no_data="outros",   # never absorbs a cell's excess (lab09 is the first lab that reaches it)
    )
    rec = _Recorder(backend=backend, rows=rows, cols=cols, land_use_types=CSAC_LUS)
    env.run()
    return _finish(allocation, rec, CSAC_YEARS)


LAB03_SPECS = [
    SpatialLagRegressionSpec(const=0.05266679, ro=0.9124615,
                             betas={"uc_us": 0.03789872, "uc_pi": 0.04141921, "ti": 0.04455667}),
    SpatialLagRegressionSpec(const=0.01431553, ro=0.9019253,
                             betas={"assentamen": 0.0443537, "uc_us": -0.01454847,
                                    "fertilidad": 0.01701601, "dist_riobr": -0.00000002262071}),
    SpatialLagRegressionSpec(const=0, ro=0, betas={}),
]
LAB03_DECLARED = [
    *[v for row in CSAC_DEMAND for v in row],
    0.05266679, 0.9124615, 0.03789872, 0.04141921, 0.04455667,
    0.01431553, 0.9019253, 0.0443537, -0.01454847, 0.01701601, -0.00000002262071,
    1643.0, 1000.0, 0.1, 0.001, 1.5, 25.0,
]


def _spatial_lag(updates: dict[int, str], *, saturation: bool, years: list[int], demand_rows: list[list[float]] | None = None,
                 max_difference: float, demand_layers: list[str] | None = None, demand_factory=None,
                 specs=None, make_potential=None) -> Run:
    """PreComputedValues + CSpatialLagRegression + CClueLikeSaturation (saturation=True: lab03, lab06)
    or CClueLike (lab02, lab07). `updates` maps a year to the layer whose columns replace the
    drivers from that year (LuccME's updateYears)."""
    cells = gpd.read_file(ref.layer("csAC"))
    rows, cols = cells["row"].astype(int).values, cells["col"].astype(int).values
    specs = LAB03_SPECS if specs is None else specs
    drivers_used = sorted({d for s in specs for d in s.betas}
                          | {d for s in specs if getattr(s, "roads_model", None)
                             for d in [*s.roads_model.betas, *s.roads_model.attrs]})
    # float64: the saturation/spatial-lag labs are compared at 1e-9 (the goldens keep 12 decimals)
    backend, rows, cols = _grid(cells, CSAC_LUS + drivers_used + (demand_layers or []), dtype=np.float64)
    new_layers = {y: gpd.read_file(ref.layer(name)) for y, name in updates.items()}

    class Updates(Model):
        """LuccME's updateYears: this year's drivers, before demand and potential. LuccME copies
        the columns of the <layer>_<year> file into the cells *by position* (forEachCellPair)."""

        def execute(self):
            year = years[0] + int(self.env.now())
            current = cells.copy()
            for upd_year in sorted(new_layers):
                if year >= upd_year:
                    for col in new_layers[upd_year].columns:
                        if col in current.columns and col not in ("geometry", "object_id0"):
                            current[col] = new_layers[upd_year][col].values
            for name in drivers_used:
                arr = np.zeros(backend.shape, dtype=np.float64)
                arr[rows, cols] = current[name].astype(float).values
                backend.set(name, arr)

    # cells are visited in the layer's (file) order, as TerraME does
    order = np.zeros(backend.shape)
    order[rows, cols] = np.arange(len(cells), dtype=np.float64)
    backend.set("order", order)

    env = Environment(end_time=len(years) - 1)
    Updates()
    if demand_factory is not None:
        demand = demand_factory(backend)   # lab04/lab05: the demand is read from the layers themselves
    else:
        demand = DemandPreComputedValues(annual_demand=demand_rows, land_use_types=CSAC_LUS)
    potential = make_potential(backend, demand) if make_potential else PotentialSpatialLagRegression(
        backend=backend, potential_data=[copy.deepcopy(specs)], demand=demand,  # deepcopy: the component writes the adapted const back
        land_use_types=CSAC_LUS, land_use_no_data="outros",
    )
    if saturation:
        allocation = AllocationClueLikeSaturation(
            backend=backend, demand=demand, potential=potential, land_use_types=CSAC_LUS,
            allocation_data=[[SaturationAllocationSpec(static=s, min_value=a, max_value=b, min_change=c, max_change=d)
                              for s, a, b, c, d in _ALLOC_FLAGS]],
            complementar_lu="f", cell_area=25, land_use_no_data="outros", attr_protection="uc_pi",
            max_difference=max_difference, max_iteration=1000, initial_elasticity=0.1, min_elasticity=0.001,
            max_elasticity=1.5, order_attr="order",
        )
    else:
        # as lab01: TerraME never runs correctCellChange, so it is switched off to reproduce it
        allocation = AllocationClueLike(
            backend=backend, demand=demand, potential=potential, land_use_types=CSAC_LUS,
            static={"f": -1, "d": -1, "outros": 1}, complementar_lu="f", cell_area=25.0,
            allocation_data=[AllocationSpec(static=s, min_value=a, max_value=b, min_change=c, max_change=d)
                             for s, a, b, c, d in _ALLOC_FLAGS],
            max_difference=max_difference, cell_correction=False,
            land_use_no_data="outros",   # landUseNoData of lab02-07.lua
        )
    rec = _Recorder(backend=backend, rows=rows, cols=cols, land_use_types=CSAC_LUS)
    env.run()
    return _finish(allocation, rec, years)


# lab02 / lab07: the spatial-lag potential of lab03 with the plain CClueLike allocation.
# lab07 runs to 2025 (demand to 2025), updates the drivers in 2009 and, with its scenario, in 2020.
LAB07_YEARS = list(range(2008, 2026))
LAB07_DEMAND = CSAC_DEMAND[:-1] + [
    [136253.413, 21607.38493, 6489.202049], [135973.413, 21887.38493, 6489.202049],
    [135693.413, 22167.38493, 6489.202049], [135413.413, 22447.38493, 6489.202049],
    [135133.413, 22727.38493, 6489.202049], [134853.413, 23007.38493, 6489.202049],
    [134573.413, 23287.38493, 6489.202049], [134293.413, 23567.38493, 6489.202049],
    [133993.413, 23867.38493, 6489.202049], [133693.413, 24167.38493, 6489.202049],
    [133393.413, 24467.38493, 6489.202049], [133093.413, 24767.38493, 6489.202049],
]
_SPEC_NUMBERS = [
    0.05266679, 0.9124615, 0.03789872, 0.04141921, 0.04455667,
    0.01431553, 0.9019253, 0.0443537, -0.01454847, 0.01701601, -0.00000002262071,
]
_ALLOC_COMMON = [1000.0, 0.1, 0.001, 1.5, 25.0]   # maxIteration, elasticities, cell area
LAB02_DECLARED = [*[v for row in CSAC_DEMAND for v in row], *_SPEC_NUMBERS, 1643.0, *_ALLOC_COMMON]

# lab08: lab02 with PotentialCSpatialLagLinearRegressionMix -- a rodovias term in d's regression and, for
# f and d, a roadsModel that switches a cell to another regression for 3 years when rodovias drops by
# more than 1.5. lab08 has no updateYears, so rodovias never changes and the roads model never switches
# (the disslucc tests exercise it); the golden checks the rest, rodovias term included.
LAB08_SPECS = [
    SpatialLagMixSpec(const=0.05266679, ro=0.9124615,
                      betas={"uc_us": 0.03789872, "uc_pi": 0.04141921, "ti": 0.04455667},
                      roads_model=RoadsModelSpec(attrs=["rodovias"], const=0.7392, change=-1.5,
                                                 betas={"assentamen": -0.2193, "uc_us": 0.1754, "uc_pi": 0.09708,
                                                        "ti": 0.1207, "dist_riobr": 0.0000002388,
                                                        "fertilidad": -0.1313})),
    SpatialLagMixSpec(const=0.01431553, ro=0.9019253,
                      betas={"rodovias": -0.00000004454423, "assentamen": 0.0443537, "uc_us": -0.01454847,
                             "dist_riobr": -0.00000002262071, "fertilidad": 0.01701601},
                      roads_model=RoadsModelSpec(attrs=["rodovias"], const=0.267, change=-1.5,
                                                 betas={"rodovias": -0.0000009922, "assentamen": 0.2294,
                                                        "uc_us": -0.09867, "dist_riobr": -0.0000003216,
                                                        "fertilidad": 0.1281})),
    SpatialLagMixSpec(const=0, ro=0, betas={}, roads_model=RoadsModelSpec(attrs=["rodovias"], const=0, change=0)),
]
LAB08_DECLARED = [*LAB02_DECLARED, -0.00000004454423, 0.7392, -1.5, -0.2193, 0.1754, 0.09708, 0.1207,
                  0.0000002388, -0.1313, 0.267, -0.0000009922, 0.2294, -0.09867, -0.0000003216, 0.1281]


def lab08() -> Run:
    return _spatial_lag({}, saturation=False, years=CSAC_YEARS, demand_rows=CSAC_DEMAND, max_difference=1643.0,
                        specs=LAB08_SPECS,
                        make_potential=lambda b, d: PotentialCSpatialLagLinearRegressionMix(
                            backend=b, potential_data=[copy.deepcopy(LAB08_SPECS)], demand=d,
                            land_use_types=CSAC_LUS, land_use_no_data="outros", start_year=CSAC_YEARS[0]))
LAB07_DECLARED = [*[v for row in LAB07_DEMAND for v in row], *_SPEC_NUMBERS, 2000.0, *_ALLOC_COMMON]


# lab04 / lab05: lab02 with the demand computed from the layers (DemandComputeTwoDates / ThreeDates)
# instead of a table: the start-year areas are the f/d/outros columns, the later ones f2011, f2014, ...
def _csac_two_dates(backend):
    return DemandComputeTwoDates(
        backend=backend, land_use_types=CSAC_LUS, final_land_use_types=["f2014", "d2014", "outros"],
        start_year=2008, end_year=2014, final_year=2014, cell_area=25.0)


def _csac_three_dates(backend):
    return DemandComputeThreeDates(
        backend=backend, land_use_types=CSAC_LUS,
        middle_land_use_types=["f2011", "d2011", "outros"], final_land_use_types=["f2014", "d2014", "outros"],
        start_year=2008, end_year=2014, middle_year=2011, final_year=2014, cell_area=25.0)


LAB04_DECLARED = [*_SPEC_NUMBERS, 1643.0, *_ALLOC_COMMON, 2014.0]
LAB05_DECLARED = [*_SPEC_NUMBERS, 1643.0, *_ALLOC_COMMON, 2011.0, 2014.0]


# ── cs_moju lab (discrete, 1999-2004): lab15 ─────────────────────────────────────────────────

MOJU_LUS = ["f", "d", "o"]
MOJU_YEARS = list(range(1999, 2005))
MOJU_DEMAND = [[5706, 205, 3], [5658, 253, 3], [5611, 300, 3], [5563, 348, 3], [5516, 395, 3], [5468, 443, 3]]
MOJU_DRIVERS = ["media_decl", "dist_area_", "dist_br", "dist_curua", "dist_rios_", "dist_estra"]
MOJU_SPECS = [
    LogisticRegressionSpec(const=-2.34187976925989, elasticity=0.0, betas={
        "media_decl": -0.0272710076327129, "dist_area_": 4.30977432375496, "dist_br": 3.10319957497883,
        "dist_curua": 0.445414024051873, "dist_rios_": 47.3556329553235, "dist_estra": 38.4966894254506}),
    LogisticRegressionSpec(const=-0.100351497277102, elasticity=0.6, betas={
        "media_decl": 0.0581358851690861, "dist_area_": -0.974998890251365, "dist_br": -2.51650696123426,
        "dist_curua": -1.26742746441679, "dist_rios_": -40.3646901047482, "dist_estra": -23.0841140199094}),
    LogisticRegressionSpec(const=0.01, elasticity=0.5, betas={}),
]
LAB15_DECLARED = [
    *[float(v) for row in MOJU_DEMAND for v in row],
    -2.34187976925989, -0.0272710076327129, 4.30977432375496, 3.10319957497883, 0.445414024051873,
    47.3556329553235, 38.4966894254506, -0.100351497277102, 0.0581358851690861, -0.974998890251365,
    -2.51650696123426, -1.26742746441679, -40.3646901047482, -23.0841140199094, 0.6, 0.5, 0.01,
    1000.0, 0.0001, 1.0,
]
LAB15_MAX_DIFFERENCE = 300.0


def _moju(max_difference: float, make_demand=None, extra: list[str] | None = None, make_allocation=None,
          make_potential=None) -> Run:
    """DLogisticRegression + an allocation over cs_moju; `make_demand(backend)` builds the demand
    (a table for lab15, the layers themselves for lab16 and lab17), `make_potential(backend)` the potential
    (DLogisticRegression by default) and `make_allocation(backend, demand)` the allocation (DClueSLike by
    default; DSimpleOrdering for lab11, lab12 and lab13)."""
    cells = gpd.read_file(ref.layer("cs_moju"))
    backend, rows, cols = _grid(cells, MOJU_LUS + MOJU_DRIVERS + (extra or []))
    env = Environment(end_time=len(MOJU_YEARS) - 1)
    demand = make_demand(backend) if make_demand else DemandPreComputedValues(annual_demand=MOJU_DEMAND, land_use_types=MOJU_LUS)
    if make_potential:
        make_potential(backend)
    else:
        PotentialDLogisticRegression(backend=backend, potential_data=[copy.deepcopy(MOJU_SPECS)], land_use_types=MOJU_LUS)
    allocation = make_allocation(backend, demand) if make_allocation else AllocationDClueSLike(
        backend=backend, demand=demand, land_use_types=MOJU_LUS,
        transition_matrix=[[[1, 1, 0], [0, 1, 0], [0, 0, 1]]],  # irreversible deforestation
        cell_area=1.0, max_difference=max_difference, max_iteration=1000, factor_iteration=0.0001,
    )
    rec = _Recorder(backend=backend, rows=rows, cols=cols, land_use_types=MOJU_LUS)
    env.run()
    return _finish(allocation, rec, MOJU_YEARS)


def lab15(max_difference: float = 300.0) -> Run:
    """PreComputedValues + DLogisticRegression + DClueSLike (maxDifference 300 in the lab script)."""
    return _moju(max_difference)


# lab16 / lab17: lab15 with the demand computed from the layers (f04/d04 in 2004, f07/d07 in 2007)
def _moju_two_dates(backend):
    """lab16's (and lab19's, lab20's) demand: interpolated from the 1999 classes to the 2004 layers."""
    return DemandComputeTwoDates(
        backend=backend, land_use_types=MOJU_LUS, final_land_use_types=["f04", "d04", "o"],
        start_year=1999, end_year=2004, final_year=2004, cell_area=1.0)


def lab16() -> Run:
    return _moju(LAB15_MAX_DIFFERENCE, extra=["f04", "d04"], make_demand=_moju_two_dates)


def lab17() -> Run:
    return _moju(LAB15_MAX_DIFFERENCE, extra=["f04", "d04", "f07", "d07"], make_demand=lambda b: DemandComputeThreeDates(
        backend=b, land_use_types=MOJU_LUS,
        middle_land_use_types=["f04", "d04", "o"], final_land_use_types=["f07", "d07", "o"],
        start_year=1999, end_year=2004, middle_year=2004, final_year=2007, cell_area=1.0))


# lab13: lab15's demand and potential with AllocationDSimpleOrdering (no convergence loop;
# maxDifference only checks the result) and landUseNoData = "o".
LAB13_MAX_DIFFERENCE = 106.0


def lab13() -> Run:
    return _moju(LAB13_MAX_DIFFERENCE, make_allocation=lambda b, d: AllocationDSimpleOrdering(
        backend=b, demand=d, land_use_types=MOJU_LUS, land_use_no_data="o",
        cell_area=1.0, max_difference=LAB13_MAX_DIFFERENCE))


# lab10: lab13 with PotentialDNeighSimpleRule (the share of Moore neighbours in the class). The shares
# tie a lot; AllocationDSimpleOrdering breaks ties as TerraME does (Lua 5.3's table.sort on the cells in
# cs.cells order), so the allocation is compared cell by cell like the other labs.
def lab10() -> Run:
    return _moju(LAB13_MAX_DIFFERENCE,
                 make_potential=lambda b: PotentialDNeighSimpleRule(backend=b, land_use_types=MOJU_LUS),
                 make_allocation=lambda b, d: AllocationDSimpleOrdering(
                     backend=b, demand=d, land_use_types=MOJU_LUS, land_use_no_data="o",
                     cell_area=1.0, max_difference=LAB13_MAX_DIFFERENCE))


# lab11: lab13 with PotentialDInverseDistanceRule (const * beta / distance, capped at 1).
LAB11_SPECS = [
    InverseDistanceRuleSpec(const=0.01, betas={"dist_estra": -0.3, "dist_br": -0.3}),
    InverseDistanceRuleSpec(const=0.01, betas={"dist_estra": 0.3, "dist_br": 0.3}),
    InverseDistanceRuleSpec(const=0.01, betas={}),
]
LAB11_DECLARED = [*[float(v) for row in MOJU_DEMAND for v in row], 0.01, -0.3, 0.3, 1.0, LAB13_MAX_DIFFERENCE]


def lab11() -> Run:
    return _moju(LAB13_MAX_DIFFERENCE,
                 make_potential=lambda b: PotentialDInverseDistanceRule(
                     backend=b, potential_data=[copy.deepcopy(LAB11_SPECS)], land_use_types=MOJU_LUS),
                 make_allocation=lambda b, d: AllocationDSimpleOrdering(
                     backend=b, demand=d, land_use_types=MOJU_LUS, land_use_no_data="o",
                     cell_area=1.0, max_difference=LAB13_MAX_DIFFERENCE))


# lab12: lab11's rule plus the share of Moore neighbours in the class (same parameters as lab11).
def lab12() -> Run:
    return _moju(LAB13_MAX_DIFFERENCE,
                 make_potential=lambda b: PotentialDNeighInverseDistanceRule(
                     backend=b, potential_data=[copy.deepcopy(LAB11_SPECS)], land_use_types=MOJU_LUS),
                 make_allocation=lambda b, d: AllocationDSimpleOrdering(
                     backend=b, demand=d, land_use_types=MOJU_LUS, land_use_no_data="o",
                     cell_area=1.0, max_difference=LAB13_MAX_DIFFERENCE))


# lab14: lab15's betas with const 0.01 and elasticity 0.5 for every class, and neighbour attraction
# (percNeighborsUse 0.5) -- PotentialDLogisticRegressionNeighAttract; DClueSLike with maxDifference 500.
LAB14_SPECS = [NeighAttractSpec(const=0.01, elasticity=0.5, perc_neighbors_use=0.5, betas=dict(spec.betas))
               for spec in MOJU_SPECS]
LAB14_MAX_DIFFERENCE = 500.0
LAB14_DECLARED = [*[float(v) for row in MOJU_DEMAND for v in row],
                  *[b for spec in MOJU_SPECS for b in spec.betas.values()],
                  0.01, 0.5, 1000.0, 0.0001, 1.0, LAB14_MAX_DIFFERENCE]


def lab14() -> Run:
    return _moju(LAB14_MAX_DIFFERENCE,
                 make_potential=lambda b: PotentialDLogisticRegressionNeighAttract(
                     backend=b, potential_data=[copy.deepcopy(LAB14_SPECS)], land_use_types=MOJU_LUS))


# lab20: lab16 (demand from the 2004 layers) with neighbour attraction/repulsion (percNeighborsUse 0.5,
# affinity matrix: same class attracts, f and d repel) -- PotentialDLogisticRegressionNeighAttractRepulsion,
# which writes tau_<lu> for DClueSLike.
LAB20_SPECS = [NeighAttractSpec(const=spec.const, elasticity=spec.elasticity, perc_neighbors_use=0.5,
                                betas=dict(spec.betas)) for spec in MOJU_SPECS]
LAB20_AFFINITY = [[[1, -1, 0], [-1, 1, 0], [0, 0, 0]]]


def lab20() -> Run:
    return _moju(LAB15_MAX_DIFFERENCE, extra=["f04", "d04"], make_demand=_moju_two_dates,
                 make_potential=lambda b: PotentialDLogisticRegressionNeighAttractRepulsion(
                     backend=b, potential_data=[copy.deepcopy(LAB20_SPECS)], land_use_types=MOJU_LUS,
                     affinity_matrix=copy.deepcopy(LAB20_AFFINITY)))


# lab18: lab15's demand with PotentialDSampleBased (each cell scored against the cells currently in the
# class, over continuous drivers) and DClueSLike (factorIteration 0.00001, maxDifference 5000; d may go
# back to f).
LAB18_SPECS = [
    SampleBasedSpec(attributes_perc=["media_decl", "dist_area_", "dist_br", "dist_curua", "dist_rios_", "dist_estra"]),
    SampleBasedSpec(attributes_perc=["media_decl", "dist_area_", "dist_curua"]),
    SampleBasedSpec(),
]
LAB18_MAX_DIFFERENCE = 5000.0
LAB18_DECLARED = [*[float(v) for row in MOJU_DEMAND for v in row], 100.0, 1000.0, 0.00001, 1.0,
                  LAB18_MAX_DIFFERENCE]


def lab18() -> Run:
    return _moju(LAB18_MAX_DIFFERENCE,
                 make_potential=lambda b: PotentialDSampleBased(
                     backend=b, potential_data=[copy.deepcopy(LAB18_SPECS)], land_use_types=MOJU_LUS),
                 make_allocation=lambda b, d: AllocationDClueSLike(
                     backend=b, demand=d, land_use_types=MOJU_LUS, transition_matrix=copy.deepcopy(LAB21_TRANSITIONS),
                     cell_area=1.0, max_difference=LAB18_MAX_DIFFERENCE, max_iteration=1000, factor_iteration=0.00001))


# lab19: lab20 with AllocationDClueSNeighOrdering (lab20's transitions and maxDifference 300). The
# allocation reads the tau_<lu> lab20's potential writes, in the convergence loop and in the ordering
# block.
def lab19() -> Run:
    return _moju(LAB15_MAX_DIFFERENCE, extra=["f04", "d04"], make_demand=_moju_two_dates,
                 make_potential=lambda b: PotentialDLogisticRegressionNeighAttractRepulsion(
                     backend=b, potential_data=[copy.deepcopy(LAB20_SPECS)], land_use_types=MOJU_LUS,
                     affinity_matrix=copy.deepcopy(LAB20_AFFINITY)),
                 make_allocation=lambda b, d: AllocationDClueSNeighOrdering(
                     backend=b, demand=d, land_use_types=MOJU_LUS,
                     transition_matrix=[[[1, 1, 0], [0, 1, 0], [0, 0, 1]]],  # irreversible deforestation
                     cell_area=1.0, max_difference=LAB15_MAX_DIFFERENCE, max_iteration=1000, factor_iteration=0.0001))


# lab21: lab15's potential with AllocationDClueSNeighOrdering, maxDifference 500, and transitions
# that let d go back to f. The allocation equals DClueSLike's; <lu>_out carries the ordering block.
LAB21_MAX_DIFFERENCE = 500.0
LAB21_TRANSITIONS = [[[1, 1, 0], [1, 1, 0], [0, 0, 1]]]
LAB21_DECLARED = [*LAB15_DECLARED, LAB21_MAX_DIFFERENCE]


def lab21() -> Run:
    return _moju(LAB21_MAX_DIFFERENCE, make_allocation=lambda b, d: AllocationDClueSNeighOrdering(
        backend=b, demand=d, land_use_types=MOJU_LUS, transition_matrix=copy.deepcopy(LAB21_TRANSITIONS),
        cell_area=1.0, max_difference=LAB21_MAX_DIFFERENCE, max_iteration=1000, factor_iteration=0.0001))


_MOJU_NO_DEMAND = LAB15_DECLARED[len(MOJU_DEMAND) * 3:]   # betas, elasticities and allocation constants
LAB16_DECLARED = [*_MOJU_NO_DEMAND, LAB15_MAX_DIFFERENCE, 2004.0]
LAB17_DECLARED = [*_MOJU_NO_DEMAND, LAB15_MAX_DIFFERENCE, 2004.0, 2007.0]


SCENARIOS: dict[str, Scenario] = {
    # `cell_correction=False` is TerraME's behaviour (its correctCellChange never runs, a typo)
    "lab01": Scenario("lab01", lambda: lab01(cell_correction=False), LAB01_DECLARED + [LAB01_MAX_DIFFERENCE]),
    "lab01/cell_correction": Scenario("lab01", lambda: lab01(cell_correction=True), LAB01_DECLARED + [LAB01_MAX_DIFFERENCE]),
    # variants: same lab script, `maxDifference` overridden (make run-labs-per-year LAB=01 MD=1643)
    "lab01_md1643": Scenario("lab01", lambda: lab01(cell_correction=False, max_difference=1643.0), LAB01_DECLARED,
                             golden="lab01_md1643", max_difference=1643.0),
    "lab02": Scenario("lab02", lambda: _spatial_lag({}, saturation=False, years=CSAC_YEARS, demand_rows=CSAC_DEMAND,
                                                    max_difference=1643.0), LAB02_DECLARED),
    "lab03": Scenario("lab03", lambda: _spatial_lag({}, saturation=True, years=CSAC_YEARS, demand_rows=CSAC_DEMAND,
                                                    max_difference=1643), LAB03_DECLARED),
    "lab06": Scenario("lab06", lambda: _spatial_lag({2009: "csAC_2009"}, saturation=True, years=CSAC_YEARS,
                                                    demand_rows=CSAC_DEMAND, max_difference=1643), LAB03_DECLARED),
    "lab07": Scenario("lab07", lambda: _spatial_lag({2009: "csAC_2009", 2020: "csAC_cenarioA_2020"}, saturation=False,
                                                    years=LAB07_YEARS, demand_rows=LAB07_DEMAND, max_difference=2000.0),
                      LAB07_DECLARED),
    # disslucc's default (cell_correction=True) against the same golden: where the 0.0036 MAE of
    # docs/validation.md comes from. Reported only: TerraME never runs correctCellChange.
    "lab01_md1643/cell_correction": Scenario("lab01", lambda: lab01(cell_correction=True, max_difference=1643.0), LAB01_DECLARED,
                                             golden="lab01_md1643", max_difference=1643.0),
    "lab04": Scenario("lab04", lambda: _spatial_lag({}, saturation=False, years=CSAC_YEARS, max_difference=1643.0,
                                                    demand_layers=["f2014", "d2014"], demand_factory=_csac_two_dates), LAB04_DECLARED),
    "lab05": Scenario("lab05", lambda: _spatial_lag({}, saturation=False, years=CSAC_YEARS, max_difference=1643.0,
                                                    demand_layers=["f2011", "d2011", "f2014", "d2014"],
                                                    demand_factory=_csac_three_dates), LAB05_DECLARED),
    "lab08": Scenario("lab08", lab08, LAB08_DECLARED),
    "lab09": Scenario("lab09", lab09, LAB09_DECLARED),
    "lab10": Scenario("lab10", lab10, [*[float(v) for row in MOJU_DEMAND for v in row], 1.0, LAB13_MAX_DIFFERENCE]),
    "lab11": Scenario("lab11", lab11, LAB11_DECLARED),
    "lab12": Scenario("lab12", lab12, LAB11_DECLARED),
    "lab13": Scenario("lab13", lab13, LAB15_DECLARED[:-3] + [LAB13_MAX_DIFFERENCE]),
    "lab14": Scenario("lab14", lab14, LAB14_DECLARED),
    "lab15": Scenario("lab15", lab15, LAB15_DECLARED + [LAB15_MAX_DIFFERENCE]),
    "lab18": Scenario("lab18", lab18, LAB18_DECLARED),
    "lab19": Scenario("lab19", lab19, LAB16_DECLARED),   # lab20's values
    "lab20": Scenario("lab20", lab20, LAB16_DECLARED),   # lab16's values; percNeighborsUse is 0.5
    "lab21": Scenario("lab21", lab21, LAB21_DECLARED),
    "lab16": Scenario("lab16", lab16, LAB16_DECLARED),
    "lab17": Scenario("lab17", lab17, LAB17_DECLARED),
    "lab15_md10": Scenario("lab15", lambda: lab15(max_difference=10.0), LAB15_DECLARED,
                           golden="lab15_md10", max_difference=10.0),
}
