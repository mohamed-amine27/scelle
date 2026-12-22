import { useState, type FormEvent, type ReactNode } from "react";
import { api } from "../api";
import { texteErreur, useDonnees, useTitre } from "../outils";

interface Valeurs {
  adresse_site: string; brevo_cle: boolean; expediteur_email: string; expediteur_nom: string;
  tsa_url: string; tsa_certificats: string; signature_certificats: string;
  s3_seau: string; s3_adresse: string; s3_region: string; s3_identifiant: string; s3_secret: boolean;
  editeur: string; editeur_adresse: string; editeur_contact: string; directeur_publication: string; hebergeur: string;
  proxys_de_confiance: number; double_facteur_obligatoire: boolean; essai_actif: boolean;
  adresse_vue: string; relais: string[]; fichiers_s3: number; fichiers_base: number;
}
interface Champ { nom: keyof Valeurs; texte: string; aide?: string; type?: "email" | "url" | "secret" | "long"; requis?: boolean; choix?: Record<string, string> }
const AUTORITES = {
  "http://timestamp.digicert.com": "DigiCert", "http://timestamp.sectigo.com": "Sectigo",
  "http://timestamp.sectigo.com/qualified": "Sectigo, service annoncé conforme eIDAS", "https://freetsa.org/tsr": "FreeTSA (ajoutez son certificat)",
};

export default function Reglages() {
  useTitre("Réglages");
  const { donnees: v, setDonnees, erreur } = useDonnees<Valeurs>("/admin/reglages");
  if (!v) return erreur ? <p className="erreur" role="alert">{erreur}</p> : <p>Chargement…</p>;
  const section = { v, onMaj: setDonnees };
  return (
    <>
      <h1>Réglages</h1>
      <p>Chaque changement s'applique tout de suite, sans redémarrer. Les clés sont chiffrées et ne sont plus jamais affichées.</p>
      <Section {...section} titre="E-mails" test="courriels" actif={v.brevo_cle && !!v.expediteur_email}
        intro={<>Confirmations d'adresse, mots de passe oubliés et rappels partent par Brevo. Sur <a href="https://app.brevo.com/settings/keys/api" target="_blank" rel="noreferrer">brevo.com</a>, créez une clé API et vérifiez votre adresse d'expéditeur.</>}
        champs={[{ nom: "brevo_cle", texte: "Clé API Brevo", type: "secret", aide: "Commence par xkeysib-" },
          { nom: "expediteur_email", texte: "Adresse d'expéditeur", type: "email", aide: "Vérifiée chez Brevo" },
          { nom: "expediteur_nom", texte: "Nom affiché", aide: "Un nom neutre protège une personne surveillée", requis: true }]} />
      <Section {...section} titre="Date certifiée par un tiers" test="horodatage" actif={!!v.tsa_url}
        intro="Une autorité extérieure date le registre. Même vous, propriétaire du site, ne pouvez alors plus antidater une preuve. Elle reçoit une empreinte, jamais un fichier."
        champs={[{ nom: "tsa_url", texte: "Adresse de l'autorité", type: "url", choix: AUTORITES, aide: "Choisissez dans la liste ou collez une autre adresse. Lisez ses conditions d'usage." },
          { nom: "tsa_certificats", texte: "Certificat de l'autorité (facultatif)", type: "long", aide: "Format PEM, seulement si le test le demande" }]} />
      <Section {...section} titre="Mentions légales" actif={!!v.editeur && !!v.editeur_contact && !!v.hebergeur}
        intro="Ces textes sont publics. Évitez votre adresse personnelle."
        champs={[{ nom: "editeur", texte: "Éditeur" }, { nom: "editeur_contact", texte: "Contact" }, { nom: "editeur_adresse", texte: "Adresse" },
          { nom: "directeur_publication", texte: "Directeur de la publication" }, { nom: "hebergeur", texte: "Hébergeur", aide: "Nom, adresse et téléphone" }]} />
      <Site {...section} />
      <Section {...section} titre="Stockage des fichiers" test="stockage" actif={!!v.s3_seau} facultatif
        intro={<>{v.fichiers_base} fichiers dans la base, {v.fichiers_s3} dans S3. Un stockage compatible S3 libère la base : les fichiers existants y sont déplacés tout seuls. Il ne reçoit que des blocs chiffrés.</>}
        champs={[{ nom: "s3_seau", texte: "Nom du seau" }, { nom: "s3_adresse", texte: "Adresse du service", type: "url", aide: "Vide pour Amazon" }, { nom: "s3_region", texte: "Région" },
          { nom: "s3_identifiant", texte: "Identifiant" }, { nom: "s3_secret", texte: "Clé secrète", type: "secret" }]} />
      <Section {...section} titre="Signature des constats" actif={!!v.signature_certificats} facultatif
        intro="Collez les certificats des autorités acceptées. Un constat signé avec un autre certificat sera refusé. Vide : l'autorité n'est pas contrôlée."
        champs={[{ nom: "signature_certificats", texte: "Certificats des autorités", type: "long", aide: "Format PEM" }]} />
    </>
  );
}

