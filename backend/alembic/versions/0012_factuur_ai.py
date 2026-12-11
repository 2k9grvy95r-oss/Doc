"""pdf-facturen laten lezen door de AI

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-11 11:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('purchase_invoices') as batch:
        batch.add_column(sa.Column('ai_status', sa.String(length=10), nullable=False, server_default=''))
        batch.add_column(sa.Column('ai_note', sa.Text(), nullable=False, server_default=''))


def downgrade() -> None:
    with op.batch_alter_table('purchase_invoices') as batch:
        batch.drop_column('ai_note')
        batch.drop_column('ai_status')
