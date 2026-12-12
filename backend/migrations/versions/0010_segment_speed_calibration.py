"""Add operator-calibrated free-flow speed reference to road segments."""
from alembic import op
import sqlalchemy as sa

revision = "0010_segment_speed_calibration"
down_revision = "0009_vehicle_flow_counts"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("road_segments", sa.Column("free_flow_speed_kph", sa.Float(), nullable=True))


def downgrade():
    op.drop_column("road_segments", "free_flow_speed_kph")
