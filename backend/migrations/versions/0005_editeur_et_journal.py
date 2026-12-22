"""rôle éditeur et journal des actions sur les administrateurs"""

import sqlalchemy as sa
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None

ANCIENS = "'declarant', 'association', 'avocat', 'commissaire', 'admin'"


def upgrade() -> None:
    op.drop_constraint('role', 'utilisateurs', type_='check')
    op.create_check_constraint('role', 'utilisateurs', f"role IN ({ANCIENS}, 'editeur')")
    op.create_table('journal',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('date', sa.DateTime(timezone=True), nullable=False),
    sa.Column('auteur', sa.Text(), nullable=False),
    sa.Column('action', sa.Text(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_journal'))
    )
    op.create_index(op.f('ix_journal_date'), 'journal', ['date'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_journal_date'), table_name='journal')
    op.drop_table('journal')
    op.execute("DELETE FROM utilisateurs WHERE role = 'editeur'")
    op.drop_constraint('role', 'utilisateurs', type_='check')
    op.create_check_constraint('role', 'utilisateurs', f"role IN ({ANCIENS})")
