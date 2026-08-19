"""impersonation column

Revision ID: 8abe76ebffc3
Revises: 32ca5d605d80
Create Date: 2026-08-12 18:24:54.046524
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '8abe76ebffc3'
down_revision: str | None = '32ca5d605d80'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('user_sessions', sa.Column('impersonated_by_id', sa.UUID(), nullable=True))
    op.create_foreign_key(op.f('fk_user_sessions_impersonated_by_id_users'), 'user_sessions', 'users', ['impersonated_by_id'], ['id'], ondelete='CASCADE')


def downgrade() -> None:
    op.drop_constraint(op.f('fk_user_sessions_impersonated_by_id_users'), 'user_sessions', type_='foreignkey')
    op.drop_column('user_sessions', 'impersonated_by_id')
