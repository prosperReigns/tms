"""Add vehicle inference status to camera streams."""
from alembic import op
import sqlalchemy as sa

revision = "0007_vehicle_detection"
down_revision = "0006_camera_streams"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("camera_streams", sa.Column(
        "detection_status", sa.String(length=20), nullable=False, server_default="disabled"
    ))
    op.add_column("camera_streams", sa.Column(
        "last_detection_at", sa.DateTime(timezone=True), nullable=True
    ))
    op.add_column("camera_streams", sa.Column(
        "last_vehicle_count", sa.Integer(), nullable=True
    ))


def downgrade():
    op.drop_column("camera_streams", "last_vehicle_count")
    op.drop_column("camera_streams", "last_detection_at")
    op.drop_column("camera_streams", "detection_status")
