"""stockage S3, limites de requêtes, e-mail confirmé et certificat du signataire"""

import sqlalchemy as sa
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('a_effacer',
    sa.Column('contenu_id', sa.Uuid(), nullable=False),
    sa.Column('apres', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('contenu_id', name=op.f('pk_a_effacer'))
    )
    op.create_index(op.f('ix_a_effacer_apres'), 'a_effacer', ['apres'], unique=False)
    op.create_table('compteurs',
    sa.Column('cle', sa.Text(), nullable=False),
    sa.Column('nombre', sa.Integer(), nullable=False),
    sa.Column('cree_le', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('cle', name=op.f('pk_compteurs'))
    )
    op.add_column('constats', sa.Column('signature_autorite', sa.Text(), nullable=True))
    op.add_column('constats', sa.Column('signature_reconnue', sa.Boolean(), nullable=True))
    op.add_column('contenus', sa.Column('externe', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('contenus', sa.Column('blocs', sa.Integer(), server_default='0', nullable=False))
    op.add_column('liens_mot_de_passe', sa.Column('usage', sa.Text(), server_default='passe', nullable=False))
    op.add_column('utilisateurs', sa.Column('email_confirme', sa.Boolean(), server_default='true', nullable=False))


def downgrade() -> None:
    op.drop_column('utilisateurs', 'email_confirme')
    op.drop_column('liens_mot_de_passe', 'usage')
    op.drop_column('contenus', 'blocs')
    op.drop_column('contenus', 'externe')
    op.drop_column('constats', 'signature_reconnue')
    op.drop_column('constats', 'signature_autorite')
    op.drop_table('compteurs')
    op.drop_index(op.f('ix_a_effacer_apres'), table_name='a_effacer')
    op.drop_table('a_effacer')
