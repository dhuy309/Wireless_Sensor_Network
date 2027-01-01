"""Kết nối CSDL (SQLAlchemy 2.x). MySQL 8 là mặc định, SQLite dùng để test."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from .config import settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str) -> Engine:
    # Render/Railway cấp URL dạng postgresql:// (mặc định psycopg2). Đổi sang
    # driver psycopg (v3) có trong requirements.txt.
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    elif url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    kw: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kw["connect_args"] = {"check_same_thread": False, "timeout": 30}
        if ":memory:" in url or url in ("sqlite://", "sqlite:///"):
            kw["poolclass"] = StaticPool
    else:
        kw.update(pool_recycle=1800, pool_size=10, max_overflow=20)
    # MySQL từ xa bắt buộc TLS (Aiven, TiDB Cloud...). Có thể bật bằng DATABASE_SSL
    # hoặc thêm đầy đủ tham số ssl_ca/ssl_cert/ssl_key vào DATABASE_URL.
    is_mysql = url.startswith("mysql")
    is_pg = url.startswith("postgresql")
    if is_pg and "sslmode=" not in url:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}sslmode=require"
    if is_mysql and settings.database_ssl and "ssl_" not in url:
        if settings.database_ssl_ca:
            kw["connect_args"] = {"ssl_ca": settings.database_ssl_ca, "ssl_check_hostname": True}
        else:
            # KHÔNG xác thực chứng chỉ server — chỉ dùng khi không có file CA.
            # Ưu tiên đặt DATABASE_SSL_CA trỏ tới ca.pem do nhà cung cấp cấp.
            import ssl as _ssl

            ctx = _ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = _ssl.CERT_NONE
            kw["connect_args"] = {"ssl": ctx}
    if is_mysql and "charset=" not in url:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}charset=utf8mb4"
    eng = create_engine(url, **kw)
    if url.startswith("sqlite"):

        @event.listens_for(eng, "connect")
        def _sqlite_pragmas(dbapi_conn, _rec):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            try:
                cur.execute("PRAGMA journal_mode=WAL")
            except Exception:
                pass
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()

    return eng


engine: Engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Dependency FastAPI: một session cho mỗi request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from sqlalchemy import inspect, text as sql_text

    from . import models  # noqa: F401  (đăng ký bảng)

    Base.metadata.create_all(bind=engine)
    # Trường hợp nâng cấp DB đã tồn tại (create_all không thêm cột mới):
    # bổ sung cột firmware_images.data nếu thiếu (SQLite/MySQL/PostgreSQL).
    try:
        cols = {c["name"] for c in inspect(engine).get_columns("firmware_images")}
    except Exception:
        return
    if "data" not in cols:
        blob_type = "LONGBLOB" if engine.dialect.name == "mysql" else "BLOB"
        with engine.begin() as conn:
            conn.execute(sql_text(f"ALTER TABLE firmware_images ADD COLUMN data {blob_type} NULL"))


def db_ok() -> bool:
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
