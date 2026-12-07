"""Tests for the assoc-basket v1 export in export/."""

import datetime as dt
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent / "export"
sys.path.insert(0, str(HERE))
import basketfile as bf

AS_OF = dt.date(2026, 12, 7)
NOW = dt.datetime(2026, 12, 7, 12, 0, tzinfo=dt.UTC)


def basket(n_members=3, **over):
    base = {
        "basket_id": "b_test",
        "basket_version": 1,
        "as_of": AS_OF,
        "generated_at": NOW,
        "anchor_id": "tkr:META",
        "anchor_symbol": "META",
        "basket_type": "upstream_suppliers",
        "status": "idea",
        "weighting": "equal",
        "thesis": "t",
        "catalyst": "c",
        "invalidation": "i",
    }
    base.update(over)
    syms = ["AMD", "CRWV", "VST", "AVGO", "MRVL", "DTE", "GOOGL", "META", "SPY"][:n_members]
    rows = [
        dict(
            base,
            leg_no=i + 1,
            role="member",
            symbol=s,
            mic="XNAS",
            sec_type="STK",
            side="long",
            weight=1 / n_members,
            best_tier="A",
            edge_ids=["e_x"],
        )
        for i, s in enumerate(syms)
    ]
    rows.append(dict(base, leg_no=n_members + 1, role="hedge", symbol="XLU", mic="ARCX", sec_type="ETF", side="short"))
    return rows


def pair(**over):
    base = {
        "basket_id": "b_pair",
        "basket_version": 1,
        "as_of": AS_OF,
        "generated_at": NOW,
        "anchor_id": None,
        "anchor_symbol": None,
        "basket_type": "pair_hedged",
        "status": "example",
        "weighting": "equal",
        "thesis": "Illustrative shape only - not a claimed relationship.",
        "catalyst": "c",
        "invalidation": "i",
        "pair_id": "p_example",
        "test_result": "not_tested",
    }
    base.update(over)
    return [
        dict(base, leg_no=1, role="pair_y", symbol="AAA", mic="XNAS", sec_type="STK", side="either", best_tier="A"),
        dict(base, leg_no=2, role="pair_x", symbol="BBB", mic="XNYS", sec_type="STK", side="either", hedge_ratio=1.2),
        dict(base, leg_no=3, role="benchmark", symbol="XLU", mic="ARCX", sec_type="ETF", side="either"),
    ]


@pytest.mark.parametrize("ext", [".parquet", ".csv"])
def test_round_trip(tmp_path, ext):
    rows = basket() + pair()
    p = bf.write(rows, tmp_path / f"b{ext}")
    back = bf.read(p)
    assert [r["symbol"] for r in back] == [r["symbol"] for r in rows]
    assert back[0]["edge_ids"] == ["e_x"] and back[0]["as_of"] == AS_OF


def test_parquet_and_csv_agree(tmp_path):
    rows = basket() + pair()
    assert bf.read(bf.write(rows, tmp_path / "a.parquet")) == bf.read(bf.write(rows, tmp_path / "a.csv"))


@pytest.mark.parametrize(
    "mutate,msg",
    [
        (lambda r: r[0].update(side="buy"), "side"),
        (lambda r: r[0].update(symbol="NASDAQ:AMD"), "bare upper-case"),
        (lambda r: r[0].update(mic="XLON"), "mic"),
        (lambda r: r[0].update(best_tier="D"), "Tier A/B"),
        (lambda r: r[0].update(weight=0.9), "sum to"),
        (lambda r: r[1].update(thesis="other"), "differs"),
        (lambda r: r[1].update(leg_no=1), "duplicate leg_no"),
    ],
)
def test_rejects(mutate, msg):
    rows = basket()
    mutate(rows)
    with pytest.raises(bf.BasketFileError, match=msg):
        bf.validate([bf._complete(r) for r in rows])


