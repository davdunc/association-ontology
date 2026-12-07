#!/usr/bin/env python3
"""assoc-basket v1 -> DAS Trader Pro symbol lists.

Writes one plain-text file per basket, one ticker per line. In DAS:
right-click a Market Viewer tab, Load, pick the file.

DAS's Basket (predefined order) window has no file import in DAS's user manual
or knowledge base, and orders sent through the CMD API would place them, so
this converter writes symbol lists only.
"""

from common import bf, load, parser, unique_symbols


def main(argv=None):
    a = parser(__doc__).parse_args(argv)
    baskets, roles = load(a)
    a.outdir.mkdir(parents=True, exist_ok=True)
    for legs in baskets:
        sel = unique_symbols(bf.select(legs, roles, a.include_optional))
        path = a.outdir / f"Basket-{bf.slug(legs)}.txt"
        path.write_text("".join(l["symbol"] + "\n" for l in sel), encoding="ascii")
        print(path)


if __name__ == "__main__":
    main()
