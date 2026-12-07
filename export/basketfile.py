"""assoc-basket v1: the standard basket and pair file for ASSOC.

One row per leg. Basket-level fields repeat on every row, so a single file is
self-contained and a CSV export has the same columns as the Parquet file.

Deliberately absent: quantity, notional, price, stop, route, order type and TIF.
Sizing and execution belong to the trading system that reads the file, never to this
file or its converters. Nothing here places, stages or sizes an order.
"""

from __future__ import annotations

import csv
import datetime as dt
import math
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

SCHEMA_VERSION = "1.0"
LIST_SEP = "|"  # list columns in CSV

TS = pa.timestamp("us", tz="UTC")

BASKET_FIELDS = [
    pa.field("schema_version", pa.string(), nullable=False),
    pa.field("basket_id", pa.string(), nullable=False),
    pa.field("basket_version", pa.int32(), nullable=False),
    pa.field("as_of", pa.date32(), nullable=False),
    pa.field("generated_at", TS, nullable=False),
    pa.field("source_run_id", pa.string()),
    pa.field("anchor_id", pa.string()),
    pa.field("anchor_symbol", pa.string()),
    pa.field("basket_type", pa.string(), nullable=False),
    pa.field("status", pa.string(), nullable=False),
    pa.field("weighting", pa.string(), nullable=False),
    pa.field("thesis", pa.string()),
    pa.field("catalyst", pa.string()),
    pa.field("invalidation", pa.string()),
    pa.field("pair_id", pa.string()),
]

LEG_FIELDS = [
    pa.field("leg_no", pa.int16(), nullable=False),
    pa.field("role", pa.string(), nullable=False),
    pa.field("optional", pa.bool_(), nullable=False),
    pa.field("symbol", pa.string(), nullable=False),
    pa.field("entity_id", pa.string()),
    pa.field("mic", pa.string(), nullable=False),
    pa.field("sec_type", pa.string(), nullable=False),
    pa.field("currency", pa.string(), nullable=False),
    pa.field("side", pa.string(), nullable=False),
    pa.field("weight", pa.float64()),
    pa.field("hedge_ratio", pa.float64()),
    pa.field("hop", pa.int8()),
    pa.field("path_score", pa.float64()),
    pa.field("edge_ids", pa.list_(pa.string())),
    pa.field("rel_types", pa.list_(pa.string())),
    pa.field("best_tier", pa.string()),
    pa.field("dependent_party", pa.string()),
    pa.field("exposure_pct", pa.float64()),
]

PAIR_TEST_FIELDS = [
    pa.field("test_result", pa.string()),
    pa.field("test_run_id", pa.string()),
    pa.field("window_start", pa.date32()),
    pa.field("window_end", pa.date32()),
    pa.field("n_obs", pa.int32()),
    pa.field("alpha", pa.float64()),
    pa.field("beta", pa.float64()),
    pa.field("eg_pvalue", pa.float64()),
    pa.field("johansen_pass", pa.bool_()),
    pa.field("half_life", pa.float64()),
    pa.field("zscore", pa.float64()),
    pa.field("thresholds_version", pa.string()),
]

SCHEMA = pa.schema(
    BASKET_FIELDS + LEG_FIELDS + PAIR_TEST_FIELDS, metadata={b"assoc_basket_schema": SCHEMA_VERSION.encode()}
)
COLUMNS = [f.name for f in SCHEMA]
BASKET_COLS = [f.name for f in BASKET_FIELDS]

# Vocabularies (assoc-ontology vocab.py, plus spec v0.3 draft section 14 for pairs)
BASKET_TYPES = {"upstream_suppliers", "capital_providers", "downstream_customers", "ecosystem_ownership", "pair_hedged"}
BASKET_STATUS = {"idea", "research", "validated", "retired"}
PAIR_STATUS = {"candidate", "eligible", "suspended", "retired"}
EXAMPLE_STATUS = {"example"}  # illustrative files only; converters refuse them unless asked
WEIGHTING = {"equal", "exposure_weighted", "inverse_volatility"}
ROLES = {"member", "hedge", "pair_y", "pair_x", "benchmark"}
SIDES = {"long", "short", "either"}
SEC_TYPES = {"STK", "ETF"}
MICS = {"XNAS", "XNYS", "ARCX", "BATS", "XASE"}
TIERS = {"A", "B", "C", "D"}
TEST_RESULTS = {"pass", "fail", "inconclusive", "insufficient_data", "not_tested"}


class BasketFileError(ValueError):
    pass


# ---------------------------------------------------------------- IO


