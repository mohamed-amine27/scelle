import { useState } from "react";
import { api, essai, session, type RoleEssai } from "../api";
import { ROLES, texteErreur } from "../outils";

/** Ouvre un espace fictif, sans inscription. */
export function BoutonEssai({ principal }: { principal?: boolean }) {
  const [erreur, setErreur] = useState("");
  const [envoi, setEnvoi] = useState(false);
  async function commencer() {
    setEnvoi(true); setErreur("");
    try { essai.ouvrir(await api.post<RoleEssai[]>("/essai")); location.assign("/dossiers"); } catch (e) { setErreur(texteErreur(e)); setEnvoi(false); }
  }
  return <><button className={principal ? "principal" : ""} disabled={envoi} onClick={commencer}>{envoi ? "Préparation…" : "Essayer sans compte"}</button>{erreur && <span className="erreur" role="alert">{erreur}</span>}</>;
}

export function Bandeau() {
  const roles = essai.lire();
  if (!roles.length) return null;
  const actuel = session.lire();
  return (
    <div className="bandeau"><p><strong>Espace d'essai.</strong> Personnes fictives, tout est effacé après 24 heures. Vous jouez :</p>
      <div className="canaux" role="group" aria-label="Rôle joué">{roles.map((r) => (
        <button key={r.role} aria-pressed={r.jeton === actuel} title={ROLES[r.role]} onClick={() => { session.ouvrir(r.jeton, false); location.assign("/dossiers"); }}>{r.nom}<small>{ROLES[r.role]}</small></button>))}</div></div>
  );
}
