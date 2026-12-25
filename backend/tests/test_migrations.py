"""
The Alembic migrations must build exactly the schema the SQLAlchemy models
describe. If this fails after a model change, generate a migration:

    cd backend
    alembic -c database/alembic.ini revision --autogenerate -m "describe the change"

Runs on SQLite here; CI also runs `alembic upgrade head` + `alembic check`
against PostgreSQL.
"""
import os

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ALEMBIC_INI = os.path.join(BACKEND_DIR, "database", "alembic.ini")


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(type_, compiler, **kw):
    return "JSON"


@pytest.fixture
def engine(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'migrations.db'}")
    yield eng
    eng.dispose()


def run(engine, *args):
    cfg = Config(ALEMBIC_INI)
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        getattr(command, args[0])(cfg, *args[1:])


def schema_diff(engine):
    from all_models import Base

    with engine.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_type": False})
        return compare_metadata(ctx, Base.metadata)


def test_single_head():
    script = ScriptDirectory.from_config(Config(ALEMBIC_INI))
    assert len(script.get_heads()) == 1


def test_upgrade_builds_the_model_schema(engine):
    run(engine, "upgrade", "head")
    assert schema_diff(engine) == []


def test_downgrade_removes_everything(engine):
    run(engine, "upgrade", "head")
    run(engine, "downgrade", "base")
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
