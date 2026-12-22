import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Marque } from "../App";
import { jour, texteErreur, useDonnees, useTitre } from "../outils";
import type { Echeance, Regle } from "../types";

/** Choix d'une règle et de sa date de départ, partagé avec l'onglet Délais d'un dossier. */
export function ChoixDelai({ valeur, onChange }: { valeur: { regle: string; depart: string }; onChange: (v: { regle: string; depart: string }) => void }) {
  const { donnees: regles } = useDonnees<Regle[]>("/public/delais");
  const choisie = regles?.find((r) => r.code === valeur.regle);
  return (
    <div className="deux">
      <label>Démarche<select required value={valeur.regle} onChange={(e) => onChange({ ...valeur, regle: e.target.value })}>
        <option value="" disabled>Choisir</option>{regles?.map((r) => <option key={r.code} value={r.code}>{r.libelle}</option>)}</select></label>
      <label>{choisie?.depart ?? "Date de départ"}<input type="date" required min="1950-01-01" max="2100-01-01" value={valeur.depart} onChange={(e) => onChange({ ...valeur, depart: e.target.value })} /></label>
    </div>
  );
}

export default function Delais() {
  useTitre("Calculer un délai");
  const [choix, setChoix] = useState({ regle: "", depart: "" });
  const [resultat, setResultat] = useState<{ date: string; jours: number; etapes: Echeance["etapes"] } | null>(null);
  const [erreur, setErreur] = useState("");
  async function calculer(e: FormEvent) {
    e.preventDefault(); setErreur("");
    try { setResultat(await api.post("/public/delais", choix)); } catch (err) { setErreur(texteErreur(err)); }
  }
  return (
    <>
      <header className="entete"><Link to="/"><Marque /></Link></header>
      <main className="verifier">
        <h1>Combien de temps vous reste-t-il ?</h1>
        <p>Sans compte. La date saisie n'est pas enregistrée.</p>
        <form className="carte" onSubmit={calculer}><ChoixDelai valeur={choix} onChange={(v) => { setChoix(v); setResultat(null); }} />
          {erreur && <p className="erreur" role="alert">{erreur}</p>}
          <div className="actions gauche"><button className="principal">Calculer</button></div></form>
        {resultat && <section className={`resultat ${resultat.jours < 0 ? "modifie" : ""}`} role="status">
          <p className="verdict">{resultat.jours < 0 ? "Délai dépassé" : resultat.jours === 0 ? "Dernier jour" : resultat.jours === 1 ? "1 jour" : `${resultat.jours} jours`}</p>
          <p>Date limite : <strong>{jour(resultat.date)}</strong></p>
          <ol className="etapes">{resultat.etapes.map((x, i) => <li key={i}>{x.texte} <small>{x.article}</small></li>)}</ol>
          {resultat.jours < 0 && <p>Demandez quand même conseil : des exceptions existent.</p>}
        </section>}
        <p><small>Calcul indicatif, en droit français, pour une personne majeure en métropole. Faites confirmer la date par un avocat ou au 116 006, l'aide gratuite aux victimes.</small></p>
      </main>
    </>
  );
}
