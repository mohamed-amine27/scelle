"""tables initiales"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
revision = '0001'
down_revision = None
branch_labels = None
depends_on = None

# Première protection du registre : PostgreSQL refuse de modifier ou d'effacer une ligne.
# Un administrateur de la base peut désactiver ce déclencheur ; la signature le démasque alors.
PROTECTION = """
CREATE FUNCTION refuser_modification() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Le registre ne se modifie pas';
END $$;
CREATE TRIGGER registre_protege BEFORE UPDATE OR DELETE OR TRUNCATE ON registre
    FOR EACH STATEMENT EXECUTE FUNCTION refuser_modification();
"""


def upgrade() -> None:
    op.create_table('contenus',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('donnees', sa.LargeBinary(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_contenus'))
    )
    op.create_table('registre',
    sa.Column('numero', sa.BigInteger(), autoincrement=False, nullable=False),
    sa.Column('date', sa.DateTime(timezone=True), nullable=False),
    sa.Column('action', sa.Text(), nullable=False),
    sa.Column('dossier', sa.Uuid(), nullable=True),
    sa.Column('objet', sa.Uuid(), nullable=True),
    sa.Column('acteur', sa.Uuid(), nullable=True),
    sa.Column('sha256', sa.Text(), nullable=True),
    sa.Column('precedent', sa.Text(), nullable=False),
    sa.Column('empreinte', sa.Text(), nullable=False),
    sa.Column('signature', sa.Text(), nullable=False),
    sa.PrimaryKeyConstraint('numero', name=op.f('pk_registre'))
    )
    op.create_index(op.f('ix_registre_dossier_numero'), 'registre', ['dossier', 'numero'], unique=False)
    op.create_table('scelles',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('code', sa.Text(), nullable=False),
    sa.Column('type', sa.Text(), nullable=False),
    sa.Column('sha256', sa.Text(), nullable=False),
    sa.Column('taille', sa.BigInteger(), nullable=False),
    sa.Column('entree', sa.BigInteger(), nullable=False),
    sa.Column('date', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("type IN ('preuve', 'constat')", name=op.f('ck_scelles_type')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_scelles')),
    sa.UniqueConstraint('code', name=op.f('uq_scelles_code')),
    sa.UniqueConstraint('entree', name=op.f('uq_scelles_entree'))
    )
    op.create_index(op.f('ix_scelles_sha256'), 'scelles', ['sha256'], unique=False)
    op.create_table('tentatives',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('email', sa.Text(), nullable=False),
    sa.Column('date', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_tentatives'))
    )
    op.create_index(op.f('ix_tentatives_email_date'), 'tentatives', ['email', 'date'], unique=False)
    op.create_table('utilisateurs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('nom', sa.Text(), nullable=False),
    sa.Column('email', sa.Text(), nullable=False),
    sa.Column('mot_de_passe', sa.Text(), nullable=False),
    sa.Column('role', sa.Text(), nullable=False),
    sa.Column('organisation', sa.Text(), nullable=False),
    sa.Column('ville', sa.Text(), nullable=False),
    sa.Column('actif', sa.Boolean(), nullable=False),
    sa.Column('cree_le', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("role IN ('declarant', 'association', 'avocat', 'commissaire', 'admin')", name=op.f('ck_utilisateurs_role')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_utilisateurs')),
    sa.UniqueConstraint('email', name=op.f('uq_utilisateurs_email'))
    )
    op.create_table('dossiers',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('declarant_id', sa.Uuid(), nullable=False),
    sa.Column('titre', sa.LargeBinary(), nullable=False),
    sa.Column('nature', sa.Text(), nullable=False),
    sa.Column('description', sa.LargeBinary(), nullable=False),
    sa.Column('cree_le', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("nature IN ('harcelement', 'violences', 'logement', 'travail', 'voisinage', 'arnaque', 'autre')", name=op.f('ck_dossiers_nature')),
    sa.ForeignKeyConstraint(['declarant_id'], ['utilisateurs.id'], name=op.f('fk_dossiers_declarant_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_dossiers'))
    )
    op.create_index(op.f('ix_dossiers_declarant_id'), 'dossiers', ['declarant_id'], unique=False)
    op.create_table('acces',
    sa.Column('dossier_id', sa.Uuid(), nullable=False),
    sa.Column('utilisateur_id', sa.Uuid(), nullable=False),
    sa.Column('statut', sa.Text(), nullable=False),
    sa.Column('propose_par', sa.Uuid(), nullable=True),
    sa.Column('cree_le', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("statut IN ('propose', 'invite', 'actif', 'refuse', 'revoque')", name=op.f('ck_acces_statut')),
    sa.ForeignKeyConstraint(['dossier_id'], ['dossiers.id'], name=op.f('fk_acces_dossier_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['propose_par'], ['utilisateurs.id'], name=op.f('fk_acces_propose_par'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['utilisateur_id'], ['utilisateurs.id'], name=op.f('fk_acces_utilisateur_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('dossier_id', 'utilisateur_id', name=op.f('pk_acces'))
    )
    op.create_index(op.f('ix_acces_utilisateur_id'), 'acces', ['utilisateur_id'], unique=False)
    op.create_table('constats',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('dossier_id', sa.Uuid(), nullable=False),
    sa.Column('auteur_id', sa.Uuid(), nullable=False),
    sa.Column('titre', sa.LargeBinary(), nullable=False),
    sa.Column('observations', sa.LargeBinary(), nullable=False),
    sa.Column('preuves', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('contenu_id', sa.Uuid(), nullable=True),
    sa.Column('scelle_id', sa.Uuid(), nullable=True),
    sa.Column('cree_le', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['auteur_id'], ['utilisateurs.id'], name=op.f('fk_constats_auteur_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['contenu_id'], ['contenus.id'], name=op.f('fk_constats_contenu_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['dossier_id'], ['dossiers.id'], name=op.f('fk_constats_dossier_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['scelle_id'], ['scelles.id'], name=op.f('fk_constats_scelle_id'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_constats'))
    )
    op.create_index(op.f('ix_constats_dossier_id'), 'constats', ['dossier_id'], unique=False)
    op.create_table('echeances',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('dossier_id', sa.Uuid(), nullable=False),
    sa.Column('auteur_id', sa.Uuid(), nullable=False),
    sa.Column('libelle', sa.LargeBinary(), nullable=False),
    sa.Column('date', sa.Date(), nullable=False),
    sa.Column('etapes', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('faite', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['auteur_id'], ['utilisateurs.id'], name=op.f('fk_echeances_auteur_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['dossier_id'], ['dossiers.id'], name=op.f('fk_echeances_dossier_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_echeances'))
    )
    op.create_index(op.f('ix_echeances_dossier_id'), 'echeances', ['dossier_id'], unique=False)
    op.create_table('faits',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('dossier_id', sa.Uuid(), nullable=False),
    sa.Column('auteur_id', sa.Uuid(), nullable=False),
    sa.Column('date', sa.Date(), nullable=False),
    sa.Column('texte', sa.LargeBinary(), nullable=False),
    sa.Column('cree_le', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['auteur_id'], ['utilisateurs.id'], name=op.f('fk_faits_auteur_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['dossier_id'], ['dossiers.id'], name=op.f('fk_faits_dossier_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_faits'))
    )
    op.create_index(op.f('ix_faits_dossier_id'), 'faits', ['dossier_id'], unique=False)
    op.create_table('messages',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('dossier_id', sa.Uuid(), nullable=False),
    sa.Column('canal', sa.Uuid(), nullable=True),
    sa.Column('auteur_id', sa.Uuid(), nullable=False),
    sa.Column('texte', sa.LargeBinary(), nullable=False),
    sa.Column('date', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['auteur_id'], ['utilisateurs.id'], name=op.f('fk_messages_auteur_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['canal'], ['utilisateurs.id'], name=op.f('fk_messages_canal'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['dossier_id'], ['dossiers.id'], name=op.f('fk_messages_dossier_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_messages'))
    )
    op.create_index(op.f('ix_messages_dossier_id_canal_id'), 'messages', ['dossier_id', 'canal', 'id'], unique=False)
    op.create_table('preuves',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('dossier_id', sa.Uuid(), nullable=False),
    sa.Column('auteur_id', sa.Uuid(), nullable=False),
    sa.Column('fait_id', sa.Uuid(), nullable=True),
    sa.Column('cle_envoi', sa.Uuid(), nullable=False),
    sa.Column('nom', sa.LargeBinary(), nullable=False),
    sa.Column('description', sa.LargeBinary(), nullable=False),
    sa.Column('type_mime', sa.Text(), nullable=False),
    sa.Column('capturee_le', sa.DateTime(timezone=True), nullable=True),
    sa.Column('origine', sa.LargeBinary(), nullable=True),
    sa.Column('contenu_id', sa.Uuid(), nullable=False),
    sa.Column('scelle_id', sa.Uuid(), nullable=False),
    sa.Column('cree_le', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['auteur_id'], ['utilisateurs.id'], name=op.f('fk_preuves_auteur_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['contenu_id'], ['contenus.id'], name=op.f('fk_preuves_contenu_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['dossier_id'], ['dossiers.id'], name=op.f('fk_preuves_dossier_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['fait_id'], ['faits.id'], name=op.f('fk_preuves_fait_id'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['scelle_id'], ['scelles.id'], name=op.f('fk_preuves_scelle_id'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_preuves')),
    sa.UniqueConstraint('dossier_id', 'cle_envoi', name=op.f('uq_preuves_dossier_id_cle_envoi'))
    )
    op.create_index(op.f('ix_preuves_dossier_id'), 'preuves', ['dossier_id'], unique=False)
    op.create_index(op.f('ix_preuves_fait_id'), 'preuves', ['fait_id'], unique=False)
    op.execute(PROTECTION)


def downgrade() -> None:
    op.drop_index(op.f('ix_preuves_fait_id'), table_name='preuves')
    op.drop_index(op.f('ix_preuves_dossier_id'), table_name='preuves')
    op.drop_table('preuves')
    op.drop_index(op.f('ix_messages_dossier_id_canal_id'), table_name='messages')
    op.drop_table('messages')
    op.drop_index(op.f('ix_faits_dossier_id'), table_name='faits')
    op.drop_table('faits')
    op.drop_index(op.f('ix_echeances_dossier_id'), table_name='echeances')
    op.drop_table('echeances')
    op.drop_index(op.f('ix_constats_dossier_id'), table_name='constats')
    op.drop_table('constats')
    op.drop_index(op.f('ix_acces_utilisateur_id'), table_name='acces')
    op.drop_table('acces')
    op.drop_index(op.f('ix_dossiers_declarant_id'), table_name='dossiers')
    op.drop_table('dossiers')
    op.drop_table('utilisateurs')
    op.drop_index(op.f('ix_tentatives_email_date'), table_name='tentatives')
    op.drop_table('tentatives')
    op.drop_index(op.f('ix_scelles_sha256'), table_name='scelles')
    op.drop_table('scelles')
    op.drop_index(op.f('ix_registre_dossier_numero'), table_name='registre')
    op.drop_table('registre')
    op.drop_table('contenus')
    op.execute('DROP FUNCTION refuser_modification')
