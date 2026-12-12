"""Register trusted telemetry devices and link observations to their source."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005_devices"
down_revision = "0004_incidents"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "devices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("device_type", sa.String(length=20), nullable=False),
        sa.Column("external_id", sa.String(length=120), nullable=True),
        sa.Column("segment_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("road_segments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_observation_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_devices_segment_id", "devices", ["segment_id"])
    op.create_index("ix_devices_is_active", "devices", ["is_active"])
    op.create_index("ix_devices_external_id", "devices", ["external_id"])
    op.add_column("traffic_observations",
                  sa.Column("device_id", postgresql.UUID(as_uuid=True),
                            sa.ForeignKey("devices.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_traffic_observations_device_id", "traffic_observations", ["device_id"])


def downgrade():
    op.drop_index("ix_traffic_observations_device_id", table_name="traffic_observations")
    op.drop_column("traffic_observations", "device_id")
    op.drop_index("ix_devices_external_id", table_name="devices")
    op.drop_index("ix_devices_is_active", table_name="devices")
    op.drop_index("ix_devices_segment_id", table_name="devices")
    op.drop_table("devices")
