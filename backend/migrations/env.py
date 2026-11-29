from alembic import context
from app.db import engine
from app.models import Base

def include_object(obj, name, type_, reflected, compare_to):
    # PostGIS owns this system table; the spatial functional index is migration-managed.
    if reflected and ((type_ == "table" and name == "spatial_ref_sys") or (type_ == "index" and name == "ix_issues_geography_gist")):
        return False
    return True

def run_migrations_offline():
    context.configure(url=str(engine.url), target_metadata=Base.metadata, literal_binds=True, include_object=include_object)
    with context.begin_transaction(): context.run_migrations()

def run_migrations_online():
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata, include_object=include_object)
        with context.begin_transaction(): context.run_migrations()

if context.is_offline_mode(): run_migrations_offline()
else: run_migrations_online()
