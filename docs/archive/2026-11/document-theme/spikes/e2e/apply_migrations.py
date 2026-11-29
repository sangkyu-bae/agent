"""로컬 MySQL에 V103·V104를 적용한다 (로컬엔 Flyway 없음). --check 이면 상태만 출력.

cwd = worktree idt (DATABASE_URL은 .env에서 읽음).
"""
import asyncio
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from src.config import settings  # noqa: E402

FILES = [
    "db/migration/V103__create_document_theme.sql",
    "db/migration/V104__add_theme_id_to_document_generation_type.sql",
]


async def state(conn):
    tables = (await conn.execute(text(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE() "
        "AND table_name IN ('document_theme', 'document_generation_type', 'ma_index_daily')"
    ))).scalars().all()
    cols = (await conn.execute(text(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = DATABASE() "
        "AND table_name = 'document_generation_type' AND column_name = 'theme_id'"
    ))).scalars().all()
    return sorted(tables), cols


async def main(check_only: bool):
    url = getattr(settings, "database_url", None) or os.environ["DATABASE_URL"]
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        print("before:", await state(conn))
        if check_only:
            return
        for path in FILES:
            sql = Path(path).read_text(encoding="utf-8")
            sql = "\n".join(l for l in sql.splitlines() if not l.lstrip().startswith("--"))
            for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
                await conn.execute(text(stmt))
            print("applied", path)
        print("after:", await state(conn))
    await engine.dispose()


asyncio.run(main("--check" in sys.argv))
