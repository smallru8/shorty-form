"""survey public_id (UUIDv7)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-07
"""
from datetime import timezone
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.ids import new_uuid7

revision: str = '0005'
down_revision: Union[str, None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('surveys', schema=None) as batch_op:
        batch_op.add_column(sa.Column('public_id', sa.String(length=36), nullable=True))

    # 既有問卷補上 UUIDv7（時間部分取自建立時間，維持建立順序）
    conn = op.get_bind()
    surveys = sa.table('surveys', sa.column('id', sa.Integer), sa.column('created_at', sa.DateTime),
                       sa.column('public_id', sa.String))
    for sid, created_at in conn.execute(sa.select(surveys.c.id, surveys.c.created_at)).all():
        ms = int(created_at.replace(tzinfo=timezone.utc).timestamp() * 1000) if created_at else None
        conn.execute(surveys.update().where(surveys.c.id == sid).values(public_id=new_uuid7(ms)))

    with op.batch_alter_table('surveys', schema=None) as batch_op:
        batch_op.alter_column('public_id', existing_type=sa.String(length=36), nullable=False)
        batch_op.create_index('ix_surveys_public_id', ['public_id'], unique=True)


def downgrade() -> None:
    with op.batch_alter_table('surveys', schema=None) as batch_op:
        batch_op.drop_index('ix_surveys_public_id')
        batch_op.drop_column('public_id')
