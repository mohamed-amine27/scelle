import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Marque } from "../App";
import { texteErreur, useDonnees, useTitre } from "../outils";
import type { Options } from "../types";

/** Deux étapes : demander le lien, puis choisir le mot de passe avec le jeton placé après « # ». */
export default function MotDePasse({ etape }: { etape: "demande" | "choix" }) {
  useTitre("Nouveau mot de passe");
  const [jeton] = useState(() => location.hash.slice(1));
  const [valeur, setValeur] = useState("");
  const [fait, setFait] = useState(false);
  const [erreur, setErreur] = useState("");
  const { donnees: options } = useDonnees<Options>(etape === "demande" ? "/public/options" : null);

  async function soumettre(e: FormEvent) {
    e.preventDefault(); setErreur("");
    try {
      await (etape === "demande" ? api.post("/auth/oubli", { email: valeur }) : api.post("/auth/nouveau-mot-de-passe", { jeton, mot_de_passe: valeur }));
      setFait(true);
    } catch (err) { setErreur(texteErreur(err)); }
  }
  return (
    <main className="acces">
      <Link to="/"><Marque /></Link>
      {fait ? <p className="succes" role="status">{etape === "demande" ? "Si un compte utilise cette adresse, un lien vient de lui être envoyé. Il expire dans 30 minutes." : "Mot de passe changé. Vous pouvez vous connecter."}</p> : (
        <form className="carte" onSubmit={soumettre}>
          <h1>{etape === "demande" ? "Mot de passe oublié" : "Nouveau mot de passe"}</h1>
          {options && !options.courriels && <p className="info">Ce serveur n'envoie pas encore d'e-mails. Contactez l'administrateur.</p>}
          {etape === "demande" ? <label>E-mail du compte<input type="email" required value={valeur} onChange={(e) => setValeur(e.target.value)} /></label>
            : <label>Nouveau mot de passe<small>10 caractères au minimum</small><input type="password" required minLength={10} autoComplete="new-password" value={valeur} onChange={(e) => setValeur(e.target.value)} /></label>}
          {erreur && <p className="erreur" role="alert">{erreur}</p>}
          <button className="principal">{etape === "demande" ? "Recevoir un lien" : "Changer le mot de passe"}</button>
        </form>)}
      {etape === "demande" && <p><small>Administrateur et plus d'accès à votre e-mail ou à votre téléphone ? Demandez à l'éditeur du service de vous débloquer.</small> <Link to="/installation">Je suis l'éditeur du service</Link></p>}
      <p><Link to="/connexion">Se connecter</Link></p>
    </main>
  );
}
