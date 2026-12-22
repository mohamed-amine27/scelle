import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, session } from "../api";
import { Marque } from "../App";
import { ROLES, texteErreur, useTitre } from "../outils";
import type { Role } from "../types";
import { Pied } from "./Legal";

interface Invitation { nom: string; email: string; role: Role }

/** Ouverte depuis l'e-mail d'invitation : la personne choisit elle-même son mot de passe. */
export default function Bienvenue({ onConnexion }: { onConnexion: () => void }) {
  useTitre("Bienvenue");
  const [jeton] = useState(() => location.hash.slice(1));
  const [invitation, setInvitation] = useState<Invitation | null>(null);
  const [mot, setMot] = useState("");
  const [encore, setEncore] = useState("");
  const [erreur, setErreur] = useState("");
  const [envoi, setEnvoi] = useState(false);
  useEffect(() => {
    api.post<Invitation>("/auth/invitation", { jeton }).then(setInvitation).catch((e) => setErreur(texteErreur(e)));
  }, [jeton]);

  async function soumettre(e: FormEvent) {
    e.preventDefault(); setErreur("");
    if (mot !== encore) { setErreur("Les deux mots de passe sont différents."); return; }
    setEnvoi(true);
    try {
      const { access_token } = await api.post<{ access_token: string }>("/auth/invitation/accepter", { jeton, mot_de_passe: mot });
      session.fermer(); // la session d'un autre compte, ouverte dans ce navigateur, se ferme
      session.ouvrir(access_token, false);
      onConnexion();
    } catch (err) { setErreur(texteErreur(err)); } finally { setEnvoi(false); }
  }
  return (
    <main className="acces">
      <Link to="/"><Marque /></Link>
      {!invitation ? <section className="carte">{erreur ? <><h1>Lien inutilisable</h1><p className="erreur" role="alert">{erreur}</p>
        <p>Demandez une nouvelle invitation à la personne qui vous a ouvert ce compte.</p></> : <p>Chargement…</p>}</section> : (
        <form className="carte" onSubmit={soumettre}>
          <h1>Bienvenue, {invitation.nom}</h1>
          <p>Votre compte {ROLES[invitation.role].toLowerCase()} est prêt pour <strong>{invitation.email}</strong>. Choisissez votre mot de passe.</p>
          <label>Mot de passe<small>10 caractères au minimum</small><input type="password" required minLength={10} autoFocus autoComplete="new-password" value={mot} onChange={(e) => setMot(e.target.value)} /></label>
          <label>Le même, encore une fois<input type="password" required minLength={10} autoComplete="new-password" value={encore} onChange={(e) => setEncore(e.target.value)} /></label>
          {erreur && <p className="erreur" role="alert">{erreur}</p>}
          <button className="principal" disabled={envoi}>{envoi ? "Un instant…" : "Ouvrir mon compte"}</button>
        </form>)}
      <Pied />
    </main>
  );
}
