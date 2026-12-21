"""Sinh DDL MySQL 8.0 chuẩn và idempotent (chạy nhiều lần không lỗi) từ app/models.py ra sql/schema.sql."""
from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy.dialects import mysql
from sqlalchemy.schema import CreateIndex, CreateTable

SERVER_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER_DIR))

from app import models  # noqa: E402, F401
from app.db import Base  # noqa: E402


def _inline_index_clause(idx, dialect) -> str:
    # Biên dịch CREATE INDEX ix ON tbl (a, b DESC) -> trích phần (a, b DESC) để gộp vào CREATE TABLE IF NOT EXISTS
    compiled = str(CreateIndex(idx).compile(dialect=dialect)).strip()
    paren = compiled.find("(")
    cols_spec = compiled[paren:] if paren != -1 else "()"
    return f"\tINDEX {idx.name} {cols_spec}"


def generate_mysql_ddl() -> str:
    dialect = mysql.dialect()
    lines = [
        "-- ============================================================================",
        "-- WSN Zigbee Multi-hop Temperature Monitoring System (ESP32-C6 / ESP32-H2)",
        "-- MySQL 8.0 Schema — Khớp 100% với server/app/models.py (Idempotent DDL)",
        "-- ============================================================================",
        "",
        "CREATE DATABASE IF NOT EXISTS wsn_zigbee",
        "  CHARACTER SET utf8mb4",
        "  COLLATE utf8mb4_unicode_ci;",
        "",
        "USE wsn_zigbee;",
        "",
        "SET NAMES utf8mb4;",
        "",
    ]

    for table in Base.metadata.sorted_tables:
        ddl = str(CreateTable(table, if_not_exists=True).compile(dialect=dialect)).strip()
        idxs = sorted(table.indexes, key=lambda i: i.name or "")
        if idxs:
            close_pos = ddl.rfind("\n)")
            if close_pos != -1:
                idx_lines = ", \n".join(_inline_index_clause(i, dialect) for i in idxs)
                ddl = ddl[:close_pos] + ", \n" + idx_lines + ddl[close_pos:]
        ddl = ddl.replace(")ENGINE=", ") ENGINE=")
        lines.append(f"{ddl};")
        lines.append("")

    return "\n".join(lines)


if __name__ == "__main__":
    out_path = SERVER_DIR / "sql" / "schema.sql"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sql = generate_mysql_ddl()
    out_path.write_text(sql, encoding="utf-8")
    print(f"Wrote {out_path} ({len(sql)} bytes)")
