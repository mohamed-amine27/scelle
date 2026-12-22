import { useState, type FormEvent } from "react";
import { api } from "../api";
import { instant, texteErreur, useDonnees } from "../outils";
import Confirmation, { Fenetre, type Question } from "./Confirmation";

export interface Admin { id: string; nom: string; email: string; actif: boolean; invitation: boolean; double_facteur: boolean }
export interface Ligne { date: string; auteur: string; action: string }

/** Les administrateurs, vus par l'éditeur (console) ou par un administrateur (Administration). */
export function Administrateurs({ editeur }: { editeur: boolean }) {
  const base = editeur ? "/editeur/administrateurs" : "/admin/administrateurs";
  const { donnees, recharger } = useDonnees<{ administrateurs: Admin[]; journal: Ligne[] }>(editeur ? "/editeur" : "/admin/administrateurs");
  const [champs, setChamps] = useState({ nom: "", email: "", mot_de_passe: "" });
  const [retrait, setRetrait] = useState<Admin | null>(null);
  const [passe, setPasse] = useState("");
  const [question, setQuestion] = useState<Question | null>(null);
  const [erreur, setErreur] = useState("");
  const [succes, setSucces] = useState("");
  const agir = async (action: () => Promise<string>) => {
    setErreur(""); setSucces("");
    try { setSucces(await action()); await recharger(); } catch (e) { setErreur(texteErreur(e)); }
  };
  const champ = (nom: keyof typeof champs) => ({ value: champs[nom], required: true, onChange: (e: { target: { value: string } }) => setChamps({ ...champs, [nom]: e.target.value }) });
  const inviter = (e: FormEvent) => {
    e.preventDefault();
    void agir(async () => {
      await api.post(base, editeur ? { nom: champs.nom, email: champs.email } : champs);
      setChamps({ nom: "", email: "", mot_de_passe: "" });
      return `Invitation envoyée à ${champs.email}.`;
    });
  };
  const retirer = (e: FormEvent) => {
    e.preventDefault();
    const cible = retrait!;
    setRetrait(null);
    void agir(async () => { await api.post(`${base}/${cible.id}/retirer`, { mot_de_passe: passe }); setPasse(""); return `L'accès de ${cible.nom} est retiré.`; });
  };
  const statut = (a: Admin) => !a.actif ? (editeur ? "Suspendu" : "Accès retiré") : a.invitation ? "Invitation envoyée, mot de passe pas encore choisi"
    : a.double_facteur ? "Double authentification active" : "Sans double authentification";

  return (
    <>
      <section className="carte">
        <h2>Administrateurs</h2>
        {erreur && <p className="erreur" role="alert">{erreur}</p>}
        {succes && <p className="succes" role="status">{succes}</p>}
        {donnees?.administrateurs.length === 0 && <p className="vide">Aucun administrateur. Invitez le premier ci-dessous.</p>}
        <ul className="liste plate">{donnees?.administrateurs.map((a) => (
          <li key={a.id}><span><strong>{a.nom}</strong><small>{a.email}</small></span><span><small>{statut(a)}</small></span>
            <span className="actions">
              {a.invitation && a.actif && <button onClick={() => void agir(async () => { await api.post(`${base}/${a.id}/invitation`); return `Nouvelle invitation envoyée à ${a.email}.`; })}>Renvoyer l'invitation</button>}
              {editeur && !a.invitation && a.actif && <button onClick={() => setQuestion({ titre: `Débloquer ${a.nom} ?`, texte: "Vérifiez d'abord son identité, par téléphone par exemple. Sa double authentification sera retirée et un lien pour choisir un nouveau mot de passe lui sera envoyé.", action: "Débloquer", faire: () => void agir(async () => { await api.post(`${base}/${a.id}/debloquer`); return `Lien envoyé à ${a.email}.`; }) })}>Débloquer</button>}
              {editeur && <button onClick={() => void agir(async () => { await api.patch(`${base}/${a.id}`, { actif: !a.actif }); return a.actif ? `${a.nom} est suspendu.` : `${a.nom} est réactivé.`; })}>{a.actif ? "Suspendre" : "Réactiver"}</button>}
              {!editeur && a.actif && <button className="lien rouge" onClick={() => setRetrait(a)}>Retirer</button>}
            </span></li>))}</ul>
        <form onSubmit={inviter} className="ajout">
          <h3>Inviter un administrateur</h3>
          <p><small>{editeur ? "Le premier administrateur d'un client, ou un remplaçant." : "Les autres administrateurs seront prévenus par e-mail."} La personne reçoit son compte par e-mail et choisit elle-même son mot de passe.</small></p>
          <div className="deux">
            <label>Nom<input maxLength={120} {...champ("nom")} /></label>
            <label>E-mail<input type="email" {...champ("email")} /></label>
            {!editeur && <label>Votre mot de passe<small>Pour confirmer que c'est bien vous</small><input type="password" autoComplete="current-password" {...champ("mot_de_passe")} /></label>}
          </div>
          <div className="actions"><button className="principal">Envoyer l'invitation</button></div>
        </form>
      </section>
      <Journal lignes={donnees?.journal ?? []} />
      {retrait && <Fenetre titre={`Retirer l'accès de ${retrait.nom} ?`} onFermer={() => setRetrait(null)}><form className="pile" onSubmit={retirer}>
        <p>Ses sessions se ferment tout de suite. Les autres administrateurs seront prévenus.</p>
        <label>Votre mot de passe<input type="password" required autoFocus autoComplete="current-password" value={passe} onChange={(e) => setPasse(e.target.value)} /></label>
        <div className="actions"><button type="button" onClick={() => setRetrait(null)}>Annuler</button><button className="danger">Retirer l'accès</button></div></form></Fenetre>}
      {question && <Confirmation question={question} onFermer={() => setQuestion(null)} />}
    </>
  );
}

function Journal({ lignes }: { lignes: Ligne[] }) {
  return (
    <section className="carte">
      <h2>Journal</h2>
      {lignes.length === 0 ? <p className="vide">Aucune action pour le moment.</p>
        : <ul className="liste plate">{lignes.map((l, i) => <li key={i}><span><strong>{l.auteur}</strong><small>{instant(l.date)}</small></span><span>{l.action}</span></li>)}</ul>}
    </section>
  );
}
