#!/usr/bin/env python3
"""Build assoc-basket v1 files from an assoc-ontology data directory.

    python3 from_ontology.py --data ~/src/association-ontology/data \
        --mics mics.csv --hedges hedges.json --as-of 2026-12-07 \
        --out out/baskets-2026-12-07.parquet [--csv]

Reads the append-only `baskets`, `edge_events` and `entities` partitions, takes the
latest row per basket_id, and adds each member's active Tier A/B edges.
Hedge legs come from hedges.json, because the ontology stores hedge_leg as free
text (spec section 9). Listing venues come from mics.csv, because the entities
table has no exchange column yet. Both sidecars are the two open schema gaps.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
from pathlib import Path

import pyarrow.dataset as ds

sys.path.insert(0, str(Path(__file__).resolve().parent))
import basketfile as bf

TIER_ORDER = "ABCD"


def _table(data: Path, name: str) -> list[dict]:
    p = data / name
    if not p.exists():
        return []
    return ds.dataset(p, format="parquet", partitioning="hive").to_table().to_pylist()


def latest_by(rows, key, ts):
    out = {}
    for r in sorted(rows, key=lambda r: r[ts]):
        out[r[key]] = r
    return out


def build(
    data: Path, mics: dict[str, tuple[str, str]], hedges: dict, as_of: dt.date, generated_at: dt.datetime
) -> list[dict]:
    baskets_hist = _table(data, "baskets")
    versions: dict[str, int] = {}
    for b in baskets_hist:
        versions[b["basket_id"]] = versions.get(b["basket_id"], 0) + 1
    baskets = latest_by(baskets_hist, "basket_id", "recorded_at")
    edges = latest_by(_table(data, "edge_events"), "edge_id", "observed_at")
    entities = latest_by(_table(data, "entities"), "entity_id", "recorded_at")
    active = [e for e in edges.values() if e["status"] == "active" and e["best_tier"] in ("A", "B")]

    def ticker(eid):
        ent = entities.get(eid)
        return (ent or {}).get("ticker") or eid.split(":", 1)[-1]

    def venue(sym):
        if sym not in mics:
            raise SystemExit(f"no listing venue for {sym}: add it to mics.csv (symbol,mic,sec_type)")
        return mics[sym]

    rows = []
    for b in baskets.values():
        if b["status"] == "retired":
            continue
        base = {
            "basket_id": b["basket_id"],
            "basket_version": versions[b["basket_id"]],
            "as_of": as_of,
            "generated_at": generated_at,
            "source_run_id": b["run_id"],
            "anchor_id": b["anchor_id"],
            "anchor_symbol": ticker(b["anchor_id"]),
            "basket_type": b["basket_type"],
            "status": b["status"],
            "weighting": b["weighting"],
            "thesis": b["thesis"],
            "catalyst": b["catalyst"],
            "invalidation": b["invalidation"],
            "pair_id": None,
        }
        members = b["members"]
        explicit = [m.get("weight") for m in members]
        if b["weighting"] == "equal" and all(w is None for w in explicit):
            weights = [1 / len(members)] * len(members)
        else:
            weights = explicit  # exposure / inverse-vol weights are computed upstream, never here
        leg_no = 0
        for m, w in zip(members, weights):
            leg_no += 1
            links = [e for e in active if {e["subject_id"], e["object_id"]} == {m["entity_id"], b["anchor_id"]}]
            sym = ticker(m["entity_id"])
            mic, sec = venue(sym)
            tiers = sorted({e["best_tier"] for e in links}, key=TIER_ORDER.index)
            exp = [e["exposure_pct"] for e in links if e["exposure_pct"] is not None]
            deps = {e["dependent_party"] for e in links}
            rows.append(
                {
                    **base,
                    "leg_no": leg_no,
                    "role": "member",
                    "optional": False,
                    "symbol": sym,
                    "entity_id": m["entity_id"],
                    "mic": mic,
                    "sec_type": sec,
                    "side": "long",
                    "weight": w,
                    "hop": m["hop"],
                    "path_score": m["path_score"],
                    "edge_ids": sorted(e["edge_id"] for e in links),
                    "rel_types": sorted({e["rel_type"] for e in links}),
                    "best_tier": tiers[0] if tiers else None,
                    "dependent_party": deps.pop() if len(deps) == 1 else ("mixed" if deps else None),
                    "exposure_pct": max(exp) if exp else None,
                }
            )
        for h in hedges.get(b["basket_id"], []):
            leg_no += 1
            mic, sec = venue(h["symbol"])
            rows.append(
                {
                    **base,
                    "leg_no": leg_no,
                    "role": "hedge",
                    "optional": bool(h.get("optional")),
                    "symbol": h["symbol"],
                    "entity_id": h.get("entity_id"),
                    "mic": mic,
                    "sec_type": sec,
                    "side": h["side"],
                    "weight": None,
                    "hedge_ratio": h.get("hedge_ratio"),
                }
            )
    # dependent_party has no 'mixed' in the ontology vocab; keep the file honest but valid
    for r in rows:
        if r.get("dependent_party") == "mixed":
            r["dependent_party"] = "unknown"
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--mics", type=Path, required=True)
    ap.add_argument("--hedges", type=Path)
    ap.add_argument("--as-of", type=dt.date.fromisoformat, default=dt.datetime.now(dt.UTC).date())
    ap.add_argument("--out", type=Path, required=True, help="path ending in .parquet")
    ap.add_argument("--csv", action="store_true", help="also write the CSV fallback beside it")
    a = ap.parse_args(argv)
    with a.mics.open(newline="") as fh:
        mics = {r["symbol"]: (r["mic"], r["sec_type"]) for r in csv.DictReader(fh)}
    hedges = json.loads(a.hedges.read_text()) if a.hedges else {}
    hedges = {k: v for k, v in hedges.items() if not k.startswith("_")}
    rows = build(a.data, mics, hedges, a.as_of, dt.datetime.now(dt.UTC).replace(microsecond=0))
    bf.write(rows, a.out)
    print(f"wrote {a.out} ({len(rows)} legs)")
    if a.csv:
        bf.write(rows, a.out.with_suffix(".csv"))
        print(f"wrote {a.out.with_suffix('.csv')}")


if __name__ == "__main__":
    main()
