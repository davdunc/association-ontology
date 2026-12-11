"""Public web export: the reviewed graph only (spec guardrail: proposals never leave the store).

An edge is exported only if `graph.accountable` holds (see `vocab.ACCOUNTABLE_RULE`). Only the
entities those edges touch are exported. Fields that describe *our* process rather than the
relationship (notes, run ids, universe_source, in_daily_review, trade_relevance) are left out on
purpose: the watchlist that seeded the universe is not public.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from . import graph, vocab
from .store import Store, now


def _d(v: Any) -> Any:
    return v.isoformat()[:10] if isinstance(v, dt.date) else v


def web_graph(store: Store) -> dict[str, Any]:
    entities = store.entities()
    evidence = store.evidence()
    edges = []
    for e in store.current_edges().values():
        if not graph.accountable(e):
            continue
        # tier C/D sources may sit on an accountable edge too; only A/B links are published
        ev = [
            {"url": r.get("url"), "form": r.get("source_form"), "filed": _d(r.get("filed_date"))}
            for r in (evidence.get(i) for i in e.get("evidence_ids") or [])
            if r and r.get("tier") in vocab.ACCOUNTABLE_TIERS
        ]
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
    used = sorted({x for e in edges for x in (e["s"], e["o"])})
    nodes = {
        k: {"ticker": v.get("ticker"), "name": v.get("legal_name"), "type": v.get("entity_type")}
        for k in used
        if (v := entities.get(k))
    }
    edges.sort(key=lambda e: (e["s"], e["rel"], e["o"]))
    return {
        "generated_at": now().isoformat(timespec="seconds"),
        "rule": vocab.ACCOUNTABLE_RULE,
        "categories": sorted(vocab.ACCOUNTABLE_CATEGORIES),
        "nodes": nodes,
        "edges": edges,
    }
