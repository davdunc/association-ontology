#!/usr/bin/env python3
"""assoc-basket v1 -> TradingView watchlist import files.

TradingView's help page "How to import or export watchlist": a .txt file,
symbols with the exchange prefix, comma separated. One file per basket, so
each basket imports as its own list. Exchange prefixes come from the leg's MIC.
"""

from common import TV_PREFIX, bf, load, parser, unique_symbols


def main(argv=None):
    a = parser(__doc__).parse_args(argv)
    baskets, roles = load(a)
    a.outdir.mkdir(parents=True, exist_ok=True)
    for legs in baskets:
        sel = unique_symbols(bf.select(legs, roles, a.include_optional))
        missing = sorted({l["mic"] for l in sel} - TV_PREFIX.keys())
        if missing:
            raise SystemExit(f"no TradingView prefix for {missing}; add it to TV_PREFIX")
        body = ",".join(f"{TV_PREFIX[l['mic']]}:{l['symbol'].replace('.', '_')}" for l in sel)
        path = a.outdir / f"TV-{bf.slug(legs)}.txt"
        path.write_text(body + "\n", encoding="ascii")
        print(path)


if __name__ == "__main__":
    main()
