"""sjablonen met een naam en een ontwerp uit de sjabloonmaker

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-08 16:00:00
"""
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    sets = op.create_table('template_sets',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('is_default', sa.Boolean(), nullable=False),
    sa.Column('design', sa.Text(), nullable=True),
    sa.Column('updated_by', sa.String(length=255), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    with op.batch_alter_table('doc_templates') as batch:
        batch.add_column(sa.Column('template_set_id', sa.Integer(), nullable=True))
        batch.create_index('ix_doc_templates_template_set_id', ['template_set_id'], unique=False)
        batch.create_foreign_key('fk_doc_templates_template_set', 'template_sets', ['template_set_id'], ['id'],
                                 ondelete='CASCADE')
    with op.batch_alter_table('dossiers') as batch:
        batch.add_column(sa.Column('template_set_id', sa.Integer(), nullable=True))
        batch.create_foreign_key('fk_dossiers_template_set', 'template_sets', ['template_set_id'], ['id'],
                                 ondelete='SET NULL')
    # De Word-bestanden die al opgeladen waren, worden het standaardsjabloon.
    conn = op.get_bind()
    if conn.execute(sa.text('select count(*) from doc_templates')).scalar():
        op.bulk_insert(sets, [{'id': 1, 'name': 'ACE standaard DoC', 'is_default': True, 'design': None,
                               'updated_by': '', 'updated_at': datetime.now(timezone.utc)}])
        conn.execute(sa.text('update doc_templates set template_set_id = 1'))
        if conn.dialect.name == 'postgresql':
            conn.execute(sa.text("select setval('template_sets_id_seq', 1)"))


def downgrade() -> None:
    with op.batch_alter_table('dossiers') as batch:
        batch.drop_constraint('fk_dossiers_template_set', type_='foreignkey')
        batch.drop_column('template_set_id')
    with op.batch_alter_table('doc_templates') as batch:
        batch.drop_constraint('fk_doc_templates_template_set', type_='foreignkey')
        batch.drop_index('ix_doc_templates_template_set_id')
        batch.drop_column('template_set_id')
    op.drop_table('template_sets')
