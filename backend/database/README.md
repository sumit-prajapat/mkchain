# Database

The schema is defined in one place: the SQLAlchemy models in `backend/models.py`,
`models_organization.py`, `models_billing.py` and `models_auth_security.py`
(collected in `backend/all_models.py`). Alembic migrations in `alembic/versions/`
are generated from those models.

All commands below run from `backend/`, with `DATABASE_URL` set (or in `backend/.env`).

## New, empty database

```bash
alembic -c database/alembic.ini upgrade head
```

Then set `AUTO_CREATE_TABLES=false` so the app no longer creates tables itself at startup.

## Database the app already created

Until now the app created its tables at startup (`Base.metadata.create_all`), which
adds missing tables but never changes existing ones. To bring such a database under
Alembic:

```bash
alembic -c database/alembic.ini stamp 0001   # record that the baseline exists
alembic -c database/alembic.ini check        # lists anything that differs from the models
```

If `check` reports differences (for example a column added to a model after the
table was created), generate a migration for them as described below and apply it.

## Changing the schema

1. Edit the model.
2. `alembic -c database/alembic.ini revision --autogenerate -m "what changed"`
3. Read the generated file in `alembic/versions/` and fix anything autogenerate got wrong.
4. `alembic -c database/alembic.ini upgrade head`

`tests/test_migrations.py` fails if the migrations and the models disagree, and CI
runs `upgrade`, `check` and `downgrade` against PostgreSQL.

## archive/

Earlier schema files kept for reference. None of them are used by the app:

- `supabase_unused_design/`: a different design (`profiles`, `memberships`,
  `investigations`, an `organizations` table without `owner_id`). Applying it to a
  database the app uses breaks organizations.
- `sql_superseded/`: hand-written SQL that the models replaced.
- `alembic_unrunnable/`: the previous migration chain. It was never runnable: Alembic
  didn't find the files, the first one imported a module that no longer exists, and
  later ones re-created tables the first one had already made.
