import { useState, type FormEvent } from "react";
import { Link, Navigate } from "react-router-dom";
import { api } from "../api";
import { Marque } from "../App";
import { texteErreur, useDonnees, useTitre } from "../outils";
import type { Options } from "../types";

type Mode = "creer" | "restaurer" | "recuperer";
const VIDE = { code: "", nom: "", email: "", mot_de_passe: "", brevo_cle: "", expediteur_email: "", expediteur_nom: "Votre espace" };
const TITRES: Record<Mode, string> = { creer: "Créer le compte éditeur", restaurer: "Restaurer une sauvegarde", recuperer: "Récupérer l'accès éditeur" };
const BOUTONS: Record<Mode, string> = { creer: "Envoyer mon lien de connexion", restaurer: "Restaurer", recuperer: "Retrouver l'accès" };

/** Réservé à l'éditeur du service : le code se lit chez l'hébergeur, que les clients ne voient jamais. */
export default function Installation({ onConnexion }: { onConnexion: (jeton: string) => void }) {
  useTitre("Installation");
  const { donnees: options, recharger } = useDonnees<Options>("/public/options");
  const [choix, setChoix] = useState<Mode>("creer");
  const [champs, setChamps] = useState(VIDE);
  const [fichier, setFichier] = useState<File | null>(null);
  const [envoi, setEnvoi] = useState(false);
  const [erreur, setErreur] = useState("");
  const [restaure, setRestaure] = useState<{ entrees: number; fichiers: number } | null>(null);
  const [envoyeA, setEnvoyeA] = useState("");
  if (!options) return <main className="acces"><p>Chargement…</p></main>;
  // Site neuf : créer ou restaurer. Site plus ancien sans éditeur : créer. Sinon : secours de l'éditeur.
  const mode: Mode = options.installation ? choix : options.compte_editeur ? "recuperer" : "creer";
  const reglerCourriels = mode === "creer" && !options.courriels;
  const champ = (nom: keyof typeof VIDE) => ({ value: champs[nom], required: true, onChange: (e: { target: { value: string } }) => setChamps({ ...champs, [nom]: e.target.value }) });

  async function soumettre(e: FormEvent) {
    e.preventDefault(); setErreur(""); setEnvoi(true);
    try {
      if (mode === "restaurer" && fichier) {
        const corps = new FormData();
        corps.append("code", champs.code); corps.append("adresse_site", location.origin); corps.append("fichier", fichier);
        setRestaure(await api.post("/installation/restaurer", corps));
        await recharger();
      } else if (mode === "recuperer") {
        const { access_token } = await api.post<{ access_token: string }>("/installation/recuperer", { code: champs.code, email: champs.email, mot_de_passe: champs.mot_de_passe });
        onConnexion(access_token);
      } else {
        const { mot_de_passe: _, ...reste } = champs;
        const corps = reglerCourriels ? reste : { code: champs.code, nom: champs.nom, email: champs.email };
        const { email } = await api.post<{ email: string }>("/installation", { ...corps, adresse_site: location.origin });
        setEnvoyeA(email); setChamps(VIDE);
        await recharger();
      }
    } catch (err) { setErreur(texteErreur(err)); } finally { setEnvoi(false); }
  }
  if (restaure) return (
    <main className="acces"><Marque /><section className="carte" role="status"><h1>Sauvegarde restaurée</h1>
      <p>{restaure.entrees} entrées du registre et {restaure.fichiers} fichiers relus : tout est intact.</p>
      <Link className="bouton principal" to="/connexion">Se connecter</Link></section></main>);
  if (envoyeA) return (
    <main className="acces"><Marque /><section className="carte" role="status"><h1>Invitation envoyée</h1>
      <p>Un e-mail vient de partir vers <strong>{envoyeA}</strong>. Le lien qu'il contient sert à choisir le mot de passe, pendant 7 jours.</p>
      <p><small>Rien reçu ? Regardez dans les indésirables. Si l'adresse d'expéditeur est en @gmail.com, Brevo la remplace par une autre.</small></p>
      <button className="bouton" onClick={() => setEnvoyeA("")}>Retour</button></section></main>);
  return (
    <main className="acces">
      <Link to="/"><Marque /></Link>
      <form className="carte" onSubmit={soumettre}>
        <h1>{TITRES[mode]}</h1>
        {options.installation && <div className="canaux" role="group" aria-label="Type d'installation">
          <button type="button" aria-pressed={mode === "creer"} onClick={() => setChoix("creer")}>Nouveau site</button>
          <button type="button" aria-pressed={mode === "restaurer"} onClick={() => setChoix("restaurer")}>J'ai une sauvegarde</button></div>}
        {mode === "recuperer" && <p>Réservé à l'éditeur du service : choisit un nouveau mot de passe et retire la double authentification perdue. Un administrateur, lui, demande à l'éditeur de le débloquer.</p>}
        {mode === "creer" && <p>Le compte éditeur est le vôtre, celui du fournisseur du service. Depuis sa console, vous inviterez les administrateurs de vos clients ; ils n'auront jamais besoin de ce code. {reglerCourriels && <>Réglez d'abord l'envoi des e-mails : sur <a href="https://app.brevo.com/settings/keys/api" target="_blank" rel="noreferrer">brevo.com</a>, créez une clé API et vérifiez votre adresse d'expéditeur.</>}</p>}
        <label>Code d'installation<small>Chez votre hébergeur, onglet Environment : CODE_INSTALLATION</small><input type="password" autoComplete="off" {...champ("code")} /></label>
        {mode === "creer" && <label>Votre nom<input maxLength={120} autoComplete="name" {...champ("nom")} /></label>}
        {mode !== "restaurer" && <label>Votre e-mail d'éditeur<input type="email" autoComplete="username" {...champ("email")} /></label>}
        {mode === "recuperer" && <label>Nouveau mot de passe<small>10 caractères au minimum</small><input type="password" minLength={10} autoComplete="new-password" {...champ("mot_de_passe")} /></label>}
        {reglerCourriels && <>
          <label>Clé API Brevo<small>Commence par xkeysib-</small><input type="password" autoComplete="off" {...champ("brevo_cle")} /></label>
          <label>Adresse d'expéditeur<small>Vérifiée chez Brevo</small><input type="email" {...champ("expediteur_email")} /></label>
          <label>Nom affiché<small>Un nom neutre protège une personne surveillée</small><input maxLength={120} {...champ("expediteur_nom")} /></label></>}
        {mode === "restaurer" && <label className="zone"><strong>{fichier?.name ?? "Choisir le fichier .sauvegarde"}</strong><small>Le site doit utiliser la même CLE_CHIFFREMENT et la même CLE_SIGNATURE</small>
          <input type="file" onChange={(e) => setFichier(e.target.files?.[0] ?? null)} /></label>}
        {erreur && <p className="erreur" role="alert">{erreur}</p>}
        <button className="principal" disabled={envoi || (mode === "restaurer" && !fichier)}>{envoi ? "Un instant…" : BOUTONS[mode]}</button>
      </form>
      {!options.installation && <p><Link to="/connexion">Se connecter</Link></p>}
    </main>
  );
}

/** Redirige vers l'installation tant que le site est neuf. */
export function SiAInstaller() {
  const { donnees } = useDonnees<Options>("/public/options");
  return donnees?.installation ? <Navigate to="/installation" replace /> : null;
}
