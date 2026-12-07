"""Shared CLI plumbing for the per-app converters. Converters only write files."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import basketfile as bf

# Listing venue (ISO 10383 MIC) -> TradingView exchange prefix.
# Checked 2026-12-07 with TradingView symbol search: AMEX:SPY and AMEX:XLU (both
# listed on NYSE Arca, ARCX), CBOE:XLUX (a Cboe BZX listing).
TV_PREFIX = {"XNAS": "NASDAQ", "XNYS": "NYSE", "ARCX": "AMEX", "XASE": "AMEX", "BATS": "CBOE"}


def parser(desc: str) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=desc)
    ap.add_argument("basket_file", type=Path, help="assoc-basket v1 file (.parquet or .csv)")
    ap.add_argument("outdir", type=Path)
    ap.add_argument(
        "--roles",
        default="member,hedge,pair_y,pair_x",
        help="comma list of leg roles to include (default: members, hedges and pair legs)",
    )
    ap.add_argument("--include-optional", action="store_true", help="include legs marked optional")
    ap.add_argument("--include-examples", action="store_true", help="convert illustrative status=example baskets too")
    return ap


def load(args):
    rows = bf.read(args.basket_file)
    return bf.baskets(rows, include_examples=args.include_examples), set(args.roles.split(","))


def unique_symbols(legs):
    seen, out = set(), []
    for l in legs:
        if l["symbol"] not in seen:
            seen.add(l["symbol"])
            out.append(l)
    return out
