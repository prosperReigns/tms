"""Add camera-local virtual counting line configuration."""
from alembic import op
import sqlalchemy as sa

revision = "0008_directional_counting"
down_revision = "0007_vehicle_detection"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("camera_streams", sa.Column("count_line_x1", sa.Float(), nullable=True))
    op.add_column("camera_streams", sa.Column("count_line_y1", sa.Float(), nullable=True))
    op.add_column("camera_streams", sa.Column("count_line_x2", sa.Float(), nullable=True))
    op.add_column("camera_streams", sa.Column("count_line_y2", sa.Float(), nullable=True))
    op.add_column("camera_streams", sa.Column("positive_direction", sa.String(length=80), nullable=True))
    op.add_column("camera_streams", sa.Column("negative_direction", sa.String(length=80), nullable=True))


def downgrade():
    op.drop_column("camera_streams", "negative_direction")
    op.drop_column("camera_streams", "positive_direction")
    op.drop_column("camera_streams", "count_line_y2")
    op.drop_column("camera_streams", "count_line_x2")
    op.drop_column("camera_streams", "count_line_y1")
    op.drop_column("camera_streams", "count_line_x1")