def write(rows: list[dict[str, Any]], path: str | Path) -> Path:
    """Write rows as Parquet (.parquet) or CSV (.csv) after validating them."""
    rows = [_complete(r) for r in rows]
    validate(rows)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".parquet":
        pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), path, compression="zstd")
    elif path.suffix == ".csv":
        with path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=COLUMNS)
            w.writeheader()
            for r in rows:
                w.writerow({k: _to_csv(r[k]) for k in COLUMNS})
    else:
        raise BasketFileError("output must end in .parquet or .csv")
    return path


def read(path: str | Path) -> list[dict[str, Any]]:
    """Read a basket file (Parquet or CSV) and validate it."""
    path = Path(path)
    if path.suffix == ".parquet":
        t = pq.read_table(path)
        missing = set(COLUMNS) - set(t.column_names)
        if missing:
            raise BasketFileError(f"missing columns: {sorted(missing)}")
        rows = t.select(COLUMNS).cast(SCHEMA).to_pylist()
    elif path.suffix == ".csv":
        with path.open(newline="", encoding="utf-8") as fh:
            rd = csv.DictReader(fh)
            if rd.fieldnames != COLUMNS:
                raise BasketFileError("CSV header does not match assoc-basket v1 columns in order")
            rows = [{f.name: _from_csv(r[f.name], f.type) for f in SCHEMA} for r in rd]
    else:
        raise BasketFileError("input must end in .parquet or .csv")
    validate(rows)
    return rows


def _complete(r: dict[str, Any]) -> dict[str, Any]:
    out = {c: r.get(c) for c in COLUMNS}
    out["schema_version"] = out["schema_version"] or SCHEMA_VERSION
    out["optional"] = bool(out["optional"])
    out["currency"] = out["currency"] or "USD"
    for k in ("edge_ids", "rel_types"):
        out[k] = list(out[k] or [])
    return out


def _to_csv(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, list):
        return LIST_SEP.join(v)
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, dt.datetime):
        return v.astimezone(dt.UTC).isoformat().replace("+00:00", "Z")
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, float):
        return repr(v)
    return str(v)


def _from_csv(s: str, t: pa.DataType) -> Any:
    if pa.types.is_list(t):
        return [x for x in s.split(LIST_SEP) if x] if s else []
    if s == "":
        return None
    if pa.types.is_string(t):
        return s
    if pa.types.is_boolean(t):
        if s not in ("true", "false"):
            raise BasketFileError(f"bad boolean {s!r}")
        return s == "true"
    if pa.types.is_integer(t):
        return int(s)
    if pa.types.is_floating(t):
        return float(s)
    if pa.types.is_date(t):
        return dt.date.fromisoformat(s)
    if pa.types.is_timestamp(t):
        return dt.datetime.fromisoformat(s)
    raise BasketFileError(f"unhandled type {t}")


# ---------------------------------------------------------------- validation


