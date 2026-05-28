"""create users table

Revision ID: d7ed38274386
Revises: fd73d5f677fb
Create Date: 2026-05-21 22:49:26.136154

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd7ed38274386'
down_revision: Union[str, Sequence[str], None] = 'fd73d5f677fb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
