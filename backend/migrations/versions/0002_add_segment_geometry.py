"""Add PostGIS point location to road segments."""
from alembic import op
import sqlalchemy as sa
from geoalchemy2 import Geometry

revision = "0002_segment_geometry"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("road_segments", sa.Column("location", Geometry(geometry_type="POINT", srid=4326, spatial_index=False), nullable=True))
    op.execute("CREATE INDEX ix_road_segments_location ON road_segments USING GIST (location)")


def downgrade():
    op.drop_index("ix_road_segments_location", table_name="road_segments")
    op.drop_column("road_segments", "location")
