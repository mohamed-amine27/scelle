import { useState } from "react";
import { Link } from "react-router-dom";
import { Marque } from "../App";
import { controlerExport, type Rapport } from "../controle";
import { instant, texteErreur, useTitre } from "../outils";

const ETATS = { intact: "Intact", modifie: "Modifié", absent: "Absent" };

export default function ControleExport() {
  useTitre("Contrôler un dossier exporté");
  const [rapport, setRapport] = useState<Rapport | null>(null);
  const [erreur, setErreur] = useState("");
  const [calcul, setCalcul] = useState(false);
  async function lire(fichier: File | undefined) {
    if (!fichier) return;
    setErreur(""); setRapport(null); setCalcul(true);
    try { setRapport(await controlerExport(fichier)); } catch (e) { setErreur(texteErreur(e)); } finally { setCalcul(false); }
  }
  return (
    <>
      <header className="entete"><Link to="/"><Marque /></Link></header>
      <main className="verifier">
        <h1>Ce dossier exporté est-il intact ?</h1>
        <p>Déposez l'archive .zip sans la modifier. Elle est contrôlée ici, dans votre navigateur : rien n'est envoyé.</p>
        <label className="zone"><strong>{calcul ? "Contrôle en cours…" : "Choisir l'archive"}</strong><small>dossier_scelle.zip</small>
          <input type="file" accept=".zip" onChange={(e) => { void lire(e.target.files?.[0]); e.target.value = ""; }} /></label>
        {erreur && <p className="erreur" role="alert">{erreur}</p>}
        {rapport && <section className={`resultat ${rapport.intact ? "intact" : "modifie"}`} role="status">
          <p className="verdict">{rapport.intact ? "Dossier intact" : "Dossier modifié"}</p>
          <p>Exporté le {instant(rapport.date)}. {rapport.entrees} entrées du registre relues{rapport.fausses.length ? `, dont ${rapport.fausses.length} falsifiées (n° ${rapport.fausses.join(", ")})` : ", toutes signées"}.</p>
          {!rapport.origine && <p className="erreur">La signature ne vient pas de ce site. Le dossier est faux, ou il a été exporté depuis un autre site.</p>}
          <ul className="liste plate">{rapport.fichiers.map((f) => <li key={f.nom}><strong>{f.nom.replace(/^.*\//, "")}</strong><span>{f.code}</span><span className={`statut ${f.etat === "intact" ? "actif" : "refuse"}`}>{ETATS[f.etat]}</span></li>)}</ul>
        </section>}
        <p><Link to="/verifier">Vérifier un seul fichier</Link></p>
      </main>
    </>
  );
}
