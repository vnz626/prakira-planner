"""catat hasil sesi

Revision ID: ffda20f9e093
Revises: 90a5308fee44
Create Date: 2026-12-01 00:07:06.442833

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'ffda20f9e093'
down_revision = '90a5308fee44'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('sesi_persiapan', schema=None) as batch_op:
        batch_op.add_column(sa.Column('progres_sebelum', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('progres_sesudah', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('menyelesaikan', sa.Boolean(), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('dicatat_pada', sa.DateTime(), nullable=True))

    op.execute(
        """
        UPDATE sesi_persiapan
        SET progres_sesudah = (SELECT progres FROM deadline WHERE deadline.id = sesi_persiapan.deadline_id),
            progres_sebelum = MAX(0, (SELECT progres FROM deadline WHERE deadline.id = sesi_persiapan.deadline_id) - COALESCE(persen_tambah, 0))
        WHERE status = 'selesai'
        """
    )

    with op.batch_alter_table('sesi_persiapan', schema=None) as batch_op:
        batch_op.drop_column('persen_tambah')


def downgrade():
    with op.batch_alter_table('sesi_persiapan', schema=None) as batch_op:
        batch_op.add_column(sa.Column('persen_tambah', sa.INTEGER(), nullable=True))

    op.execute(
        """
        UPDATE sesi_persiapan
        SET persen_tambah = MAX(0, COALESCE(progres_sesudah, 0) - COALESCE(progres_sebelum, 0))
        WHERE status = 'selesai'
        """
    )

    with op.batch_alter_table('sesi_persiapan', schema=None) as batch_op:
        batch_op.drop_column('dicatat_pada')
        batch_op.drop_column('menyelesaikan')
        batch_op.drop_column('progres_sesudah')
        batch_op.drop_column('progres_sebelum')
