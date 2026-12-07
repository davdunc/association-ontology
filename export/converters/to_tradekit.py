#!/usr/bin/env python3
"""assoc-basket v1 -> TradeKit watchlists.yaml fragment.

TradeKit reads config/watchlists.yaml as {name: [tickers]} and scans a list with `tradekit watchlist --name NAME`.
This writes a fragment to merge into that file; it never edits the file itself.
"""

from common import bf, load, parser, unique_symbols


def main(argv=None):
    a = parser(__doc__).parse_args(argv)
    baskets, roles = load(a)
    a.outdir.mkdir(parents=True, exist_ok=True)
    out = ["# assoc-basket v1 watchlists; merge into tradekit config/watchlists.yaml"]
    for legs in baskets:
        b = legs[0]
        name = f"assoc_{(b['anchor_symbol'] or b['pair_id'] or b['basket_id']).lower()}_{b['basket_type']}"
        sel = unique_symbols(bf.select(legs, roles, a.include_optional))
        out.append(f"# {b['basket_id']} v{b['basket_version']} as of {b['as_of']} ({b['status']})")
        out.append(f"{name}:")
        out += [f"  - {l['symbol']}" for l in sel]
    path = a.outdir / "tradekit-watchlists.yaml"
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
