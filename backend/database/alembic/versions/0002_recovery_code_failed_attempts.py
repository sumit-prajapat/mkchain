"""Count wrong guesses against each 2FA email recovery code.

A recovery code stops working after a few wrong guesses, so a six-digit code
cannot be brute-forced within its ten-minute lifetime.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-27 12:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0002'
down_revision: Union[str, None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'totp_recovery_codes',
        sa.Column('failed_attempts', sa.Integer(), server_default='0', nullable=False),
    )


def downgrade() -> None:
    op.drop_column('totp_recovery_codes', 'failed_attempts')
