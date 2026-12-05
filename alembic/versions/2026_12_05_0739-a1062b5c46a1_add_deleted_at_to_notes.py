"""add deleted_at to notes

Revision ID: a1062b5c46a1
Revises: a2bef9fd5282
Create Date: 2026-12-05 07:39:18.947789

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = 'a1062b5c46a1'
down_revision: Union[str, Sequence[str], None] = 'a2bef9fd5282'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    """Add a nullable, indexed deleted_at to notes (NULL = active, no default)."""
    op.add_column('notes', sa.Column('deleted_at', sa.DateTime().with_variant(mysql.DATETIME(fsp=6), 'mysql'), nullable=True))
    op.create_index(op.f('ix_notes_deleted_at'), 'notes', ['deleted_at'], unique=False)
    


def downgrade() -> None:
    """Downgrade schema."""
    """Drop the index first, then the column."""
    op.drop_index(op.f('ix_notes_deleted_at'), table_name='notes')
    op.drop_column('notes', 'deleted_at')
    
