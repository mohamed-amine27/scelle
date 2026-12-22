import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, ErreurApi, session } from "../api";
import { Marque } from "../App";
import { texteErreur, useTitre } from "../outils";
import { Urgences } from "./Accueil";
import { SiAInstaller } from "./Installation";
import { Pied } from "./Legal";

export default function Connexion({ nouveau, note, onConnexion }: { nouveau: boolean; note?: string; onConnexion: () => void }) {
  useTitre(nouveau ? "Ouvrir un compte" : "Connexion");
  const [champs, setChamps] = useState({ nom: "", email: "", mot_de_passe: "" });
  const [garder, setGarder] = useState(false);
  const [erreur, setErreur] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const [second, setSecond] = useState(false); // le mot de passe est bon, un code est attendu
  const [code, setCode] = useState("");
  const [envoyeA, setEnvoyeA] = useState(""); // inscription faite : le lien est parti
  const [aConfirmer, setAConfirmer] = useState(false);
  const [renvoye, setRenvoye] = useState(false);
  const champ = (nom: keyof typeof champs) => ({ value: champs[nom], onChange: (e: { target: { value: string } }) => setChamps({ ...champs, [nom]: e.target.value }) });

  async function soumettre(e: FormEvent) {
    e.preventDefault();
    setEnvoi(true); setErreur(""); setAConfirmer(false); setRenvoye(false);
    try {
      if (nouveau) {
        const { email } = await api.post<{ email: string }>("/auth/inscription", champs);
        setEnvoyeA(email); return;
      }
      const { access_token } = await api.post<{ access_token?: string }>("/auth/connexion", new URLSearchParams({ username: champs.email, password: champs.mot_de_passe, code }));
      if (!access_token) { setSecond(true); return; }
      session.ouvrir(access_token, garder);
      onConnexion();
    } catch (err) {
      setErreur(texteErreur(err));
      setAConfirmer(err instanceof ErreurApi && err.code === 403 && texteErreur(err).startsWith("Confirmez"));
    } finally { setEnvoi(false); }
  }

  async function renvoyer() {
    setErreur("");
    try { await api.post("/auth/renvoyer", { email: champs.email, mot_de_passe: champs.mot_de_passe }); setRenvoye(true); setAConfirmer(false); }
    catch (err) { setErreur(texteErreur(err)); }
  }

  if (envoyeA) return (
    <main className="acces">
      <Link to="/"><Marque /></Link>
      <section className="carte" role="status">
        <h1>Vérifiez vos e-mails</h1>
        <p>Un lien vient d'être envoyé à <strong>{envoyeA}</strong>. Ouvrez-le dans les 24 heures : votre compte s'ouvrira avec votre mot de passe.</p>
        <p><small>Rien reçu après quelques minutes ? Regardez dans les indésirables, puis demandez un nouveau lien depuis la page de connexion.</small></p>
        <Link className="bouton" to="/connexion">Aller à la connexion</Link>
      </section>
      <Urgences />
      <Pied />
    </main>
  );

  return (
    <main className="acces">
      <SiAInstaller />
      <Link to="/"><Marque /></Link>
      <form className="carte" onSubmit={soumettre}>
        <h1>{nouveau ? "Ouvrir un compte" : "Se connecter"}</h1>
        {note && <p>{note}</p>}
        {second ? <label>Code de votre application<small>Ou l'un de vos codes de secours</small><input required autoFocus autoComplete="one-time-code" maxLength={20} value={code} onChange={(e) => setCode(e.target.value)} /></label> : <>
        {nouveau && <label>Nom<input required maxLength={120} autoComplete="name" {...champ("nom")} /></label>}
        <label>E-mail{nouveau && <small>Si quelqu'un surveille vos e-mails, utilisez une adresse qu'il ne connaît pas.</small>}
          <input type="email" required autoComplete="username" {...champ("email")} /></label>
        <label>Mot de passe{nouveau && <small>10 caractères au minimum</small>}
          <input type="password" required minLength={nouveau ? 10 : undefined} autoComplete={nouveau ? "new-password" : "current-password"} {...champ("mot_de_passe")} /></label>
        <label className="case"><input type="checkbox" checked={garder} onChange={(e) => setGarder(e.target.checked)} /><span>Rester connecté<small>À éviter sur un appareil partagé</small></span></label>
        </>}
        {erreur && <p className="erreur" role="alert">{erreur}</p>}
        {aConfirmer && <button type="button" onClick={() => void renvoyer()}>Recevoir un nouveau lien</button>}
        {renvoye && <p className="succes" role="status">Un nouveau lien vient d'être envoyé à {champs.email}.</p>}
        {nouveau && <p><small>En ouvrant un compte, vous acceptez les <Link to="/conditions">Conditions d'utilisation</Link>. L'usage de vos données est expliqué dans la page <Link to="/confidentialite">Confidentialité</Link>.</small></p>}
        <button className="principal" disabled={envoi}>{nouveau ? "Ouvrir le compte" : "Se connecter"}</button>
      </form>
      <p>{nouveau ? <>Déjà un compte ? <Link to="/connexion">Se connecter</Link></> : <>Pas de compte ? <Link to="/inscription">Ouvrir un compte</Link></>}</p>
      {!nouveau && <p><Link to="/mot-de-passe-oublie">Mot de passe oublié</Link></p>}
      {nouveau && <p><small>Vous êtes avocat, commissaire de justice ou membre d'une association ? L'administrateur du site vous ouvre votre compte et vous l'envoie par e-mail.</small></p>}
      <Urgences />
      <Pied />
    </main>
  );
}
