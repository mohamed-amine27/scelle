"""comptes complets, grands fichiers, horodatage, notifications et e-mails"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('ancres',
    sa.Column('numero', sa.BigInteger(), autoincrement=False, nullable=False),
    sa.Column('empreinte', sa.Text(), nullable=False),
    sa.Column('date', sa.DateTime(timezone=True), nullable=False),
    sa.Column('autorite', sa.Text(), nullable=False),
    sa.Column('jeton', sa.LargeBinary(), nullable=False),
    sa.PrimaryKeyConstraint('numero', name=op.f('pk_ancres'))
    )
    op.create_table('courriels',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('destinataire', sa.Text(), nullable=False),
    sa.Column('sujet', sa.Text(), nullable=False),
    sa.Column('corps', sa.LargeBinary(), nullable=True),
    sa.Column('essais', sa.Integer(), nullable=False),
    sa.Column('prochain_essai', sa.DateTime(timezone=True), nullable=False),
    sa.Column('envoye_le', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_courriels'))
    )
    op.create_index(op.f('ix_courriels_envoye_le_prochain_essai'), 'courriels', ['envoye_le', 'prochain_essai'], unique=False)
    op.create_table('liens_mot_de_passe',
    sa.Column('empreinte', sa.Text(), nullable=False),
    sa.Column('utilisateur_id', sa.Uuid(), nullable=False),
    sa.Column('expire_le', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['utilisateur_id'], ['utilisateurs.id'], name=op.f('fk_liens_mot_de_passe_utilisateur_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('empreinte', name=op.f('pk_liens_mot_de_passe'))
    )
    op.create_index(op.f('ix_liens_mot_de_passe_utilisateur_id'), 'liens_mot_de_passe', ['utilisateur_id'], unique=False)
    op.create_table('morceaux',
    sa.Column('contenu_id', sa.Uuid(), nullable=False),
    sa.Column('rang', sa.Integer(), autoincrement=False, nullable=False),
    sa.Column('donnees', sa.LargeBinary(), nullable=False),
    sa.ForeignKeyConstraint(['contenu_id'], ['contenus.id'], name=op.f('fk_morceaux_contenu_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('contenu_id', 'rang', name=op.f('pk_morceaux'))
    )
    op.create_table('notifications',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('utilisateur_id', sa.Uuid(), nullable=False),
    sa.Column('dossier_id', sa.Uuid(), nullable=True),
    sa.Column('type', sa.Text(), nullable=False),
    sa.Column('date', sa.DateTime(timezone=True), nullable=False),
    sa.Column('lue', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['dossier_id'], ['dossiers.id'], name=op.f('fk_notifications_dossier_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['utilisateur_id'], ['utilisateurs.id'], name=op.f('fk_notifications_utilisateur_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_notifications'))
    )
    op.create_index(op.f('ix_notifications_dossier_id'), 'notifications', ['dossier_id'], unique=False)
    op.create_index(op.f('ix_notifications_utilisateur_id_lue'), 'notifications', ['utilisateur_id', 'lue'], unique=False)
    op.create_table('rappels',
    sa.Column('echeance_id', sa.Uuid(), nullable=False),
    sa.Column('palier', sa.Integer(), autoincrement=False, nullable=False),
    sa.ForeignKeyConstraint(['echeance_id'], ['echeances.id'], name=op.f('fk_rappels_echeance_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('echeance_id', 'palier', name=op.f('pk_rappels'))
    )
    op.add_column('constats', sa.Column('a_signer_id', sa.Uuid(), nullable=True))
    op.add_column('constats', sa.Column('code_prevu', sa.Text(), nullable=True))
    op.add_column('constats', sa.Column('signataire', sa.Text(), nullable=True))
    op.create_foreign_key(op.f('fk_constats_a_signer_id'), 'constats', 'contenus', ['a_signer_id'], ['id'], ondelete='RESTRICT')
    op.alter_column('contenus', 'donnees',
               existing_type=postgresql.BYTEA(),
               nullable=True)
    op.add_column('messages', sa.Column('piece_id', sa.Uuid(), nullable=True))
    op.add_column('messages', sa.Column('piece_nom', sa.LargeBinary(), nullable=True))
    op.add_column('messages', sa.Column('piece_taille', sa.BigInteger(), nullable=True))
    op.create_foreign_key(op.f('fk_messages_piece_id'), 'messages', 'contenus', ['piece_id'], ['id'], ondelete='RESTRICT')
    op.add_column('preuves', sa.Column('directe', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('utilisateurs', sa.Column('valide', sa.Boolean(), server_default='true', nullable=False))
    op.add_column('utilisateurs', sa.Column('numero_pro', sa.Text(), server_default='', nullable=False))
    op.add_column('utilisateurs', sa.Column('version_session', sa.Integer(), server_default='0', nullable=False))
    op.add_column('utilisateurs', sa.Column('totp_secret', sa.LargeBinary(), nullable=True))
    op.add_column('utilisateurs', sa.Column('totp_actif', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('utilisateurs', sa.Column('totp_dernier', sa.BigInteger(), server_default='0', nullable=False))
    op.add_column('utilisateurs', sa.Column('codes_secours', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False))
    op.add_column('utilisateurs', sa.Column('courriels_actifs', sa.Boolean(), server_default='false', nullable=False))


def downgrade() -> None:
    op.drop_column('utilisateurs', 'courriels_actifs')
    op.drop_column('utilisateurs', 'codes_secours')
    op.drop_column('utilisateurs', 'totp_dernier')
    op.drop_column('utilisateurs', 'totp_actif')
    op.drop_column('utilisateurs', 'totp_secret')
    op.drop_column('utilisateurs', 'version_session')
    op.drop_column('utilisateurs', 'numero_pro')
    op.drop_column('utilisateurs', 'valide')
    op.drop_column('preuves', 'directe')
    op.drop_constraint(op.f('fk_messages_piece_id'), 'messages', type_='foreignkey')
    op.drop_column('messages', 'piece_taille')
    op.drop_column('messages', 'piece_nom')
    op.drop_column('messages', 'piece_id')
    op.alter_column('contenus', 'donnees',
               existing_type=postgresql.BYTEA(),
               nullable=False)
    op.drop_constraint(op.f('fk_constats_a_signer_id'), 'constats', type_='foreignkey')
    op.drop_column('constats', 'signataire')
    op.drop_column('constats', 'code_prevu')
    op.drop_column('constats', 'a_signer_id')
    op.drop_table('rappels')
    op.drop_index(op.f('ix_notifications_utilisateur_id_lue'), table_name='notifications')
    op.drop_index(op.f('ix_notifications_dossier_id'), table_name='notifications')
    op.drop_table('notifications')
    op.drop_table('morceaux')
    op.drop_index(op.f('ix_liens_mot_de_passe_utilisateur_id'), table_name='liens_mot_de_passe')
    op.drop_table('liens_mot_de_passe')
    op.drop_index(op.f('ix_courriels_envoye_le_prochain_essai'), table_name='courriels')
    op.drop_table('courriels')
    op.drop_table('ancres')
