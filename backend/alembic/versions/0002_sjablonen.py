"""sjablonen

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-08 13:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('doc_templates',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('language', sa.String(length=2), nullable=False),
    sa.Column('filename', sa.String(length=255), nullable=False),
    sa.Column('content', sa.LargeBinary(), nullable=False),
    sa.Column('uploaded_by', sa.String(length=255), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_doc_templates_language'), 'doc_templates', ['language'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_doc_templates_language'), table_name='doc_templates')
    op.drop_table('doc_templates')
