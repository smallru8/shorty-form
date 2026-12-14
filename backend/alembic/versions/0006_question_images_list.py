"""question settings.image -> settings.images (multiple question images)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-08
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0006'
down_revision: Union[str, None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

questions = sa.table('questions', sa.column('id', sa.Integer), sa.column('settings', sa.JSON))


def _rows(conn):
    return conn.execute(sa.select(questions.c.id, questions.c.settings)).all()


def upgrade() -> None:
    # 題目圖片改為可多張：{"image": id} → {"images": [id]}
    conn = op.get_bind()
    for qid, settings in _rows(conn):
        if not isinstance(settings, dict) or "image" not in settings:
            continue
        new = dict(settings)
        legacy = new.pop("image")
        images = list(new.get("images") or [])
        if isinstance(legacy, str) and legacy and legacy not in images:
            images.insert(0, legacy)
        if images:
            new["images"] = images
        conn.execute(questions.update().where(questions.c.id == qid).values(settings=new))


def downgrade() -> None:
    # 只能保留第一張
    conn = op.get_bind()
    for qid, settings in _rows(conn):
        if not isinstance(settings, dict) or "images" not in settings:
            continue
        new = dict(settings)
        images = new.pop("images") or []
        if images:
            new["image"] = images[0]
        conn.execute(questions.update().where(questions.c.id == qid).values(settings=new))
