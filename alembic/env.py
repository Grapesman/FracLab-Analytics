from alembic import context
from sqlalchemy import create_engine
from app.core.db import database_url
from app.core.schema import metadata

if context.is_offline_mode():
    context.configure(url=database_url(), target_metadata=metadata, literal_binds=True, dialect_opts={'paramstyle':'named'})
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(database_url(), pool_pre_ping=True)
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=metadata, include_schemas=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
