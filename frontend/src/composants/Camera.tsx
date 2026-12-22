import { useEffect, useRef, useState } from "react";
import { texteErreur } from "../outils";
import { Fenetre } from "./Confirmation";

export type Mode = "photo" | "video" | "son";
export interface Prise { fichier: File; position: string }
const TITRES: Record<Mode, string> = { photo: "Prendre une photo", video: "Filmer", son: "Enregistrer un son" };
const FORMATS = { video: ["video/mp4", "video/webm"], son: ["audio/mp4", "audio/webm", "audio/ogg"] };
const EXTENSIONS: Record<string, string> = {
  "image/jpeg": "jpg", "video/mp4": "mp4", "video/webm": "webm", "audio/mp4": "m4a", "audio/webm": "webm", "audio/ogg": "ogg",
};

/** Le refus du navigateur est en anglais : on l'explique. */
const refus = (e: unknown) => {
  const nom = e instanceof DOMException ? e.name : "";
  if (nom === "NotAllowedError") return "Accès refusé. Autorisez la caméra ou le micro dans les réglages du navigateur.";
  if (nom === "NotFoundError") return "Aucune caméra ou aucun micro trouvé sur cet appareil.";
  return texteErreur(e);
};
const localiser = () => new Promise<string>((ok, echec) => navigator.geolocation.getCurrentPosition(
  ({ coords }) => ok(`${coords.latitude.toFixed(5)}, ${coords.longitude.toFixed(5)}`),
  () => echec(new Error("Position indisponible. Décochez la case pour continuer sans elle.")),
  { enableHighAccuracy: true, timeout: 15000 }));

/** Capture directe : le fichier passe de l'objectif au scellé sans entrer dans la galerie. */
export default function Camera({ mode, onPrise, onFermer }: { mode: Mode; onPrise: (p: Prise) => void; onFermer: () => void }) {
  const ecran = useRef<HTMLVideoElement>(null);
  const flux = useRef<MediaStream | null>(null);
  const enregistreur = useRef<MediaRecorder | null>(null);
  const [pret, setPret] = useState(false);
  const [debut, setDebut] = useState(0);
  const [secondes, setSecondes] = useState(0);
  const [situer, setSituer] = useState(false);
  const [occupe, setOccupe] = useState(false);
  const [erreur, setErreur] = useState("");

  useEffect(() => {
    let ferme = false;
    if (!navigator.mediaDevices) { setErreur("Votre navigateur exige une adresse https pour utiliser la caméra."); return; }
    navigator.mediaDevices.getUserMedia({
      video: mode === "son" ? false : { facingMode: "environment", width: { ideal: 1920 } }, audio: mode !== "photo",
    }).then((f) => {
      if (ferme) { f.getTracks().forEach((p) => p.stop()); return; }
      flux.current = f;
      if (ecran.current) ecran.current.srcObject = f;
      if (mode === "son") setPret(true); // sinon, on attend la première image
    }).catch((e) => setErreur(refus(e)));
    return () => { ferme = true; flux.current?.getTracks().forEach((p) => p.stop()); };
  }, [mode]);
  useEffect(() => {
    if (!debut) return;
    const minuterie = setInterval(() => setSecondes(Math.round((Date.now() - debut) / 1000)), 500);
    return () => clearInterval(minuterie);
  }, [debut]);

  async function livrer(contenu: Blob) {
    setOccupe(true); setErreur("");
    try {
      const type = contenu.type.split(";")[0];
      const date = new Date().toLocaleString("sv-SE").replace(" ", "_").replaceAll(":", "-");
      const fichier = new File([contenu], `${mode}_${date}.${EXTENSIONS[type] ?? "bin"}`, { type });
      onPrise({ fichier, position: situer ? await localiser() : "" });
    } catch (e) { setErreur(texteErreur(e)); setOccupe(false); }
  }
  function photographier() {
    const source = ecran.current;
    if (!source?.videoWidth) return;
    const toile = document.createElement("canvas");
    toile.width = source.videoWidth; toile.height = source.videoHeight;
    toile.getContext("2d")?.drawImage(source, 0, 0);
    toile.toBlob((b) => { if (b) void livrer(b); }, "image/jpeg", 0.95);
  }
  function enregistrer() {
    if (!flux.current || mode === "photo") return;
    const morceaux: Blob[] = [];
    const format = FORMATS[mode].find((f) => MediaRecorder.isTypeSupported(f));
    const e = new MediaRecorder(flux.current, format ? { mimeType: format } : undefined);
    e.ondataavailable = (m) => { if (m.data.size) morceaux.push(m.data); };
    e.onstop = () => { setDebut(0); if (flux.current?.active) void livrer(new Blob(morceaux, { type: e.mimeType })); };
    e.start(1000);
    enregistreur.current = e;
    setSecondes(0); setDebut(Date.now());
  }

  return (
    <Fenetre titre={TITRES[mode]} onFermer={onFermer}>
      {mode !== "son" && <video ref={ecran} className="objectif" autoPlay playsInline muted onPlaying={() => setPret(true)} />}
      {erreur && <p className="erreur" role="alert">{erreur}</p>}
      {debut > 0 && <p className="duree" role="status">Enregistrement : {Math.floor(secondes / 60)}:{String(secondes % 60).padStart(2, "0")}</p>}
      <label className="case"><input type="checkbox" checked={situer} onChange={(e) => setSituer(e.target.checked)} />
        <span>Joindre ma position<small>Elle sera visible par toute l'équipe du dossier</small></span></label>
      {mode !== "photo" && <p><small>Enregistrer une personne à son insu peut être interdit. Demandez conseil avant d'utiliser cet enregistrement.</small></p>}
      <div className="actions">
        <button onClick={onFermer}>Annuler</button>
        {mode === "photo" ? <button className="principal" disabled={!pret || occupe} onClick={photographier}>{occupe ? "Un instant…" : "Photographier"}</button>
          : debut ? <button className="danger" onClick={() => enregistreur.current?.stop()}>Arrêter</button>
            : <button className="principal" disabled={!pret || occupe} onClick={enregistrer}>{occupe ? "Un instant…" : "Démarrer"}</button>}
      </div>
    </Fenetre>
  );
}
