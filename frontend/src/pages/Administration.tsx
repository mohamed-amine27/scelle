import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, telecharger } from "../api";
import { Administrateurs } from "../composants/Administrateurs";
import { Fenetre } from "../composants/Confirmation";
import { Hachage } from "../composants/Empreinte";
import { instant, ROLES, texteErreur, useDonnees, useTempsReel, useTitre } from "../outils";
import type { Options, Personne } from "../types";

interface Pro extends Personne { email: string; actif: boolean; invitation: boolean; double_facteur: boolean }
interface Point { numero: number; empreinte: string; date: string; signature: string; cle_publique: string }
interface Etat {
  proxy_a_regler: boolean; essais: number; derniere_sauvegarde: string; adresse_vue: string; stockage_externe: boolean; point_de_controle: Point | null; dossiers: number; preuves: number;
  horodatage: { actif: boolean; dernier: { numero: number; date: string; autorite: string } | null };
  courriels: { actifs: boolean; en_attente: number; en_echec: number };
}
interface Controle { horodatages: number; total: number; intact: boolean; anomalies: { numero: number | null; motif: string }[] }
const VIDE = { nom: "", email: "", role: "avocat", organisation: "", ville: "" };

export default function Administration() {
  useTitre("Administration");
  const registre = useDonnees<Etat>("/admin/registre");
  const pros = useDonnees<Pro[]>("/admin/professionnels");
  const [controle, setControle] = useState<Controle | null>(null);
  const [champs, setChamps] = useState(VIDE);
  const [erreur, setErreur] = useState("");
  const [enCours, setEnCours] = useState(false);
  const [succes, setSucces] = useState("");
  useTempsReel(() => void pros.recharger());
  const point = registre.donnees?.point_de_controle;
  const champ = (nom: keyof typeof VIDE) => ({ value: champs[nom], required: true, onChange: (e: { target: { value: string } }) => setChamps({ ...champs, [nom]: e.target.value }) });
  const agir = async (action: () => Promise<void>) => { setErreur(""); setSucces(""); try { await action(); } catch (e) { setErreur(texteErreur(e)); } };

  const controler = (attendu?: unknown) => agir(async () => {
    setEnCours(true);
    try { setControle(await api.post<Controle>("/admin/registre/controle", attendu)); } finally { setEnCours(false); }
  });
  const comparer = (fichier?: File) => agir(async () => {
    if (!fichier) return;
    let lu: Partial<Point>;
    try { lu = JSON.parse(await fichier.text()); } catch { throw new Error("Ce fichier n'est pas un point de contrôle."); }
    await controler({ numero: lu.numero, empreinte: lu.empreinte });
  });
  function exporter() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(point, null, 2)], { type: "application/json" }));
    Object.assign(document.createElement("a"), { href: url, download: `point_de_controle_${point?.numero}.json` }).click();
    URL.revokeObjectURL(url);
  }
  const ajouter = (e: FormEvent) => { e.preventDefault(); void agir(async () => { await api.post("/admin/professionnels", champs); setSucces(`Invitation envoyée à ${champs.email}.`); setChamps(VIDE); await pros.recharger(); }); };
  const reinviter = (p: Pro) => agir(async () => { await api.post(`/admin/professionnels/${p.id}/invitation`); setSucces(`Nouvelle invitation envoyée à ${p.email}.`); });

  return (
    <>
      <h1>Administration</h1>
      {(erreur || registre.erreur) && <p className="erreur" role="alert">{erreur || registre.erreur}</p>}
      {registre.donnees && <MiseEnRoute e={registre.donnees} />}
      <section className="carte">
        <h2>Registre</h2>
        <p>{point ? <>{point.numero} entrées, dernière le {instant(point.date)}. {registre.donnees?.dossiers} dossiers et {registre.donnees?.preuves} preuves, dont vous ne voyez pas le contenu. {registre.donnees?.essais ?? 0} essais en cours.</> : "Le registre est encore vide."}</p>
        {point && <Hachage valeur={point.empreinte} />}
        <div className="actions gauche">
          <button className="principal" disabled={enCours} onClick={() => controler()}>{enCours ? "Contrôle en cours…" : "Contrôler le registre"}</button>
          <button disabled={!point} onClick={exporter}>Enregistrer un point de contrôle</button>
          <label className="bouton fichier">Comparer avec un point enregistré<input type="file" accept=".json" onChange={(e) => { void comparer(e.target.files?.[0]); e.target.value = ""; }} /></label>
        </div>
        <p><small>Gardez un point de contrôle hors du serveur : il révèle la suppression des dernières lignes.</small></p>
        {controle && <div className={`resultat ${controle.intact ? "intact" : "modifie"}`} role="status">
          <p className="verdict">{controle.intact ? "Registre intact" : "Registre falsifié"}</p>
          <p>{controle.total} entrées relues, signature par signature{controle.horodatages > 0 && `. Horodatages extérieurs contrôlés : ${controle.horodatages}`}.</p>
          {controle.anomalies.length > 0 && <ul>{controle.anomalies.map((a, i) => <li key={i}>{a.numero !== null && <strong>Entrée n° {a.numero} : </strong>}{a.motif}</li>)}</ul>}
        </div>}
      </section>
      <Administrateurs editeur={false} />
      <Sauvegarde derniere={registre.donnees?.derniere_sauvegarde ?? ""} onFaite={() => void registre.recharger()} />
      <section className="carte">
        <h2>Professionnels</h2>
        {pros.donnees?.length === 0 && <p className="vide">Aucun professionnel. Ajoutez le premier ci-dessous.</p>}
        <ul className="liste plate">{pros.donnees?.map((p) => (
          <li key={p.id}><span><strong>{p.nom}</strong><small>{ROLES[p.role]}, {p.organisation}, {p.ville}</small></span><span>{p.email}<small>{p.invitation ? "Invitation envoyée, mot de passe pas encore choisi" : p.double_facteur ? "Double authentification active" : "Sans double authentification"}</small></span>
            <span className="actions">{p.invitation && <button onClick={() => void reinviter(p)}>Renvoyer l'invitation</button>}{p.double_facteur && <button onClick={() => { if (confirm(`Avez-vous vérifié l'identité de ${p.nom} ? Sa double authentification sera retirée.`)) void agir(async () => { await api.post(`/admin/professionnels/${p.id}/telephone-perdu`); await pros.recharger(); }); }}>Téléphone perdu</button>}
            <button onClick={() => agir(async () => { await api.patch(`/admin/professionnels/${p.id}`, { actif: !p.actif }); await pros.recharger(); })}>{p.actif ? "Désactiver" : "Réactiver"}</button></span></li>))}</ul>
        <form onSubmit={ajouter} className="ajout">
          <h3>Inviter un professionnel</h3><p><small>Vérifiez d'abord sa qualité auprès de son barreau, de sa chambre ou de son association. La personne reçoit son compte par e-mail et choisit elle-même son mot de passe.</small></p>
          <div className="deux">
            <label>Nom<input maxLength={120} {...champ("nom")} /></label>
            <label>Rôle<select {...champ("role")}><option value="avocat">Avocat</option><option value="commissaire">Commissaire de justice</option><option value="association">Association</option></select></label>
            <label>Structure<input maxLength={160} {...champ("organisation")} /></label>
            <label>Ville<input maxLength={120} {...champ("ville")} /></label>
            <label>E-mail<input type="email" {...champ("email")} /></label>
          </div>
          {succes && <p className="succes" role="status">{succes}</p>}
          <div className="actions"><button className="principal">Envoyer l'invitation</button></div>
        </form>
      </section>
    </>
  );
}

/** Ce qui reste à faire pour un vrai site. Disparaît quand tout est en place. */
function MiseEnRoute({ e }: { e: Etat }) {
  const { donnees: options } = useDonnees<Options>("/public/options");
  if (!options) return null;
  const semaine = 7 * 24 * 3600 * 1000;
  const reste = [
    !e.courriels.actifs && <><Link to="/reglages">Activer les e-mails</Link> : sans eux, personne ne peut retrouver son mot de passe.</>,
    !e.horodatage.actif && <><Link to="/reglages">Choisir une autorité d'horodatage</Link> : elle rend impossible de tricher sur les dates.</>,
    !(options.editeur.nom && options.editeur.contact && options.editeur.hebergeur) && <><Link to="/reglages">Remplir les mentions légales</Link>.</>,
    e.proxy_a_regler && <><Link to="/reglages">Indiquer votre adresse Internet</Link>, dans « Site et sécurité » : les limites contre les abus en dépendent.</>,
    (!e.derniere_sauvegarde || Date.now() - Date.parse(e.derniere_sauvegarde) > semaine) && <>Télécharger une sauvegarde, plus bas sur cette page : la dernière date de plus de 7 jours, ou n'existe pas.</>,
  ].filter(Boolean);
  return (
    <>
      {reste.length > 0 && <section className="carte invitation"><div><h2>À faire</h2><ul className="etapes">{reste.map((x, i) => <li key={i}>{x}</li>)}</ul></div></section>}
      {e.courriels.en_echec > 0 && <p className="erreur" role="alert">E-mails refusés à l'envoi : {e.courriels.en_echec}. Ouvrez <Link to="/reglages">Réglages</Link>, puis touchez « Tester » pour voir la raison.</p>}
      {e.horodatage.dernier && <p><small>Dernière date certifiée : {instant(e.horodatage.dernier.date)}, par {e.horodatage.dernier.autorite}, jusqu'à l'entrée n° {e.horodatage.dernier.numero}.</small></p>}
    </>
  );
}

function Sauvegarde({ derniere, onFaite }: { derniere: string; onFaite: () => void }) {
  const [demande, setDemande] = useState(false);
  const [passe, setPasse] = useState("");
  const [message, setMessage] = useState("");
  const [erreur, setErreur] = useState("");
  const [occupe, setOccupe] = useState(false);
  const agir = async (action: () => Promise<string>) => {
    setErreur(""); setMessage(""); setOccupe(true);
    try { setMessage(await action()); } catch (e) { setErreur(texteErreur(e)); } finally { setOccupe(false); }
  };
  const creer = (e: FormEvent) => {
    e.preventDefault(); setDemande(false);
    void agir(async () => {
      await telecharger("/admin/sauvegarde", `scelle_${new Date().toLocaleDateString("sv-SE")}.sauvegarde`, { mot_de_passe: passe });
      setPasse(""); onFaite();
      return "Sauvegarde téléchargée. Gardez-la hors de ce serveur.";
    });
  };
  const controler = (fichier?: File) => fichier && agir(async () => {
    const corps = new FormData();
    corps.append("fichier", fichier);
    const r = await api.post<{ date: string; entrees: number; comptes: number; dossiers: number; preuves: number }>("/admin/sauvegarde/controle", corps);
    return `Sauvegarde valable, du ${instant(r.date)} : ${r.comptes} comptes, ${r.dossiers} dossiers, ${r.preuves} preuves et ${r.entrees} entrées du registre.`;
  });
  return (
    <section className="carte"><h2>Sauvegarde</h2>
      <p>{derniere ? `Dernière sauvegarde le ${instant(derniere)}.` : "Aucune sauvegarde pour le moment."} Le fichier est chiffré.</p>
      {erreur && <p className="erreur" role="alert">{erreur}</p>}{message && <p className="succes" role="status">{message}</p>}
      <div className="actions gauche"><button className="principal" disabled={occupe} onClick={() => setDemande(true)}>{occupe ? "Un instant…" : "Sauvegarder maintenant"}</button>
        <label className="bouton fichier">Contrôler une sauvegarde<input type="file" disabled={occupe} onChange={(e) => { void controler(e.target.files?.[0]); e.target.value = ""; }} /></label></div>
      <p><small>Pour restaurer : ouvrez un site neuf avec la même CLE_CHIFFREMENT et la même CLE_SIGNATURE, puis choisissez « J'ai une sauvegarde ». Copiez ces deux clés hors de l'hébergeur : sans elles, la sauvegarde est illisible.</small></p>
      {demande && <Fenetre titre="Sauvegarder" onFermer={() => setDemande(false)}><form className="pile" onSubmit={creer}>
        <label>Votre mot de passe<input type="password" required autoFocus autoComplete="current-password" value={passe} onChange={(e) => setPasse(e.target.value)} /></label>
        <div className="actions"><button type="button" onClick={() => setDemande(false)}>Annuler</button><button className="principal">Télécharger</button></div></form></Fenetre>}
    </section>
  );
}
