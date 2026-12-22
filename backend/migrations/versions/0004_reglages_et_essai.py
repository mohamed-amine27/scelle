"""réglages modifiables dans l'application et espaces d'essai"""

import sqlalchemy as sa
from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('reglages',
    sa.Column('cle', sa.Text(), nullable=False),
    sa.Column('valeur', sa.LargeBinary(), nullable=False),
    sa.PrimaryKeyConstraint('cle', name=op.f('pk_reglages'))
    )
    op.add_column('utilisateurs', sa.Column('essai_id', sa.Uuid(), nullable=True))
    op.add_column('utilisateurs', sa.Column('essai_expire', sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f('ix_utilisateurs_essai_id'), 'utilisateurs', ['essai_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_utilisateurs_essai_id'), table_name='utilisateurs')
    op.drop_column('utilisateurs', 'essai_expire')
    op.drop_column('utilisateurs', 'essai_id')
    op.drop_table('reglages')
