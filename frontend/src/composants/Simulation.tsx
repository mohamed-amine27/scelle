import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Marque } from "../App";
import { texteErreur, useTitre } from "../outils";

interface Resultat { fraude: string; numero: number; detectee: boolean; horodatee: boolean; anomalies: { numero: number | null; motif: string }[] }
const FRAUDES = { modifier: "Modifier une ligne", recalculer: "Modifier et recalculer l'empreinte", supprimer: "Supprimer une ligne", proprietaire: "Tout réécrire avec les clés du serveur" };

export default function Simulation() {
  const [choix, setChoix] = useState<keyof typeof FRAUDES | null>(null);
  const [r, setR] = useState<Resultat | null>(null);
  const [erreur, setErreur] = useState("");
  async function essayer(fraude: keyof typeof FRAUDES) {
    setErreur(""); setChoix(fraude);
    try { setR(await api.post<Resultat>(`/public/simulation?fraude=${fraude}`)); } catch (e) { setR(null); setErreur(texteErreur(e)); }
  }
  return (
    <section className="carte simulation"><h2>Et si quelqu'un modifiait la base ?</h2>
      <p>Choisissez une fraude. Elle est jouée sur une copie : le vrai registre n'est jamais touché.</p>
      <div className="canaux" role="group" aria-label="Fraude à simuler">{Object.entries(FRAUDES).map(([c, t]) => <button key={c} aria-pressed={choix === c} onClick={() => essayer(c as keyof typeof FRAUDES)}>{t}</button>)}</div>
      {erreur && <p className="erreur" role="alert">{erreur}</p>}
      {r && <div className={`resultat ${r.detectee ? "intact" : "modifie"}`} role="status">
        <p>{r.fraude} Ligne visée : n° {r.numero}.</p>
        <p className="verdict">{r.detectee ? "Fraude détectée" : "Fraude non détectée"}</p>
        {r.detectee ? <ul>{r.anomalies.map((a, i) => <li key={i}><strong>Ligne n° {a.numero} : </strong>{a.motif}</li>)}</ul>
          : <p>Le propriétaire du serveur possède toutes les clés. Seule une date certifiée par un tiers peut le trahir, et {r.horodatee ? "elle ne couvre pas cette ligne" : "ce site n'en utilise pas encore"}.</p>}
      </div>}
    </section>
  );
}

export function PageSimulation() {
  useTitre("Simuler une fraude");
  return <><header className="entete"><Link to="/"><Marque /></Link></header><main className="verifier"><h1>Essayez de tricher</h1><Simulation /></main></>;
}
