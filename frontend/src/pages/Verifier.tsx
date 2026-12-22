import { useEffect, useState, type DragEvent, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ErreurApi } from "../api";
import { Marque } from "../App";
import Empreinte, { Hachage } from "../composants/Empreinte";
import { empreinte, instant, taille, texteErreur, useTitre } from "../outils";
import type { Attestation } from "../types";

type Resultat = { etat: "intact" | "modifie" | "inconnu" | "douteux"; sha256: string; nom: string; attestation?: Attestation };

export default function Verifier() {
  useTitre("Vérifier un fichier");
  const { code } = useParams();
  const naviguer = useNavigate();
  const [attendue, setAttendue] = useState<Attestation | null>(null);
  const [resultat, setResultat] = useState<Resultat | null>(null);
  const [saisie, setSaisie] = useState(code ?? "");
  const [erreur, setErreur] = useState("");
  const [survol, setSurvol] = useState(false);
  const [calcul, setCalcul] = useState(false);

  useEffect(() => {
    setAttendue(null); setResultat(null); setErreur("");
    if (code) api.get<Attestation>(`/public/scelles/${encodeURIComponent(code)}`).then(setAttendue).catch((e) => setErreur(texteErreur(e)));
  }, [code]);

  // Un scellé dont l'entrée au registre a été altérée ne prouve plus rien, même si l'empreinte concorde.
  const juger = (sha256: string, a: Attestation) =>
    sha256 !== a.sha256 ? "modifie" as const : a.registre_fiable ? "intact" as const : "douteux" as const;

  async function controler(fichier: File | undefined) {
    if (!fichier) return;
    setErreur(""); setCalcul(true); setResultat(null);
    try {
      const sha256 = await empreinte(fichier);
      if (attendue) {
        setResultat({ etat: juger(sha256, attendue), sha256, nom: fichier.name, attestation: attendue });
      } else {
        const attestation = await api.get<Attestation>(`/public/empreintes/${sha256}`).catch((e) => {
          if (e instanceof ErreurApi && e.code === 404) return undefined;
          throw e;
        });
        setResultat({ etat: attestation ? juger(sha256, attestation) : "inconnu", sha256, nom: fichier.name, attestation });
      }
    } catch (e) { setErreur(texteErreur(e)); } finally { setCalcul(false); }
  }
  const deposer = (e: DragEvent) => { e.preventDefault(); setSurvol(false); void controler(e.dataTransfer.files[0]); };
  const chercher = (e: FormEvent) => { e.preventDefault(); naviguer(`/verifier/${saisie.trim()}`); };
  const a = resultat?.attestation;

  return (
    <>
      <header className="entete"><Link to="/"><Marque /></Link></header>
      <main className="verifier">
        <h1>Ce fichier est-il intact ?</h1>
        <p>Le fichier reste sur votre appareil. Seule son empreinte est comparée au registre.</p>
        <form className="actions gauche" onSubmit={chercher}>
          <label>Code du scellé<input required placeholder="ABCD-2345-EFGH" value={saisie} onChange={(e) => setSaisie(e.target.value)} /></label>
          <button>Chercher ce code</button>
        </form>
        <p><Link to="/controler-export">Contrôler un dossier exporté (.zip)</Link></p>
        {attendue && <p className="info">Scellé <strong>{attendue.code}</strong>, entrée n° {attendue.numero} du {instant(attendue.date)}. Choisissez maintenant le fichier à comparer.</p>}
        {erreur && <p className="erreur" role="alert">{erreur}</p>}

        <label className={`zone ${survol ? "survol" : ""}`} onDragOver={(e) => { e.preventDefault(); setSurvol(true); }} onDragLeave={() => setSurvol(false)} onDrop={deposer}>
          <strong>{calcul ? "Calcul de l'empreinte…" : "Choisir un fichier"}</strong><small>ou le déposer ici</small>
          <input type="file" onChange={(e) => { void controler(e.target.files?.[0]); e.target.value = ""; }} />
        </label>

        {resultat && (
          <section className={`resultat ${resultat.etat}`} role="status">
            <p className="verdict">{{ intact: "Intact", modifie: "Modifié", inconnu: "Inconnu", douteux: "Registre altéré" }[resultat.etat]}</p>
            <p><strong>{resultat.nom}</strong> {{
              intact: "est identique au fichier scellé.",
              modifie: "n'est pas le fichier scellé sous ce code. Il a été modifié, ou c'est un autre fichier.",
              douteux: "a la bonne empreinte, mais la ligne du registre qui l'atteste a été modifiée. Ce scellé n'est plus fiable.",
              inconnu: "ne correspond à aucun scellé. Il a été modifié, ou il n'a jamais été déposé ici. Saisissez le code du certificat pour trancher.",
            }[resultat.etat]}</p>
            <Empreinte valeur={resultat.sha256} reference={a?.sha256} grande />
            <Hachage valeur={resultat.sha256} />
            {a && <dl>
              <div><dt>Scellé le</dt><dd>{instant(a.date)}</dd></div>
              <div><dt>Nature</dt><dd>{a.type === "constat" ? "Constat signé" : "Preuve déposée"}, {taille(a.taille)}</dd></div>
              <div><dt>Registre</dt><dd>Entrée n° {a.numero}, {a.registre_fiable ? "signature valide" : "SIGNATURE INVALIDE"}</dd></div>
              <div><dt>Date confirmée par un tiers</dt><dd>{a.horodatage ? `${instant(a.horodatage.date)}, ${a.horodatage.autorite}` : "Pas d'horodatage extérieur"}</dd></div>
              <div><dt>Code</dt><dd>{a.code}</dd></div>
            </dl>}
          </section>
        )}
      </main>
    </>
  );
}
