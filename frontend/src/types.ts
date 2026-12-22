export type Role = "declarant" | "association" | "avocat" | "commissaire" | "admin" | "editeur";
export type Nature = "harcelement" | "violences" | "logement" | "travail" | "voisinage" | "arnaque" | "autre";

export interface Personne { id: string; nom: string; role: Role; organisation: string; ville: string }
export interface Moi extends Personne {
  email: string; double_facteur: boolean; codes_restants: number; courriels_actifs: boolean;
  double_facteur_requis: boolean; double_facteur_impose: boolean; email_confirme: boolean; essai: boolean;
}
export interface Options {
  installation: boolean; compte_editeur: boolean; essai: boolean;  courriels: boolean; horodatage: boolean; taille_max_mo: number; cle_capture: string; fichiers_externes: boolean;
  editeur: { nom: string; adresse: string; contact: string; directeur: string; hebergeur: string };
}
export interface Regle { code: string; libelle: string; article: string; depart: string }
export interface Scelle { code: string; sha256: string; taille: number; numero: number; date: string }
export interface Preuve {
  id: string; nom: string; description: string; type_mime: string; capturee_le: string | null; directe: boolean;
  origine: string | null; auteur: Personne; fait_id: string | null; scelle: Scelle;
}
export interface Membre extends Personne { statut: "propose" | "invite" | "actif" | "refuse" | "revoque" }
export interface Fait { id: string; date: string; texte: string; modifiable: boolean }
export interface Echeance {
  id: string; libelle: string; date: string; faite: boolean; jours: number;
  etapes: { texte: string; article: string; date: string }[];
}
export interface Constat {
  id: string; titre: string; observations: string; preuves: string[]; auteur: Personne;
  cree_le: string; scelle: Scelle | null; a_signer: boolean; signataire: string | null;
  signature_autorite: string | null; signature_reconnue: boolean | null;
}
export interface Resume {
  id: string; titre: string; nature: Nature; declarant: string; cree_le: string; preuves: number;
  prochaine_echeance: string | null;
}
export interface Dossier extends Omit<Resume, "preuves"> {
  description: string; mon_role: Role; moi: string; declarant_id: string; equipe: Membre[]; faits: Fait[];
  preuves: Preuve[]; echeances: Echeance[]; constats: Constat[];
}
export interface Attestation {
  code: string; type: "preuve" | "constat"; sha256: string; taille: number; date: string; numero: number;
  registre_fiable: boolean; horodatage: { numero: number; date: string; autorite: string } | null;
}
export interface Message { id: number; auteur: string; role: Role; texte: string; date: string; moi: boolean; piece: { nom: string; taille: number } | null }
export interface Entree {
  numero: number; date: string; action: string; acteur: string; objet: string | null;
  sha256: string | null; empreinte: string; valide: boolean;
}
