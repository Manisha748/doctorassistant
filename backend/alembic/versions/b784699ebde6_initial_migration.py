"""initial_migration

Revision ID: b784699ebde6
Revises: 107cdee7a8cb
Create Date: 2026-05-21 23:39:16.294117

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b784699ebde6'
down_revision: Union[str, Sequence[str], None] = '107cdee7a8cb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
