"""Add optional operator-supplied WGS84 road centerlines."""
from alembic import op
import sqlalchemy as sa
from geoalchemy2 import Geometry

revision = "0012_road_centerlines"
down_revision = "0011_road_connections"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("road_segments", sa.Column(
        "route_geometry",
        Geometry(geometry_type="LINESTRING", srid=4326, spatial_index=False),
        nullable=True,
    ))
    op.execute("CREATE INDEX ix_road_segments_route_geometry ON road_segments USING GIST (route_geometry)")


def downgrade():
    op.drop_index("ix_road_segments_route_geometry", table_name="road_segments")
    op.drop_column("road_segments", "route_geometry")
