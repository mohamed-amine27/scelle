import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { cibles } from "../horsligne";
import { instant, jour, NATURES, texteErreur, useDonnees, useTempsReel, useTitre } from "../outils";
import type { Moi, Nature, Options, Resume } from "../types";

interface Invitation { dossier_id: string; declarant: string; nature: Nature; date: string }

export default function Dossiers({ moi }: { moi: Moi }) {
  useTitre("Dossiers");
  const { donnees: dossiers, erreur, recharger } = useDonnees<Resume[]>("/dossiers");
  const invitations = useDonnees<Invitation[]>(moi.role === "declarant" ? null : "/invitations");
  const [champs, setChamps] = useState({ titre: "", nature: "", description: "" });
  const [ouvert, setOuvert] = useState(false);
  const [echec, setEchec] = useState("");
  const naviguer = useNavigate();
  useTempsReel(() => { void recharger(); void invitations.recharger(); });
  // Les titres sont gardés sur l'appareil pour pouvoir capturer sans réseau.
  const { donnees: options } = useDonnees<Options>("/public/options");
  useEffect(() => { if (dossiers && options) void cibles.remplacer(moi.id, dossiers, options.cle_capture).catch(() => undefined); }, [dossiers, options, moi.id]);

  async function creer(e: FormEvent) {
    e.preventDefault();
    try { naviguer(`/dossiers/${(await api.post<Resume>("/dossiers", champs)).id}`); } catch (err) { setEchec(texteErreur(err)); }
  }
  async function repondre(id: string, decision: "accepter" | "refuser") {
    try { await api.post(`/invitations/${id}`, { decision }); await Promise.all([recharger(), invitations.recharger()]); } catch (err) { setEchec(texteErreur(err)); }
  }

  return (
    <>
      <div className="titre"><h1>Dossiers</h1>{moi.role === "declarant" && !ouvert && <button className="principal" onClick={() => setOuvert(true)}>Nouveau dossier</button>}</div>
      {(echec || erreur) && <p className="erreur" role="alert">{echec || erreur}</p>}
      {ouvert && (
        <form className="carte" onSubmit={creer}>
          <h2>Nouveau dossier</h2>
          <div className="deux">
            <label>Titre<input required autoFocus maxLength={160} value={champs.titre} onChange={(e) => setChamps({ ...champs, titre: e.target.value })} /></label>
            <label>Situation<select required value={champs.nature} onChange={(e) => setChamps({ ...champs, nature: e.target.value })}>
              <option value="" disabled>Choisir</option>{Object.entries(NATURES).map(([c, t]) => <option key={c} value={c}>{t}</option>)}</select></label>
          </div>
          <label>Ce qui se passe<small>Visible seulement par les personnes que vous inviterez</small><textarea rows={4} maxLength={5000} value={champs.description} onChange={(e) => setChamps({ ...champs, description: e.target.value })} /></label>
          <div className="actions"><button type="button" onClick={() => setOuvert(false)}>Annuler</button><button className="principal">Créer le dossier</button></div>
        </form>
      )}
      {invitations.donnees?.map((i) => (
        <section className="carte invitation" key={i.dossier_id}>
          <div><h2>{i.declarant} vous demande de l'aide</h2><p>{NATURES[i.nature]}, demande du {instant(i.date)}. Vérifiez l'absence de conflit d'intérêts avant d'accepter.</p></div>
          <div className="actions"><button onClick={() => repondre(i.dossier_id, "refuser")}>Refuser</button><button className="principal" onClick={() => repondre(i.dossier_id, "accepter")}>Accepter le dossier</button></div>
        </section>
      ))}
      {dossiers?.length === 0 && !ouvert && <p className="vide">{moi.role === "declarant" ? "Aucun dossier pour le moment. Créez-en un pour sceller votre première preuve." : "Aucun dossier. Les demandes des déclarants apparaîtront ici."}</p>}
      {dossiers && dossiers.length > 0 && <ul className="liste">{dossiers.map((d) => (
        <li key={d.id}><Link to={`/dossiers/${d.id}`}>
          <span><strong>{d.titre}</strong><small>{NATURES[d.nature]}{moi.role !== "declarant" && `, ${d.declarant}`}</small></span>
          <span>{d.preuves} {d.preuves > 1 ? "preuves" : "preuve"}</span>
          <span>{d.prochaine_echeance ? `Échéance le ${jour(d.prochaine_echeance)}` : "Aucune échéance"}</span>
        </Link></li>))}</ul>}
    </>
  );
}