function useEnvoi(onMaj: (v: Valeurs) => void) {
  const [message, setMessage] = useState("");
  const [erreur, setErreur] = useState("");
  const [occupe, setOccupe] = useState(false);
  const agir = async (action: () => Promise<string>) => {
    setMessage(""); setErreur(""); setOccupe(true);
    try { setMessage(await action()); } catch (e) { setErreur(texteErreur(e)); } finally { setOccupe(false); }
  };
  const enregistrer = (corps: Partial<Record<keyof Valeurs, unknown>>) => agir(async () => {
    onMaj(await api.put<Valeurs>("/admin/reglages", corps));
    return "Enregistré.";
  });
  const retour: ReactNode = <>{erreur && <p className="erreur" role="alert">{erreur}</p>}{message && <p className="succes" role="status">{message}</p>}</>;
  return { agir, enregistrer, occupe, retour };
}

function Section({ v, onMaj, titre, intro, champs, test, actif, facultatif }: {
  v: Valeurs; onMaj: (v: Valeurs) => void; titre: string; intro: ReactNode; champs: Champ[]; test?: string; actif: boolean; facultatif?: boolean;
}) {
  const [saisie, setSaisie] = useState<Partial<Record<keyof Valeurs, string>>>({});
  const { agir, enregistrer, occupe, retour } = useEnvoi(onMaj);
  const change = Object.keys(saisie).length > 0;
  const soumettre = (e: FormEvent) => { e.preventDefault(); void enregistrer(saisie).then(() => setSaisie({})); };
  return (
    <form className="carte" onSubmit={soumettre} aria-label={titre}>
      <div className="titre"><h2>{titre}</h2><span className={`statut ${actif ? "actif" : facultatif ? "" : "invite"}`}>{actif ? "Rempli" : facultatif ? "Facultatif" : "À remplir"}</span></div>
      <p>{intro}</p>
      <div className="deux">{champs.map((c) => {
        const actuelle = v[c.nom];
        const commun = {
          value: saisie[c.nom] ?? (c.type === "secret" ? "" : String(actuelle ?? "")), required: c.requis,
          onChange: (e: { target: { value: string } }) => setSaisie({ ...saisie, [c.nom]: e.target.value }),
        };
        return <label key={c.nom} className={c.type === "long" ? "entier" : ""}>{c.texte}{c.aide && <small>{c.aide}</small>}
          {c.type === "long" ? <textarea rows={3} spellCheck={false} placeholder="-----BEGIN CERTIFICATE-----" {...commun} />
            : <input type={c.type === "secret" ? "password" : c.type ?? "text"} autoComplete="off" list={c.choix && `choix-${c.nom}`}
              placeholder={c.type === "secret" && actuelle ? "Enregistrée. Saisissez pour la remplacer." : ""} {...commun} />}
          {c.choix && <datalist id={`choix-${c.nom}`}>{Object.entries(c.choix).map(([adresse, nom]) => <option key={adresse} value={adresse}>{nom}</option>)}</datalist>}</label>;
      })}</div>
      {retour}
      <div className="actions gauche"><button className="principal" disabled={!change || occupe}>Enregistrer</button>
        {test && <button type="button" disabled={occupe || change || !actif} onClick={() => agir(async () => (await api.post<{ message: string }>(`/admin/reglages/tester/${test}`)).message)}>{occupe ? "Un instant…" : "Tester"}</button>}</div>
    </form>
  );
}

function Site({ v, onMaj }: { v: Valeurs; onMaj: (v: Valeurs) => void }) {
  const { enregistrer, occupe, retour } = useEnvoi(onMaj);
  return (
    <section className="carte"><h2>Site et sécurité</h2>
      <label className="case"><input type="checkbox" disabled={occupe} checked={v.double_facteur_obligatoire} onChange={(e) => enregistrer({ double_facteur_obligatoire: e.target.checked })} />
        <span>Imposer la double authentification aux professionnels et à l'administrateur<small>À garder activé si de vraies personnes utilisent le site</small></span></label>
      <label className="case"><input type="checkbox" disabled={occupe} checked={v.essai_actif} onChange={(e) => enregistrer({ essai_actif: e.target.checked })} />
        <span>Proposer « Essayer sans compte »<small>Espace fictif, séparé des vrais comptes et effacé après 24 heures</small></span></label>
      <p>Adresse du site dans les e-mails et les QR codes : <strong>{v.adresse_site}</strong>{v.adresse_site !== location.origin && <> <button className="lien" disabled={occupe} onClick={() => enregistrer({ adresse_site: location.origin })}>Utiliser {location.origin}</button></>}</p>
      <fieldset><legend>Laquelle est l'adresse Internet de votre connexion ?</legend>
        <p><small>Recherchez « mon adresse IP » sur Internet, puis choisissez la même. Un mauvais choix ferait partager la même limite de requêtes à tous les visiteurs.</small></p>
        {v.relais.map((a, i) => <label className="case" key={i}><input type="radio" name="relais" disabled={occupe} checked={v.proxys_de_confiance === i} onChange={() => enregistrer({ proxys_de_confiance: i })} /><span>{a}</span></label>)}</fieldset>
      {retour}</section>
  );
}
