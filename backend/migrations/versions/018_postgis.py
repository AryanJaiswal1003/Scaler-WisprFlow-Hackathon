"""Enable PostGIS and index issue coordinates on PostgreSQL."""
from alembic import op
revision = "018"
down_revision = "017"
branch_labels = None
depends_on = None

def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        op.execute("""CREATE INDEX ix_issues_geography_gist ON infrastructure_issues
            USING gist ((ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography))
            WHERE latitude IS NOT NULL AND longitude IS NOT NULL""")

def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_issues_geography_gist")
    # Leave the extension in place: other objects may depend on it.
