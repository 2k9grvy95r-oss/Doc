"""leveringsslots: leverancierslogins, poorten, instellingen en leveringen

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-10 15:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('supplier_logins',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('supplier_num', sa.String(length=20), nullable=False),
    sa.Column('supplier_name', sa.String(length=255), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('must_change_password', sa.Boolean(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_by', sa.String(length=255), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_login', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_supplier_logins_email', 'supplier_logins', ['email'], unique=True)
    op.create_index('ix_supplier_logins_supplier_num', 'supplier_logins', ['supplier_num'])
    op.create_table('dock_gates',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=50), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('max_pallets', sa.Integer(), nullable=False),
    sa.Column('max_containers', sa.Integer(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('dock_config',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('day_start', sa.String(length=5), nullable=False),
    sa.Column('day_end', sa.String(length=5), nullable=False),
    sa.Column('slot_minutes', sa.Integer(), nullable=False),
    sa.Column('breaks', sa.String(length=100), nullable=False),
    sa.Column('weekdays', sa.String(length=20), nullable=False),
    sa.Column('days_ahead', sa.Integer(), nullable=False),
    sa.Column('min_notice_hours', sa.Integer(), nullable=False),
    sa.Column('closed_days', sa.Text(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('deliveries',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('supplier_num', sa.String(length=20), nullable=False),
    sa.Column('supplier_name', sa.String(length=255), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('start', sa.String(length=5), nullable=False),
    sa.Column('gate_id', sa.Integer(), nullable=False),
    sa.Column('pallets', sa.Integer(), nullable=False),
    sa.Column('containers', sa.Integer(), nullable=False),
    sa.Column('carrier', sa.String(length=255), nullable=False),
    sa.Column('plate', sa.String(length=50), nullable=False),
    sa.Column('remark', sa.Text(), nullable=False),
    sa.Column('po_nums', sa.String(length=500), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('created_by', sa.String(length=255), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_by', sa.String(length=255), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('arrived_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('unloaded_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['gate_id'], ['dock_gates.id']),
    sa.PrimaryKeyConstraint('id')
    )
    for col in ('supplier_num', 'day', 'gate_id', 'status'):
        op.create_index(f'ix_deliveries_{col}', 'deliveries', [col])


def downgrade() -> None:
    op.drop_table('deliveries')
    op.drop_table('dock_config')
    op.drop_table('dock_gates')
    op.drop_table('supplier_logins')
