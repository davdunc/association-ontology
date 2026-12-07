#!/usr/bin/env python3
"""assoc-basket v1 -> Interactive Brokers TWS watchlist import files.

IBKR's "Import Tickers from a File" guide: comma-delimited .txt or .csv, all
caps, one contract per line, stock lines as `DES,SYMBOL,STK,SMART,,,,`.
In TWS: watchlist File menu, Import, pick the file.

Watchlists only. BasketTrader files need Quantity and OrderType, which are
sizing and execution decisions, so they are left to the trading
system (see SCHEMA.md, "IBKR BasketTrader mapping").
"""

from common import bf, load, parser, unique_symbols


def main(argv=None):
    a = parser(__doc__).parse_args(argv)
    baskets, roles = load(a)
    a.outdir.mkdir(parents=True, exist_ok=True)
    for legs in baskets:
        sel = unique_symbols(bf.select(legs, roles, a.include_optional))
        # IBKR has no ETF secType: ETFs resolve as STK, so every leg is written as STK.
        lines = [f"DES,{l['symbol'].replace('.', ' ')},STK,SMART,,,," for l in sel]
        path = a.outdir / f"IBKR-{bf.slug(legs)}.csv"
        path.write_text("\r\n".join(lines) + "\r\n", encoding="ascii")
        print(path)


if __name__ == "__main__":
    main()
