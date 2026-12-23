"""Connections opened by the cache manager must close even if setup fails."""

import asyncio
import sqlite3
from contextlib import suppress
from unittest.mock import patch

import pytest
import pytest_asyncio
from aiosqlite.context import contextmanager as connection_operation

from crawl4ai import async_database


@pytest_asyncio.fixture
async def manager(tmp_path):
    database = async_database.AsyncDatabaseManager(pool_size=1, max_retries=1)
    database.db_path = str(tmp_path / "cache.db")
    await database.ainit_db()
    await database.update_db_schema()
    database._initialized = True
    try:
        yield database
    finally:
        await database.cleanup()


async def _select_one(database):
    async with database.execute("SELECT 1") as cursor:
        return (await cursor.fetchone())[0]


async def _assert_closed(connections):
    for _, execute in connections:
        with pytest.raises(ValueError, match="no active connection"):
            async with execute("SELECT 1"):
                pass


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", [None, "setup_error", "cancelled_setup", "schema_error"]
)
async def test_connections_close_after_setup_and_recover(manager, failure):
    original_connect = async_database.aiosqlite.connect
    opened = []
    started = asyncio.Event()
    never = asyncio.Event()
    injected = False
    task = None

    if failure == "schema_error":
        async with original_connect(manager.db_path) as database:
            await database.execute("ALTER TABLE crawled_data DROP COLUMN cleaned_html")
            await database.commit()

    async def connect(*args, **kwargs):
        connection = await original_connect(*args, **kwargs)
        execute = connection.execute
        opened.append((connection, execute))

        @connection_operation
        async def setup(sql, *args, **kwargs):
            nonlocal injected
            if (
                sql == "PRAGMA journal_mode = WAL"
                and failure in {"setup_error", "cancelled_setup"}
                and not injected
            ):
                injected = True
                started.set()
                if failure == "cancelled_setup":
                    await never.wait()
                raise sqlite3.OperationalError("synthetic connection setup failure")
            return await execute(sql, *args, **kwargs)

        connection.execute = setup
        return connection

    try:
        with patch.object(async_database.aiosqlite, "connect", connect):
            if failure == "cancelled_setup":
                task = asyncio.create_task(manager.execute_with_retry(_select_one))
                await asyncio.wait_for(started.wait(), timeout=5)
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            elif failure == "setup_error":
                with pytest.raises(
                    sqlite3.OperationalError, match="synthetic connection setup failure"
                ):
                    await manager.execute_with_retry(_select_one)
            elif failure == "schema_error":
                with pytest.raises(
                    ValueError, match="Database missing columns: .*cleaned_html"
                ):
                    await manager.execute_with_retry(_select_one)
            else:
                assert await manager.execute_with_retry(_select_one) == 1

            await manager.cleanup()
            assert manager.connection_pool == {}
            await _assert_closed(opened)
            await asyncio.wait_for(manager.connection_semaphore.acquire(), timeout=1)
            manager.connection_semaphore.release()

            if failure == "schema_error":
                async with original_connect(manager.db_path) as database:
                    await database.execute(
                        "ALTER TABLE crawled_data ADD COLUMN cleaned_html TEXT"
                    )
                    await database.commit()
            # A subsequent operation can get the one slot and a healthy client.
            assert await manager.execute_with_retry(_select_one) == 1
            await _assert_closed(opened)
    finally:
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        # Also clean up the unmodified baseline's deliberately observed leaks.
        for connection, execute in opened:
            connection.execute = execute
            await connection.close()
            await asyncio.to_thread(getattr(connection, "_thread", connection).join, 1)
