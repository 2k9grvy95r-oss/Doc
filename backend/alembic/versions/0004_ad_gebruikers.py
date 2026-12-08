"""gebruikers uit Active Directory

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-08 14:30:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('auth_source', sa.String(length=10), nullable=False, server_default='local'))
    op.add_column('users', sa.Column('username', sa.String(length=255), nullable=False, server_default=''))
    op.create_index(op.f('ix_users_username'), 'users', ['username'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_users_username'), table_name='users')
    op.drop_column('users', 'username')
    op.drop_column('users', 'auth_source')
