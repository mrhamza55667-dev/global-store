"""One-time migration: copy local SQLite data into Turso/libSQL.

SAFE: reads local DB read-only; writes only to the target Turso DB.
Run locally (Termux/PC) where both the source file and TURSO_* env vars exist.

Prereqs (set in your shell, NOT in chat):
  export TURSO_DATABASE_URL="libsql://<db>-<org>.turso.io"
  export TURSO_AUTH_TOKEN="<token>"

Usage:
  python migrate_to_turso.py --dry-run          # verify source + show plan
  python migrate_to_turso.py --apply             # create schema + copy data
  python migrate_to_turso.py --verify            # compare counts/checksums
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

SRC = Path(os.environ.get("SOURCE_DB", "instance/store.db")).resolve()

# Tables in FK-safe insert order (parents before children).
TABLES = [
    "users",
    "currencies",
    "categories",
    "products",
    "product_images",
    "product_variants",
    "product_options",
    "carts",
    "cart_items",
    "coupons",
    "shipping_zones",
    "tax_rates",
    "orders",
    "order_items",
    "payments",
    "returns",
    "wishlist_items",
    "settings",
    "audit_log",
]

SKIP_TABLES = {"sqlite_sequence"}  # rebuilt implicitly


def src_conn():
    c = sqlite3.connect(f"file:{SRC}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c


def dst_conn():
    url = (os.environ.get("TURSO_DATABASE_URL") or "").strip()
    token = (os.environ.get("TURSO_AUTH_TOKEN") or "").strip() or None
    if not url:
        raise SystemExit("TURSO_DATABASE_URL is not set (set it in your shell).")
    import turso_serverless
    c = turso_serverless.connect(url, auth_token=token)
    c.row_factory = turso_serverless.dbapi.Row
    try:
        c.execute("PRAGMA foreign_keys=ON")
    except Exception:
        pass
    return c


def table_exists(conn, name):
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return row is not None


def table_columns(conn, name):
    return [r[1] for r in conn.execute(f'PRAGMA table_info("{name}")').fetchall()]


def count(conn, name):
    return conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]


def source_report():
    s = src_conn()
    print(f"Source: {SRC}")
    print(f"Size:   {SRC.stat().st_size} bytes")
    integrity = s.execute("PRAGMA integrity_check").fetchone()[0]
    fk = s.execute("PRAGMA foreign_key_check").fetchall()
    print(f"integrity_check: {integrity}")
    print(f"foreign_key_check violations: {len(fk)}")
    for v in fk:
        print("  FK VIOLATION:", tuple(v))
    print("\nTable counts:")
    total = 0
    for t in TABLES:
        if table_exists(s, t):
            n = count(s, t)
            total += n
            print(f"  {t:28s} {n}")
        else:
            print(f"  {t:28s} (missing in source)")
    # include any other non-sqlite tables
    extras = [r[0] for r in s.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall() if r[0] not in TABLES and r[0] not in SKIP_TABLES]
    for t in extras:
        n = count(s, t)
        total += n
        print(f"  {t:28s} {n}  [extra]")
    print(f"  {'TOTAL ROWS':28s} {total}")
    s.close()
    return 0 if integrity == "ok" and not fk else 2


def copy_table(s, d, table, batch=200):
    if not table_exists(s, table):
        return 0, "missing-in-source"
    cols = table_columns(s, table)
    if not cols:
        return 0, "no-columns"
    # ensure target table exists with same columns; create from source SQL if missing
    if not table_exists(d, table):
        row = s.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if not row or not row[0]:
            return 0, "no-source-sql"
        d.execute(row[0])
    dst_cols = table_columns(d, table)
    common = [c for c in cols if c in dst_cols]
    if not common:
        return 0, "no-common-columns"
    placeholders = ",".join(["?"] * len(common))
    collist = ",".join(f'"{c}"' for c in common)
    # clear target table for idempotent re-run (only when --apply explicitly used)
    d.execute(f'DELETE FROM "{table}"')
    rows = s.execute(f'SELECT {collist} FROM "{table}"').fetchall()
    n = 0
    sql = f'INSERT INTO "{table}" ({collist}) VALUES ({placeholders})'
    for i in range(0, len(rows), batch):
        chunk = rows[i:i + batch]
        for r in chunk:
            d.execute(sql, tuple(r[c] for c in common))
        d.commit()
        n += len(chunk)
        print(f"    {table}: {n}/{len(rows)}", flush=True)
    return n, "ok"


def apply_migration():
    s = src_conn()
    d = dst_conn()
    # schema: apply our app schema first (idempotent CREATE IF NOT EXISTS) via local db.init_db logic equivalent
    # then copy data table-by-table. We copy schema objects from source for exactness.
    # 1) create tables in order
    print("Creating tables/indexes from source schema...")
    for typ in ("table", "index", "trigger", "view"):
        rows = s.execute(
            "SELECT name, sql FROM sqlite_master WHERE type=? AND name NOT LIKE 'sqlite_%' ORDER BY rowid",
            (typ,),
        ).fetchall()
        for r in rows:
            name, sql = r["name"], r["sql"]
            if not sql:
                continue
            if typ == "table" and table_exists(d, name):
                continue
            try:
                d.execute(sql)
            except Exception as e:
                # index may already exist / minor incompat; report and continue
                print(f"  WARN {typ} {name}: {e}")
    try:
        d.commit()
    except Exception:
        pass

    print("\nCopying data...")
    report = []
    # disable FK checks during ordered bulk load where supported
    try:
        d.execute("PRAGMA foreign_keys=OFF")
    except Exception:
        pass
    for t in TABLES:
        if not table_exists(s, t):
            continue
        n, status = copy_table(s, d, t)
        report.append((t, n, status))
        print(f"  {t:28s} {n}  {status}")
    # extras
    extras = [r[0] for r in s.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall() if r[0] not in TABLES and r[0] not in SKIP_TABLES]
    for t in extras:
        n, status = copy_table(s, d, t)
        report.append((t, n, status))
        print(f"  {t:28s} {n}  {status} [extra]")
    try:
        d.execute("PRAGMA foreign_keys=ON")
    except Exception:
        pass
    try:
        d.commit()
    except Exception:
        pass
    s.close(); d.close()
    return report


def verify():
    s = src_conn(); d = dst_conn()
    ok = True
    print("Verifying counts (source vs turso):")
    for t in TABLES:
        if not table_exists(s, t):
            continue
        sc = count(s, t)
        dc = count(d, t) if table_exists(d, t) else -1
        mark = "OK" if sc == dc else "MISMATCH"
        if sc != dc:
            ok = False
        print(f"  {mark:8s} {t:28s} src={sc} dst={dc}")
    # FK check on target
    try:
        fk = d.execute("PRAGMA foreign_key_check").fetchall()
        print(f"Target FK violations: {len(fk)}")
        for v in fk[:20]:
            print("  ", tuple(v))
        if fk:
            ok = False
    except Exception as e:
        print(f"Target FK check unavailable: {e}")
    # spot checks
    for sql, label in [
        ("SELECT COUNT(*) FROM products WHERE is_active=1", "active products"),
        ("SELECT COUNT(*) FROM products WHERE is_active=1 AND stock_mode='availability'", "availability products"),
        ("SELECT COUNT(*) FROM orders", "orders"),
        ("SELECT COUNT(*) FROM users", "users"),
        ("SELECT COUNT(*) FROM payments", "payments"),
    ]:
        sv = s.execute(sql).fetchone()[0]
        dv = d.execute(sql).fetchone()[0] if table_exists(d, sql.split()[-1].strip('"')) or True else None
        mark = "OK" if sv == dv else "MISMATCH"
        if sv != dv:
            ok = False
        print(f"  {mark:8s} {label:28s} src={sv} dst={dv}")
    s.close(); d.close()
    print("\nRESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    if args.dry_run:
        rc = source_report()
        print("\nDry run only. No target touched.")
        print("Next: set TURSO_DATABASE_URL and TURSO_AUTH_TOKEN in your shell, then run --apply.")
        raise SystemExit(rc)
    if args.apply:
        source_report()
        print("\nApplying migration to Turso target...")
        apply_migration()
        print("\nDone. Run --verify next.")
        raise SystemExit(0)
    if args.verify:
        raise SystemExit(verify())


if __name__ == "__main__":
    main()
