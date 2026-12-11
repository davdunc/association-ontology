"""Public web export: the reviewed graph only (spec guardrail: proposals never leave the store).

An edge is exported only if it is `active` with tier A/B evidence (the same test as
`graph._accountable`). Only entities touched by an exported edge are exported. Fields that
describe *our* process rather than the relationship (notes, run ids, universe_source,
in_daily_review, trade_relevance) are left out on purpose: the watchlist that seeded the
universe is not public.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from . import graph
from .store import Store


def _d(v: Any) -> str | None:
    return v.isoformat()[:10] if isinstance(v, (dt.date, dt.datetime)) else v


def web_graph(store: Store) -> dict[str, Any]:
    entities = store.entities()
    evidence = store.evidence()
    edges = []
    for e in store.current_edges().values():
        if not graph._accountable(e):
            continue
        ev = []
        for eid in e.get("evidence_ids") or []:
            r = evidence.get(eid)
            if r and r.get("tier") in ("A", "B"):
                ev.append({"url": r.get("url"), "form": r.get("source_form"), "filed": _d(r.get("filed_date"))})
        if not ev:
            continue
        edges.append(
            {
                "id": e["edge_id"],
                "s": e["subject_id"],
                "o": e["object_id"],
                "rel": e["rel_type"],
                "category": e["category"],
                "tier": e["best_tier"],
                "materiality": e["materiality"],
                "weight": e["weight"],
                "since": _d(e.get("effective_date")),
                "confirmed": _d(e.get("last_confirmed")),
                "evidence": ev,
            }
        )
    used = {x for e in edges for x in (e["s"], e["o"])}
    nodes = {
        k: {"ticker": v.get("ticker"), "name": v.get("legal_name"), "type": v.get("entity_type")}
        for k, v in entities.items()
        if k in used
    }
    edges.sort(key=lambda e: (e["s"], e["rel"], e["o"]))
    return {
        "generated_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "rule": "active edges with tier A/B evidence only",
        "nodes": nodes,
        "edges": edges,
    }
