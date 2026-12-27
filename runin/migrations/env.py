"""Run a single database's revisions inside the caller's SQLite transaction."""
from alembic import context

context.configure(
    connection=context.config.attributes["connection"],
    transactional_ddl=True,
)
with context.begin_transaction():
    context.run_migrations()
