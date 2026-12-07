#!/usr/bin/env python3
"""Publish an assoc-basket v1 file to S3 as one immutable object per basket version.

Not run by anyone yet. Needs boto3 and the writer policy in aws/writer-policy.json.

    python3 publish_s3.py sample/baskets-2026-12-07.parquet --bucket BUCKET [--dry-run]

Key layout:
    assoc-basket/v1/parquet/YYYY-MM-DD/TYPE/BASKET_ID-vN.parquet
    assoc-basket/v1/csv/YYYY-MM-DD/TYPE/BASKET_ID-vN.csv
Every put sends If-None-Match: *, so an existing key is never overwritten
(the bucket policy denies puts without it). A new basket version is a new key. The path is plain
(not key=value) because as_of and basket_type are already columns in the file,
and pyarrow refuses Hive partitions that repeat a column with another type.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import basketfile as bf

PREFIX = "assoc-basket/v1"


def key(legs, fmt):
    b = legs[0]
    return f"{PREFIX}/{fmt}/{b['as_of'].isoformat()}/{b['basket_type']}/{b['basket_id']}-v{b['basket_version']}.{fmt}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("basket_file", type=Path)
    ap.add_argument("--bucket", required=True)
    ap.add_argument("--dry-run", action="store_true", help="print keys, upload nothing")
    a = ap.parse_args(argv)
    groups = bf.baskets(bf.read(a.basket_file))
    s3 = None
    if not a.dry_run:
        import boto3
        from botocore.exceptions import ClientError

        s3 = boto3.client("s3")
    with tempfile.TemporaryDirectory() as tmp:
        for legs in groups:
            for fmt in ("parquet", "csv"):
                k = key(legs, fmt)
                if a.dry_run:
                    print(f"would put s3://{a.bucket}/{k}")
                    continue
                path = bf.write(legs, Path(tmp) / f"x.{fmt}")
                try:
                    s3.put_object(Bucket=a.bucket, Key=k, Body=path.read_bytes(), IfNoneMatch="*")
                    print(f"put s3://{a.bucket}/{k}")
                except ClientError as e:
                    if e.response["Error"]["Code"] == "PreconditionFailed":
                        print(f"exists, left alone: s3://{a.bucket}/{k}")
                    else:
                        raise


if __name__ == "__main__":
    main()
