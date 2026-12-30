"""Re-running the DB migration must not re-hash already-migrated content.

AsyncDatabaseManager.initialize() runs the migration on every version
upgrade, when the content columns already hold hashes pointing at content
files. Hashing those hashes again replaces the cached page with the hash
string itself.
"""

import sqlite3
from pathlib import Path

import pytest

from crawl4ai.migrations import DatabaseMigration, run_migration
from crawl4ai.utils import generate_content_hash

HTML = "<html><body>real page</body></html>"


def _make_db(db_path: Path, html_value: str) -> None:
    con = sqlite3.connect(db_path)
    con.execute(
        "CREATE TABLE crawled_data (url TEXT PRIMARY KEY, html TEXT, "
        "cleaned_html TEXT, markdown TEXT, extracted_content TEXT, "
        "screenshot TEXT)"
    )
    con.execute(
        "INSERT INTO crawled_data VALUES (?, ?, '', '', '', '')",
        ("https://example.com/", html_value),
    )
    con.commit()
    con.close()


def _stored_html(db_path: Path) -> str:
    con = sqlite3.connect(db_path)
    try:
        return con.execute("SELECT html FROM crawled_data").fetchone()[0]
    finally:
        con.close()


@pytest.mark.asyncio
async def test_migration_keeps_already_hashed_content(tmp_path):
    db_path = tmp_path / "crawl4ai.db"
    migration = DatabaseMigration(str(db_path))
    content_hash = generate_content_hash(HTML)
    # State acache_url() leaves behind: hash in the column, page in a file.
    (Path(migration.content_paths["html"]) / content_hash).write_text(HTML)
    _make_db(db_path, content_hash)

    await DatabaseMigration(str(db_path)).migrate_database()
    await DatabaseMigration(str(db_path)).migrate_database()

    assert _stored_html(db_path) == content_hash
    stored = Path(migration.content_paths["html"]) / _stored_html(db_path)
    assert stored.read_text() == HTML


@pytest.mark.asyncio
async def test_migration_still_hashes_legacy_inline_content(tmp_path):
    db_path = tmp_path / "crawl4ai.db"
    migration = DatabaseMigration(str(db_path))
    _make_db(db_path, HTML)

    await migration.migrate_database()

    content_hash = generate_content_hash(HTML)
    assert _stored_html(db_path) == content_hash
    stored = Path(migration.content_paths["html"]) / content_hash
    assert stored.read_text() == HTML


@pytest.mark.asyncio
async def test_run_migration_uses_base_directory_env(tmp_path, monkeypatch):
    monkeypatch.setenv("CRAWL4_AI_BASE_DIRECTORY", str(tmp_path))
    db_path = tmp_path / ".crawl4ai" / "crawl4ai.db"
    db_path.parent.mkdir(parents=True)
    _make_db(db_path, HTML)

    await run_migration()

    assert _stored_html(db_path) == generate_content_hash(HTML)
