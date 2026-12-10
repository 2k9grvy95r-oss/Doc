"""leveranciersblokken: aangeduide stukken van de leveranciers-DoC, en waar een vraag over gaat

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-10 16:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('supplier_blocks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('doc_id', sa.Integer(), nullable=False),
    sa.Column('file_id', sa.Integer(), nullable=False),
    sa.Column('page', sa.Integer(), nullable=False),
    sa.Column('x', sa.Float(), nullable=False),
    sa.Column('y', sa.Float(), nullable=False),
    sa.Column('w', sa.Float(), nullable=False),
    sa.Column('h', sa.Float(), nullable=False),
    sa.Column('slot', sa.String(length=80), nullable=False),
    sa.Column('mode', sa.String(length=10), nullable=False),
    sa.Column('original', sa.Text(), nullable=False),
    sa.Column('text_nl', sa.Text(), nullable=False),
    sa.Column('text_fr', sa.Text(), nullable=False),
    sa.Column('text_en', sa.Text(), nullable=False),
    sa.Column('image', sa.LargeBinary(), nullable=True),
    sa.Column('doubt', sa.Text(), nullable=False),
    sa.Column('created_by', sa.String(length=255), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['doc_id'], ['supplier_docs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['file_id'], ['supplier_files.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_supplier_blocks_doc_id'), 'supplier_blocks', ['doc_id'], unique=False)
    # Waar het stuk staat waarover een vraag gaat (om het op te lichten in de PDF).
    op.add_column('questions', sa.Column('file', sa.String(length=255), nullable=False, server_default=''))
    op.add_column('questions', sa.Column('page', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('questions', sa.Column('quote', sa.Text(), nullable=False, server_default=''))


def downgrade() -> None:
    op.drop_column('questions', 'quote')
    op.drop_column('questions', 'page')
    op.drop_column('questions', 'file')
    op.drop_index(op.f('ix_supplier_blocks_doc_id'), table_name='supplier_blocks')
    op.drop_table('supplier_blocks')