def validate(rows: list[dict[str, Any]]) -> None:
    if not rows:
        raise BasketFileError("file has no rows")
    errs: list[str] = []
    groups: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for i, r in enumerate(rows):
        where = f"row {i + 1} ({r.get('basket_id')} leg {r.get('leg_no')})"
        for f in SCHEMA:
            if not f.nullable and r.get(f.name) in (None, ""):
                errs.append(f"{where}: {f.name} is required")
        if r.get("schema_version") != SCHEMA_VERSION:
            errs.append(f"{where}: schema_version must be {SCHEMA_VERSION}")
        _enum(errs, where, r, "basket_type", BASKET_TYPES)
        _enum(errs, where, r, "weighting", WEIGHTING)
        _enum(errs, where, r, "role", ROLES)
        _enum(errs, where, r, "side", SIDES)
        _enum(errs, where, r, "sec_type", SEC_TYPES)
        _enum(errs, where, r, "mic", MICS)
        _enum(errs, where, r, "best_tier", TIERS, nullable=True)
        _enum(errs, where, r, "test_result", TEST_RESULTS, nullable=True)
        statuses = (PAIR_STATUS if r.get("basket_type") == "pair_hedged" else BASKET_STATUS) | EXAMPLE_STATUS
        _enum(errs, where, r, "status", statuses)
        sym = r.get("symbol") or ""
        if sym != sym.upper() or " " in sym or ":" in sym:
            errs.append(f"{where}: symbol must be a bare upper-case ticker (no exchange prefix)")
        for k in ("weight", "hedge_ratio", "exposure_pct", "path_score"):
            v = r.get(k)
            if v is not None and (not isinstance(v, (int, float)) or math.isnan(v) or v < 0):
                errs.append(f"{where}: {k} must be a non-negative number")
        if r.get("weight") is not None and r["weight"] > 1:
            errs.append(f"{where}: weight is a fraction of its side (0-1)")
        if r.get("role") == "member" and r.get("best_tier") not in ("A", "B") and r.get("status") != "example":
            errs.append(
                f"{where}: members need a Tier A/B edge (spec section 8); speculative paths stay out of tradable files"
            )
        groups[(r.get("basket_id"), r.get("basket_version"))].append(r)

    for (bid, ver), legs in groups.items():
        where = f"{bid} v{ver}"
        for c in BASKET_COLS:
            if len({_hashable(l.get(c)) for l in legs}) > 1:
                errs.append(f"{where}: basket field {c} differs between legs")
        nos = [l.get("leg_no") for l in legs]
        if len(nos) != len(set(nos)):
            errs.append(f"{where}: duplicate leg_no")
        syms = [(l.get("symbol"), l.get("role")) for l in legs]
        if len(syms) != len(set(syms)):
            errs.append(f"{where}: a symbol appears twice in one role")
        roles = [l.get("role") for l in legs]
        if legs[0].get("basket_type") == "pair_hedged":
            if roles.count("pair_y") != 1 or roles.count("pair_x") != 1:
                errs.append(f"{where}: a pair needs exactly one pair_y and one pair_x leg")
            if not legs[0].get("pair_id"):
                errs.append(f"{where}: pair_hedged needs pair_id")
            x = next((l for l in legs if l.get("role") == "pair_x"), None)
            if x and x.get("hedge_ratio") is None and legs[0].get("status") == "eligible":
                errs.append(f"{where}: an eligible pair needs hedge_ratio (beta) on its pair_x leg")
        else:
            n = roles.count("member")
            if not 3 <= n <= 8:
                errs.append(f"{where}: baskets need 3-8 members (spec section 9), found {n}")
            if "pair_y" in roles or "pair_x" in roles:
                errs.append(f"{where}: pair roles only belong in pair_hedged baskets")
        for side in ("long", "short"):
            ws = [
                l.get("weight")
                for l in legs
                if l.get("side") == side and l.get("role") in ("member", "pair_y", "pair_x") and not l.get("optional")
            ]
            if ws and all(w is not None for w in ws) and abs(sum(ws) - 1) > 1e-6:
                errs.append(f"{where}: {side} member weights sum to {sum(ws):.6f}, not 1")
            if ws and any(w is None for w in ws) and any(w is not None for w in ws):
                errs.append(f"{where}: {side} member weights are partly set")
    versions: dict[str, set] = defaultdict(set)
    for bid, ver in groups:
        versions[bid].add(ver)
    if errs:
        raise BasketFileError("invalid assoc-basket file:\n  " + "\n  ".join(errs))


def _enum(errs, where, r, k, allowed, nullable=False):
    v = r.get(k)
    if v is None and nullable:
        return
    if v not in allowed:
        errs.append(f"{where}: {k}={v!r} not in {sorted(allowed)}")


def _hashable(v):
    return tuple(v) if isinstance(v, list) else v


# ---------------------------------------------------------------- helpers for converters


def baskets(rows: Iterable[dict[str, Any]], include_examples: bool = False) -> list[list[dict[str, Any]]]:
    """Group rows into baskets (latest version per basket_id), legs ordered by leg_no."""
    latest: dict[str, int] = {}
    rows = list(rows)
    for r in rows:
        latest[r["basket_id"]] = max(latest.get(r["basket_id"], 0), r["basket_version"])
    out: dict[str, list] = defaultdict(list)
    for r in rows:
        if r["basket_version"] == latest[r["basket_id"]]:
            out[r["basket_id"]].append(r)
    result = []
    for legs in out.values():
        if legs[0]["status"] == "example" and not include_examples:
            continue
        result.append(sorted(legs, key=lambda l: l["leg_no"]))
    return sorted(result, key=lambda legs: (legs[0]["as_of"], legs[0]["basket_id"]))


def slug(legs: list[dict[str, Any]]) -> str:
    b = legs[0]
    anchor = b["anchor_symbol"] or (b["pair_id"] or b["basket_id"])
    return f"{anchor}-{b['basket_type']}-{b['as_of'].isoformat()}-v{b['basket_version']}"


def select(legs, roles: set[str], include_optional: bool):
    return [l for l in legs if l["role"] in roles and (include_optional or not l["optional"])]