def test_member_count():
    with pytest.raises(bf.BasketFileError, match="3-8 members"):
        bf.validate([bf._complete(r) for r in basket(2)])
    with pytest.raises(bf.BasketFileError, match="3-8 members"):
        bf.validate([bf._complete(r) for r in basket(9)])


def test_eligible_pair_needs_beta():
    rows = pair(status="eligible")
    rows[1]["hedge_ratio"] = None
    with pytest.raises(bf.BasketFileError, match="hedge_ratio"):
        bf.validate([bf._complete(r) for r in rows])


def test_no_sizing_columns():
    for col in ("quantity", "shares", "notional", "price", "limit_price", "stop", "route", "order_type", "tif"):
        assert col not in bf.COLUMNS


def test_latest_version_wins():
    v1 = basket()
    v2 = [dict(r, basket_version=2) for r in basket()]
    v2[0]["symbol"] = "INTC"
    rows = [bf._complete(r) for r in v1 + v2]
    (legs,) = bf.baskets(rows)
    assert legs[0]["symbol"] == "INTC"


def _run(conv, src, out, *extra):
    return subprocess.run(
        [sys.executable, str(HERE / "converters" / f"to_{conv}.py"), str(src), str(out), *extra],
        check=True,
        capture_output=True,
        text=True,
    )


def test_converters(tmp_path):
    rows = basket() + pair()
    src = bf.write(rows, tmp_path / "b.parquet")
    for conv in ("das", "ibkr", "tradingview", "tradekit"):
        _run(conv, src, tmp_path / conv)
    das = (tmp_path / "das" / "Basket-META-upstream_suppliers-2026-12-07-v1.txt").read_text()
    assert das.split() == ["AMD", "CRWV", "VST", "XLU"]
    ib = (tmp_path / "ibkr" / "IBKR-META-upstream_suppliers-2026-12-07-v1.csv").read_text().splitlines()
    assert ib[0] == "DES,AMD,STK,SMART,,,," and len(ib) == 4
    assert ib[3] == "DES,XLU,STK,SMART,,,,"  # IBKR files ETFs under secType STK
    tv = (tmp_path / "tradingview" / "TV-META-upstream_suppliers-2026-12-07-v1.txt").read_text().strip()
    assert tv == "NASDAQ:AMD,NASDAQ:CRWV,NASDAQ:VST,AMEX:XLU"
    tk = (tmp_path / "tradekit" / "tradekit-watchlists.yaml").read_text()
    assert "assoc_meta_upstream_suppliers:" in tk and "p_example" not in tk  # examples skipped by default
    assert not list((tmp_path / "das").glob("*p_example*"))


def test_examples_opt_in_and_benchmark_role_filter(tmp_path):
    src = bf.write(pair(), tmp_path / "p.parquet")
    _run("tradingview", src, tmp_path / "tv", "--include-examples")
    (f,) = (tmp_path / "tv").glob("*.txt")
    assert f.read_text().strip() == "NASDAQ:AAA,NYSE:BBB"  # benchmark left out by default


def test_optional_legs(tmp_path):
    rows = basket()
    rows.append(dict(rows[-1], leg_no=5, symbol="META", mic="XNAS", sec_type="STK", optional=True))
    src = bf.write(rows, tmp_path / "b.parquet")
    _run("das", src, tmp_path / "a")
    _run("das", src, tmp_path / "b", "--include-optional")
    assert "META" not in next((tmp_path / "a").glob("*.txt")).read_text()
    assert "META" in next((tmp_path / "b").glob("*.txt")).read_text()


def test_csv_naive_timestamp_reads_as_utc(tmp_path):
    src = bf.write(basket(), tmp_path / "b.csv")
    text = src.read_text().replace("2026-12-07T12:00:00Z", "2026-12-07T12:00:00")
    assert "12:00:00Z" not in text
    src.write_text(text)
    rows = bf.read(src)
    assert rows[0]["generated_at"] == NOW
    bf.write(rows, tmp_path / "back.parquet")
