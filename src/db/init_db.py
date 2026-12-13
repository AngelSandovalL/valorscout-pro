"""Initialize the SQLite database from sql/schema.sql + sql/views.sql and verify the setup."""

from pathlib import Path
import sqlite3
import sys

from src.config import DEFAULT_DB_PATH, SCHEMA_PATH, VIEWS_PATH


def get_connection(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys enabled and dict-like row access."""
    db_path = Path(db_path)
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _apply_migrations(conn: sqlite3.Connection) -> None:
    """Apply lightweight additive column migrations for existing local DBs."""
    cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(fact_match_participants);").fetchall()
    }
    if cols and "riot_id_name" not in cols:
        conn.execute("ALTER TABLE fact_match_participants ADD COLUMN riot_id_name TEXT;")
    if cols and "role_bound_item" not in cols:
        conn.execute("ALTER TABLE fact_match_participants ADD COLUMN role_bound_item INTEGER;")


def init_database(
    db_path: Path = DEFAULT_DB_PATH,
    schema_path: Path = SCHEMA_PATH,
    views_path: Path = VIEWS_PATH,
) -> dict[str, list[str]]:
    """Apply schema.sql and views.sql idempotently and return created tables and views."""
    if not schema_path.exists():
        raise FileNotFoundError(f"Schema file not found: {schema_path}")
    if not views_path.exists():
        raise FileNotFoundError(f"Views file not found: {views_path}")

    schema_ddl = schema_path.read_text(encoding="utf-8")
    views_ddl = views_path.read_text(encoding="utf-8")

    with get_connection(db_path) as conn:
        conn.executescript(schema_ddl)
        _apply_migrations(conn)
        conn.executescript(views_ddl)
        conn.execute("PRAGMA foreign_keys = ON;")
        fk_status = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        if fk_status != 1:
            raise RuntimeError("SQLite foreign key enforcement could not be enabled.")

        tables = [
            row["name"]
            for row in conn.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
                ORDER BY name;
                """
            ).fetchall()
        ]
        views = [
            row["name"]
            for row in conn.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type = 'view'
                ORDER BY name;
                """
            ).fetchall()
        ]

    return {"tables": tables, "views": views}


def check_environment() -> None:
    """Check key Python packages needed for the ETL & FastAPI backend."""
    packages = ["fastapi", "uvicorn", "pydantic", "sqlalchemy", "pandas", "requests", "dotenv"]
    print(f"Python executable : {sys.executable}")
    print(f"SQLite version    : {sqlite3.sqlite_version}")
    print("Package check     :")
    for pkg in packages:
        try:
            __import__(pkg)
            print(f"  [OK]      {pkg}")
        except ImportError:
            pkg_name = "python-dotenv" if pkg == "dotenv" else pkg
            print(f"  [MISSING] {pkg}  (install with: mamba install -c conda-forge {pkg_name})")


if __name__ == "__main__":
    check_environment()
    result = init_database()
    print(f"\nDatabase ready at : {DEFAULT_DB_PATH}")
    print(f"Tables ({len(result['tables'])}):")
    for table in result["tables"]:
        print(f"  - {table}")
    print(f"Views ({len(result['views'])}):")
    for view in result["views"]:
        print(f"  - {view}")
