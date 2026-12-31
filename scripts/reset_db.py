"""Reset the local development database, with a one-application-database guard."""

import argparse
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from backend.config import get_settings  # noqa: E402

DATABASE = "p145"
DISPOSABLE_DATABASES = {DATABASE, "p145_check", "p145_integration_test"}


def connection_url() -> str:
    settings = get_settings()
    parsed = urlsplit(settings.database_url)
    if (settings.app_env != "development" or parsed.scheme != "postgresql"
            or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
            or parsed.port != 5433 or parsed.path != f"/{DATABASE}"):
        raise SystemExit("Chỉ cho phép DB dev p145 trên localhost:5433 (APP_ENV=development).")
    return settings.database_url


def application_databases(connection: psycopg.Connection) -> list[str]:
    return [row[0] for row in connection.execute(
        "SELECT datname FROM pg_database WHERE NOT datistemplate AND datname <> 'postgres' ORDER BY datname"
    )]


def seed() -> None:
    source = (ROOT / "db/seed.sql").read_text(encoding="utf-8")
    statements = source.replace("\\set ON_ERROR_STOP on\n", "", 1)
    if any(line.lstrip().startswith("\\") for line in statements.splitlines()):
        raise SystemExit("db/seed.sql chứa lệnh psql chưa hỗ trợ; dừng để tránh seed thiếu.")
    with psycopg.connect(connection_url()) as connection:
        connection.execute(statements)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "reset"))
    parser.add_argument("--yes", action="store_true", help="Xác nhận xóa toàn bộ DB dev và DB test phụ")
    args = parser.parse_args()
    if args.command == "reset" and not args.yes:
        parser.error("reset cần --yes vì sẽ xóa dữ liệu hiện có")
    os.chdir(ROOT)
    url = connection_url()
    with psycopg.connect(url, dbname="postgres", autocommit=True) as connection:
        names = application_databases(connection)
        print("Database ứng dụng trong PostgreSQL dev:", ", ".join(names) or "(không có)", flush=True)
        if args.command == "check":
            if names != [DATABASE]:
                raise SystemExit("FAIL: cần đúng 1 database ứng dụng: p145.")
            print("OK: đúng 1 database ứng dụng: p145.")
            return
        unknown = set(names) - DISPOSABLE_DATABASES
        if unknown:
            raise SystemExit(f"Từ chối reset: có database lạ: {', '.join(sorted(unknown))}")
        for name in names:
            connection.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DATABASE)))

    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True)
    seed()
    with psycopg.connect(url, dbname="postgres") as connection:
        if application_databases(connection) != [DATABASE]:
            raise SystemExit("FAIL: sau reset không còn đúng 1 database ứng dụng.")
    with psycopg.connect(url) as connection:
        seeded = connection.execute("SELECT count(*) FROM users WHERE email = %s", ("hr.demo@example.com",)).fetchone()[0]
        if seeded != 1:
            raise SystemExit("FAIL: thiếu tài khoản HR dev sau reset.")
        documents = connection.execute("SELECT count(*) FROM documents").fetchone()[0]
        if documents != 0:
            raise SystemExit("FAIL: DB mới vẫn có tài liệu; cần kiểm tra seed hoặc import song song.")
    print("OK: p145 đã reset, migrate và seed; chỉ còn 1 database ứng dụng.")


if __name__ == "__main__":
    main()
