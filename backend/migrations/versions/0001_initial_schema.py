"""Create initial UrbanFlow traffic schema."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.create_table(
        "road_segments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("area", sa.String(length=120), nullable=True),
        sa.Column("road_class", sa.String(length=50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_road_segments_name", "road_segments", ["name"])
    op.create_index("ix_road_segments_area", "road_segments", ["area"])
    op.create_table(
        "traffic_observations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("segment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("road_segments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("vehicle_count", sa.Integer(), nullable=False),
        sa.Column("average_speed_kph", sa.Float(), nullable=True),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_traffic_observations_segment_id", "traffic_observations", ["segment_id"])
    op.create_index("ix_traffic_observations_observed_at", "traffic_observations", ["observed_at"])
    op.create_index("ix_traffic_segment_time", "traffic_observations", ["segment_id", "observed_at"])


def downgrade():
    op.drop_index("ix_traffic_segment_time", table_name="traffic_observations")
    op.drop_index("ix_traffic_observations_observed_at", table_name="traffic_observations")
    op.drop_index("ix_traffic_observations_segment_id", table_name="traffic_observations")
    op.drop_table("traffic_observations")
    op.drop_index("ix_road_segments_area", table_name="road_segments")
    op.drop_index("ix_road_segments_name", table_name="road_segments")
    op.drop_table("road_segments")
