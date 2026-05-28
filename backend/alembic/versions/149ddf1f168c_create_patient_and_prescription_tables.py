"""create patient and prescription tables

Revision ID: 149ddf1f168c
Revises: d7ed38274386
Create Date: 2026-05-21 23:02:38.508106

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '149ddf1f168c'
down_revision: Union[str, Sequence[str], None] = 'd7ed38274386'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
