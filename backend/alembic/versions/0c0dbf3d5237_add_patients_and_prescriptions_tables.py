"""add patients and prescriptions tables

Revision ID: 0c0dbf3d5237
Revises: 149ddf1f168c
Create Date: 2026-05-21 17:45:11.450439

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0c0dbf3d5237'
down_revision: Union[str, Sequence[str], None] = '149ddf1f168c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
