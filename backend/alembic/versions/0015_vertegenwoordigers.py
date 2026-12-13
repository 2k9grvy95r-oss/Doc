"""vertegenwoordigers: koppeling gebruiker, bezoekverslagen, foto's en opvolgacties

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-13 02:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('users') as b:
        b.add_column(sa.Column('sales_rep', sa.String(20), nullable=False, server_default=''))
        b.add_column(sa.Column('sales_scope', sa.String(10), nullable=False, server_default='own'))
        b.add_column(sa.Column('remote_access', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        'visit_reports',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('customer_num', sa.String(20), nullable=False, index=True),
        sa.Column('customer_name', sa.String(255), nullable=False),
        sa.Column('visit_date', sa.Date(), nullable=False, index=True),
        sa.Column('contact', sa.String(255), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('author_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        'visit_photos',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('report_id', sa.Integer(), sa.ForeignKey('visit_reports.id', ondelete='CASCADE'), nullable=False,
                  index=True),
        sa.Column('filename', sa.String(255), nullable=False),
        sa.Column('media_type', sa.String(100), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('content', sa.LargeBinary(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        'follow_ups',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('report_id', sa.Integer(), sa.ForeignKey('visit_reports.id', ondelete='SET NULL'), nullable=True,
                  index=True),
        sa.Column('customer_num', sa.String(20), nullable=False, index=True),
        sa.Column('customer_name', sa.String(255), nullable=False),
        sa.Column('title', sa.String(500), nullable=False),
        sa.Column('assignee_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('due_date', sa.Date(), nullable=True),
        sa.Column('status', sa.String(10), nullable=False, index=True),
        sa.Column('seen', sa.Boolean(), nullable=False),
        sa.Column('created_by_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('done_at', sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('follow_ups')
    op.drop_table('visit_photos')
    op.drop_table('visit_reports')
    with op.batch_alter_table('users') as b:
        b.drop_column('remote_access')
        b.drop_column('sales_scope')
        b.drop_column('sales_rep')
