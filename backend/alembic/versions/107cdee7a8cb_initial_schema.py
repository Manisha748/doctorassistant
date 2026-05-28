"""initial_schema

Revision ID: 107cdee7a8cb
Revises: 0c0dbf3d5237
Create Date: 2026-05-21 23:26:40.145530

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '107cdee7a8cb'
down_revision: Union[str, Sequence[str], None] = '0c0dbf3d5237'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
