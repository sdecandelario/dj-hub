"""candidates found in several folders

Revision ID: 2818b3120060
Revises: 7a9b2db51729
Create Date: 2026-12-07 23:31:41.499693
"""
from alembic import op
import sqlalchemy as sa

revision = '2818b3120060'
down_revision = '7a9b2db51729'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('candidates', schema=None) as batch_op:
        batch_op.add_column(sa.Column('found_in', sa.JSON(), nullable=False, server_default='{}'))
    op.execute("""
        UPDATE candidates SET found_in =
            json_object('Genres/' || genre, json_object('score', score, 'because', json(because)))
    """)
    with op.batch_alter_table('candidates', schema=None) as batch_op:
        batch_op.alter_column('found_in', server_default=None)
        batch_op.drop_index(batch_op.f('ix_candidates_genre'))
        batch_op.drop_column('score')
        batch_op.drop_column('because')
        batch_op.drop_column('genre')


def downgrade():
    raise NotImplementedError("delete the database and scan the library again")
