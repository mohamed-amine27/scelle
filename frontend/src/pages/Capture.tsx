import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Marque } from "../App";
import Camera, { type Mode } from "../composants/Camera";
import { captures, cibles, useFile, type Cible } from "../horsligne";
import { empreinte, instant, taille, texteErreur, useTitre } from "../outils";

/** Fonctionne sans réseau et même sans session : la capture attend sur l'appareil. */
export default function Capture({ connecte }: { connecte: boolean }) {
  useTitre("Capturer");
  const { file, relire, envoyer } = useFile();
  const [dossiers, setDossiers] = useState<Cible[] | null>(null);
  const [dossier, setDossier] = useState("");
  const [fichier, setFichier] = useState<File | null>(null);
  const [direct, setDirect] = useState<{ position: string } | null>(null); // vient de la caméra de Scellé
  const [camera, setCamera] = useState<Mode | null>(null);
  const [description, setDescription] = useState("");
  const [message, setMessage] = useState("");
  const [erreur, setErreur] = useState("");
  const [enLigne, setEnLigne] = useState(navigator.onLine);

  useEffect(() => {
    void cibles.lister().then((tous) => { const d = tous.filter((x) => x.cle); setDossiers(d); if (d.length === 1) setDossier(d[0].id); }).catch(() => setDossiers([]));
    const maj = () => setEnLigne(navigator.onLine);
    window.addEventListener("online", maj);
    window.addEventListener("offline", maj);
    return () => { window.removeEventListener("online", maj); window.removeEventListener("offline", maj); };
  }, []);

  async function garder(e: FormEvent) {
    e.preventDefault();
    const cible = dossiers?.find((d) => d.id === dossier);
    if (!fichier || !cible) return;
    setErreur("");
    try {
      const id = crypto.randomUUID();
      await captures.garder(id, cible, fichier, {
        nom: fichier.name, type: fichier.type.split(";")[0], description, sha256: await empreinte(fichier), capturee_le: new Date(direct ? fichier.lastModified : Date.now()).toISOString(),
        directe: direct !== null, position: direct?.position ?? "",
      });
      setFichier(null); setDirect(null); setDescription("");
      await envoyer();
      const reste = (await captures.lister()).some((c) => c.id === id);
      setMessage(reste ? "Capture gardée sur cet appareil. Elle sera scellée dès son envoi." : "Preuve scellée.");
    } catch (err) { setErreur(texteErreur(err)); }
  }
  async function abandonner(id: string) {
    if (confirm("Supprimer cette capture de l'appareil ? Elle n'a pas été envoyée.")) { await captures.retirer(id); await relire(); }
  }

  return (
    <>
      <header className="entete"><Link to={connecte ? "/dossiers" : "/"}><Marque /></Link><span className={enLigne ? "ligne" : "ligne coupee"}>{enLigne ? "Connecté au réseau" : "Hors ligne"}</span></header>
      <main className="capture">
        <h1>Capturer une preuve</h1>
        {dossiers?.length === 0 && <p className="vide">Ouvrez d'abord <Link to="/dossiers">vos dossiers</Link> une fois avec du réseau : ils seront ensuite proposés ici, même hors ligne.</p>}
        {dossiers && dossiers.length > 0 && (
          <form className="carte" onSubmit={garder}>
            <label>Dossier<select required value={dossier} onChange={(e) => setDossier(e.target.value)}><option value="" disabled>Choisir</option>{dossiers.map((d) => <option key={d.id} value={d.id}>{d.titre}</option>)}</select></label>
            <div className="actions gauche"><button type="button" className="principal" onClick={() => setCamera("photo")}>Photographier</button>
              <button type="button" onClick={() => setCamera("video")}>Filmer</button><button type="button" onClick={() => setCamera("son")}>Enregistrer un son</button></div>
            <label className="zone"><strong>{fichier ? fichier.name : "Ou choisir un fichier existant"}</strong><small>{fichier ? `${taille(fichier.size)}${direct?.position ? `, position ${direct.position}` : ""}` : "200 Mo au maximum"}</small>
              <input type="file" onChange={(e) => { setFichier(e.target.files?.[0] ?? null); setDirect(null); setMessage(""); e.target.value = ""; }} /></label>
            <label>Description<textarea rows={2} maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} /></label>
            {erreur && <p className="erreur" role="alert">{erreur}</p>}
            <button className="principal" disabled={!fichier || !dossier}>Sceller cette preuve</button>
          </form>
        )}
        {camera && <Camera mode={camera} onFermer={() => setCamera(null)} onPrise={(p) => { setFichier(p.fichier); setDirect({ position: p.position }); setMessage(""); setCamera(null); }} />}
        {message && <p className="succes" role="status">{message}</p>}
        {file.length > 0 && <section><h2>En attente d'envoi</h2>
          <p><small>{connecte ? "L'envoi reprend dès que le réseau revient." : "Connectez-vous pour les envoyer."} D'ici là, ils ne sont pas scellés. Ils sont chiffrés : personne ne peut les ouvrir sur cet appareil, pas même vous.</small></p>
          <ul className="liste attente">{file.map((c) => (
            <li key={c.id}><span><strong>Capture du {instant(c.capturee_le)}</strong><small>{c.erreur ?? `${taille(c.taille)}, chiffrée`}</small></span><button className="lien rouge" onClick={() => abandonner(c.id)}>Supprimer</button></li>))}</ul>
          {connecte ? <button onClick={envoyer}>Envoyer maintenant</button> : <Link className="bouton" to="/connexion">Se connecter</Link>}
        </section>}
      </main>
    </>
  );
}
