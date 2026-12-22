import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, session } from "../api";
import { Marque } from "../App";
import { texteErreur, useTitre } from "../outils";
import { Pied } from "./Legal";

/** Ouverte depuis l'e-mail, après une inscription ou un changement d'adresse.

Le mot de passe prouve que c'est bien la personne concernée. Une session déjà ouverte dans ce
navigateur, même celle d'un autre compte, ne compte pas : c'est le compte du lien qui s'ouvre. */
export default function ConfirmerInscription({ onConnexion }: { onConnexion: () => void }) {
  useTitre("Ouvrir mon compte");
  const [jeton] = useState(() => location.hash.slice(1));
  const [mot, setMot] = useState("");
  const [erreur, setErreur] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const [aConnecter, setAConnecter] = useState(false);

  async function soumettre(e: FormEvent) {
    e.preventDefault(); setErreur(""); setEnvoi(true);
    try {
      const { access_token } = await api.post<{ access_token?: string }>("/auth/confirmer", { jeton, mot_de_passe: mot });
      if (!access_token) { setAConnecter(true); return; }
      session.fermer(); // une session d'un autre compte ne doit pas rester ouverte
      session.ouvrir(access_token, false);
      onConnexion();
    } catch (err) { setErreur(texteErreur(err)); } finally { setEnvoi(false); }
  }
  return (
    <main className="acces">
      <Link to="/"><Marque /></Link>
      {aConnecter ? <section className="carte" role="status"><h1>Adresse confirmée</h1><p>Connectez-vous, avec le code de votre application.</p>
        <Link className="bouton principal" to="/connexion">Se connecter</Link></section> : (
        <form className="carte" onSubmit={soumettre}>
          <h1>Ouvrir mon compte</h1>
          <p>Pour confirmer votre adresse, saisissez le mot de passe de votre compte.</p>
          <label>Mot de passe<input type="password" required autoFocus autoComplete="current-password" value={mot} onChange={(e) => setMot(e.target.value)} /></label>
          {erreur && <p className="erreur" role="alert">{erreur}{erreur.includes("expiré") && <> <Link to="/connexion">Demander un nouveau lien</Link></>}</p>}
          <button className="principal" disabled={envoi}>{envoi ? "Un instant…" : "Confirmer et entrer"}</button>
        </form>)}
      <Pied />
    </main>
  );
}
