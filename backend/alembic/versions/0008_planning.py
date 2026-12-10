"""planning Tunis: invulvelden per productieorder, camions en paklijsten

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-10 13:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('plan_entries',
    sa.Column('order_num', sa.String(length=20), nullable=False),
    sa.Column('in_production', sa.Double(), nullable=True),
    sa.Column('at_girls', sa.Double(), nullable=True),
    sa.Column('ready', sa.Double(), nullable=True),
    sa.Column('urgent', sa.Boolean(), nullable=False),
    sa.Column('remark', sa.Text(), nullable=False),
    sa.Column('latest_departure', sa.Date(), nullable=True),
    sa.Column('machine', sa.String(length=30), nullable=False),
    sa.Column('sequence', sa.Integer(), nullable=True),
    sa.Column('updated_by', sa.String(length=255), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('order_num')
    )
    op.create_table('plan_changes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('order_num', sa.String(length=20), nullable=False),
    sa.Column('truck_id', sa.Integer(), nullable=True),
    sa.Column('field', sa.String(length=50), nullable=False),
    sa.Column('old', sa.Text(), nullable=False),
    sa.Column('new', sa.Text(), nullable=False),
    sa.Column('user', sa.String(length=255), nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    for col in ('order_num', 'truck_id', 'at'):
        op.create_index(f'ix_plan_changes_{col}', 'plan_changes', [col])
    op.create_table('trucks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('number', sa.String(length=20), nullable=False),
    sa.Column('plate', sa.String(length=30), nullable=False),
    sa.Column('departure', sa.Date(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('remark', sa.Text(), nullable=False),
    sa.Column('created_by', sa.String(length=255), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_trucks_number', 'trucks', ['number'])
    op.create_table('truck_lines',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('truck_id', sa.Integer(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('order_num', sa.String(length=20), nullable=False),
    sa.Column('item_num', sa.String(length=30), nullable=False),
    sa.Column('description', sa.String(length=255), nullable=False),
    sa.Column('pallets', sa.Integer(), nullable=True),
    sa.Column('boxes_per_pallet', sa.Integer(), nullable=True),
    sa.Column('box_format', sa.String(length=50), nullable=False),
    sa.Column('layers', sa.Integer(), nullable=True),
    sa.Column('pieces_per_box', sa.Double(), nullable=True),
    sa.Column('weight_per_box', sa.Double(), nullable=True),
    sa.Column('pallet_ids', sa.Text(), nullable=False),
    sa.Column('remark', sa.String(length=255), nullable=False),
    sa.ForeignKeyConstraint(['truck_id'], ['trucks.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_truck_lines_truck_id', 'truck_lines', ['truck_id'])
    op.create_index('ix_truck_lines_order_num', 'truck_lines', ['order_num'])

    op.create_table('paper_stock',
    sa.Column('item_num', sa.String(length=30), nullable=False),
    sa.Column('description', sa.String(length=255), nullable=False),
    sa.Column('width_cm', sa.Double(), nullable=True),
    sa.Column('grammage', sa.Double(), nullable=True),
    sa.Column('rolls', sa.Double(), nullable=True),
    sa.Column('stock_kg', sa.Double(), nullable=True),
    sa.Column('remark', sa.String(length=255), nullable=False),
    sa.Column('updated_by', sa.String(length=255), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('item_num')
    )
    op.create_table('paper_shipments',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('item_num', sa.String(length=30), nullable=False),
    sa.Column('description', sa.String(length=255), nullable=False),
    sa.Column('kg', sa.Double(), nullable=False),
    sa.Column('carrier', sa.String(length=100), nullable=False),
    sa.Column('sent', sa.Date(), nullable=True),
    sa.Column('eta', sa.Date(), nullable=True),
    sa.Column('arrived', sa.Boolean(), nullable=False),
    sa.Column('created_by', sa.String(length=255), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_paper_shipments_item_num', 'paper_shipments', ['item_num'])
    op.create_table('machines',
    sa.Column('code', sa.String(length=30), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('code')
    )
    op.create_table('article_production',
    sa.Column('item_num', sa.String(length=30), nullable=False),
    sa.Column('machine', sa.String(length=30), nullable=False),
    sa.Column('glue1', sa.String(length=50), nullable=False),
    sa.Column('glue2', sa.String(length=50), nullable=False),
    sa.Column('bottom_glue', sa.String(length=50), nullable=False),
    sa.Column('pieces_per_shift', sa.Double(), nullable=True),
    sa.Column('pieces_per_pallet', sa.Double(), nullable=True),
    sa.Column('remark', sa.Text(), nullable=False),
    sa.Column('updated_by', sa.String(length=255), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('item_num')
    )
    op.create_table('production_runs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('machine', sa.String(length=30), nullable=False),
    sa.Column('item_num', sa.String(length=30), nullable=False),
    sa.Column('order_num', sa.String(length=20), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('quantity', sa.Double(), nullable=False),
    sa.Column('hours', sa.Double(), nullable=True),
    sa.Column('waste_kg', sa.Double(), nullable=True),
    sa.Column('hot_glue', sa.String(length=50), nullable=False),
    sa.Column('soft_glue', sa.String(length=50), nullable=False),
    sa.Column('bottom_glue', sa.String(length=50), nullable=False),
    sa.Column('paraffin', sa.String(length=100), nullable=False),
    sa.Column('film', sa.String(length=100), nullable=False),
    sa.Column('paper', sa.String(length=100), nullable=False),
    sa.Column('remark', sa.Text(), nullable=False),
    sa.Column('created_by', sa.String(length=255), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    for col in ('machine', 'item_num', 'order_num', 'day'):
        op.create_index(f'ix_production_runs_{col}', 'production_runs', [col])


def downgrade() -> None:
    op.drop_table('production_runs')
    op.drop_table('article_production')
    op.drop_table('machines')
    op.drop_table('paper_shipments')
    op.drop_table('paper_stock')
    op.drop_table('truck_lines')
    op.drop_table('trucks')
    op.drop_table('plan_changes')
    op.drop_table('plan_entries')
