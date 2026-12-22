import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, telecharger } from "../api";
import Camera, { type Mode } from "../composants/Camera";
import Confirmation, { Fenetre, type Question } from "../composants/Confirmation";
import Empreinte, { Hachage } from "../composants/Empreinte";
import Simulation from "../composants/Simulation";
import { AVIS_LUS, empreinte, instant, jour, NATURES, ROLES, taille, texteErreur, useDonnees, useTempsReel, useTitre } from "../outils";
import { ChoixDelai } from "./Delais";
import type { Constat, Dossier as TypeDossier, Entree, Message, Personne, Preuve } from "../types";

const ONGLETS = { preuves: "Preuves", equipe: "Équipe", messages: "Messages", delais: "Délais", constats: "Constats", registre: "Registre" };
type Onglet = keyof typeof ONGLETS;
interface Outils {
  d: TypeDossier; base: string; version: number;
  agir: (action: () => Promise<TypeDossier | void>) => Promise<boolean>;
  demander: (q: Question) => void;
}

export default function Dossier() {
  const { id } = useParams();
  const base = `/dossiers/${id}`;
  const { donnees: d, setDonnees, erreur, recharger } = useDonnees<TypeDossier>(base);
  const [params, setParams] = useSearchParams();
  const onglet = (params.get("vue") ?? "preuves") as Onglet;
  const [echec, setEchec] = useState("");
  const [question, setQuestion] = useState<Question | null>(null);
  const [version, setVersion] = useState(0);
  const [edition, setEdition] = useState<{ titre: string; nature: string; description: string } | null>(null);
  const naviguer = useNavigate();
  useEffect(() => {
    void api.post("/notifications/lues", { dossier_id: id }).then(() => window.dispatchEvent(new Event(AVIS_LUS))).catch(() => undefined);
  }, [id]);
  useTitre(d?.titre ?? "Dossier");
  useTempsReel(() => { void recharger(); setVersion((v) => v + 1); });

  if (!d || erreur) return erreur ? <p className="erreur" role="alert">{erreur} <Link to="/dossiers">Retour aux dossiers</Link></p> : <p>Chargement…</p>;
  const agir = async (action: () => Promise<TypeDossier | void>) => {
    setEchec("");
    try { const vue = await action(); if (vue) setDonnees(vue); setVersion((v) => v + 1); return true; } catch (e) { setEchec(texteErreur(e)); return false; }
  };
  const outils: Outils = { d, base, version, agir, demander: setQuestion };
  const supprimer = () => setQuestion({
    titre: "Supprimer ce dossier ?", danger: true, action: "Supprimer définitivement",
    texte: "Les preuves, messages et constats seront effacés. Leurs certificats ne pourront plus être vérifiés. Pensez à exporter le dossier avant.",
    faire: () => void agir(async () => { await api.supprimer(base); naviguer("/dossiers"); }),
  });

  return (
    <>
      <p className="retour"><Link to="/dossiers">Dossiers</Link></p>
      <div className="titre">
        <div><h1>{d.titre}</h1><p>{NATURES[d.nature]}{d.mon_role !== "declarant" && `, dossier de ${d.declarant}`}</p></div>
        <div className="actions">
          {d.mon_role === "declarant" && <button onClick={() => setEdition({ titre: d.titre, nature: d.nature, description: d.description })}>Modifier</button>}
          <button onClick={() => agir(() => telecharger(`${base}/synthese`, "synthese_du_dossier.pdf"))}>Synthèse PDF</button>
          {d.mon_role !== "association" && <button onClick={() => agir(() => telecharger(`${base}/export`, "dossier_scelle.zip"))}>Exporter le dossier</button>}
          {d.mon_role === "declarant" && <button className="lien rouge" onClick={supprimer}>Supprimer</button>}
        </div>
      </div>
      {d.description && <p className="contexte">{d.description}</p>}
      <nav className="onglets" aria-label="Outils du dossier">
        {(Object.keys(ONGLETS) as Onglet[]).map((o) => (
          <button key={o} aria-current={o === onglet ? "page" : undefined} onClick={() => setParams({ vue: o }, { replace: true })}>
            {ONGLETS[o]}{o === "preuves" && d.preuves.length > 0 && ` ${d.preuves.length}`}</button>))}
      </nav>
      {echec && <p className="erreur" role="alert">{echec}</p>}
      {{
        preuves: <Preuves {...outils} />, equipe: <Equipe {...outils} />, messages: <Messages {...outils} />,
        delais: <Delais {...outils} />, constats: <Constats {...outils} />, registre: <Registre {...outils} />,
      }[onglet] ?? <Preuves {...outils} />}
      {edition && <Fenetre titre="Modifier le dossier" onFermer={() => setEdition(null)}>
        <form className="pile" onSubmit={async (e) => { e.preventDefault(); await agir(() => api.put<TypeDossier>(base, edition)); setEdition(null); }}>
          <label>Titre<input required maxLength={160} value={edition.titre} onChange={(e) => setEdition({ ...edition, titre: e.target.value })} /></label>
          <label>Situation<select value={edition.nature} onChange={(e) => setEdition({ ...edition, nature: e.target.value })}>{Object.entries(NATURES).map(([c, t]) => <option key={c} value={c}>{t}</option>)}</select></label>
          <label>Ce qui se passe<textarea rows={4} maxLength={5000} value={edition.description} onChange={(e) => setEdition({ ...edition, description: e.target.value })} /></label>
          <div className="actions"><button type="button" onClick={() => setEdition(null)}>Annuler</button><button className="principal">Enregistrer</button></div>
        </form></Fenetre>}
      {question && <Confirmation question={question} onFermer={() => setQuestion(null)} />}
    </>
  );
}

// --- Preuves et chronologie ---------------------------------------------------

function Preuves({ d, base, agir, demander }: Outils) {
  const [ouverte, setOuverte] = useState<string | null>(null);
  const [fait, setFait] = useState({ date: "", texte: "" });
  const [envoi, setEnvoi] = useState("");
  const [correction, setCorrection] = useState<{ id: string; date: string; texte: string } | null>(null);
  const [camera, setCamera] = useState<Mode | null>(null);
  const peutRaconter = d.mon_role !== "commissaire";

  const deposer = async (fichiers: Iterable<File> | null, fait_id?: string, position?: string) => {
    for (const fichier of Array.from(fichiers ?? [])) {
      setEnvoi(fichier.name);
      const reussi = await agir(async () => {
        const corps = new FormData();
        corps.append("fichier", fichier, fichier.name);
        corps.append("sha256", await empreinte(fichier));
        corps.append("cle_envoi", crypto.randomUUID());
        corps.append("capturee_le", new Date(fichier.lastModified).toISOString());
        corps.append("directe", String(position !== undefined));
        corps.append("position", position ?? "");
        if (fait_id) corps.append("fait_id", fait_id);
        await api.post(`${base}/preuves`, corps);
        return api.get<TypeDossier>(base);
      });
      if (!reussi) break;
    }
    setEnvoi("");
  };
  const ajouter = async (e: FormEvent) => {
    e.preventDefault();
    if (await agir(() => api.post<TypeDossier>(`${base}/faits`, fait))) setFait({ date: "", texte: "" });
  };
  // De simples fonctions, pas des composants : sinon React recréerait le champ à chaque mise à
  // jour en direct, et un fichier en cours de choix serait perdu.
  const depot = (texte: string, fait_id?: string) => (
    <label className={`bouton fichier ${fait_id ? "" : "principal"}`}>{texte}
      <input type="file" multiple disabled={!!envoi} onChange={(e) => { void deposer(e.target.files, fait_id); e.target.value = ""; }} /></label>);
  const grille = (preuves: Preuve[]) => preuves.length > 0 && (
    <ul className="preuves">{preuves.map((p) => (
      <li key={p.id}><button onClick={() => setOuverte(p.id)}><Empreinte valeur={p.scelle.sha256} />
        <strong>{p.nom}</strong><small>Scellée le {instant(p.scelle.date)}</small></button></li>))}</ul>);
  const libres = d.preuves.filter((p) => !p.fait_id);
  const choisie = d.preuves.find((p) => p.id === ouverte);

  return (
    <>
      <div className="actions gauche">{depot(envoi ? `Scellement de ${envoi}…` : "Sceller des preuves")}<button onClick={() => setCamera("photo")}>Photographier</button><button onClick={() => setCamera("video")}>Filmer</button><button onClick={() => setCamera("son")}>Enregistrer un son</button></div>
      {camera && <Camera mode={camera} onFermer={() => setCamera(null)} onPrise={(p) => { setCamera(null); void deposer([p.fichier], undefined, p.position); }} />}
      {d.preuves.length === 0 && d.faits.length === 0 && <p className="vide">Commencez par sceller une preuve, ou racontez un premier fait daté ci-dessous.</p>}
      {libres.length > 0 && <section><h2>Preuves à classer</h2>{grille(libres)}</section>}
      {d.faits.length > 0 && <section><h2>Chronologie</h2>
        <ol className="chronologie">{d.faits.map((f) => (
          <li key={f.id}><time dateTime={f.date}>{jour(f.date)}</time><div><p>{f.texte}</p>
            {grille(d.preuves.filter((p) => p.fait_id === f.id))}
            <div className="actions gauche">{depot("Ajouter une preuve", f.id)}
              {f.modifiable && <button className="lien" onClick={() => setCorrection({ id: f.id, date: f.date, texte: f.texte })}>Corriger ce fait</button>}
              {f.modifiable && <button className="lien" onClick={() => demander({ titre: "Retirer ce fait ?", texte: "Ses preuves restent dans le dossier, à classer.", action: "Retirer", danger: true, faire: () => void agir(() => api.supprimer<TypeDossier>(`${base}/faits/${f.id}`)) })}>Retirer ce fait</button>}</div>
          </div></li>))}</ol></section>}
      {peutRaconter && <form className="carte" onSubmit={ajouter}><h2>Ajouter un fait</h2>
        <label className="court">Date<input type="date" required value={fait.date} onChange={(e) => setFait({ ...fait, date: e.target.value })} /></label>
        <label>Ce qui s'est passé<textarea required rows={3} maxLength={3000} value={fait.texte} onChange={(e) => setFait({ ...fait, texte: e.target.value })} /></label>
        <div className="actions gauche"><button>Ajouter à la chronologie</button></div></form>}
      {correction && <Fenetre titre="Corriger ce fait" onFermer={() => setCorrection(null)}>
        <form className="pile" onSubmit={async (e) => { e.preventDefault(); const { id, ...corps } = correction; await agir(() => api.put<TypeDossier>(`${base}/faits/${id}`, corps)); setCorrection(null); }}>
          <label className="court">Date<input type="date" required value={correction.date} onChange={(e) => setCorrection({ ...correction, date: e.target.value })} /></label>
          <label>Ce qui s'est passé<textarea required rows={4} maxLength={3000} value={correction.texte} onChange={(e) => setCorrection({ ...correction, texte: e.target.value })} /></label>
          <p><small>Le registre gardera la date de cette correction, sans l'ancien texte.</small></p>
          <div className="actions"><button type="button" onClick={() => setCorrection(null)}>Annuler</button><button className="principal">Enregistrer la correction</button></div>
        </form></Fenetre>}
      {choisie && <FichePreuve key={choisie.id} p={choisie} outils={{ d, base, agir, demander, version: 0 }} onFermer={() => setOuverte(null)} />}
    </>
  );
}

function FichePreuve({ p, outils: { d, base, agir, demander }, onFermer }: { p: Preuve; outils: Outils; onFermer: () => void }) {
  const [url, setUrl] = useState("");
  const [description, setDescription] = useState(p.description);
  const [fait, setFait] = useState(p.fait_id ?? "");
  const mienne = d.mon_role === "declarant" || p.auteur.id === d.moi;
  const chemin = `${base}/preuves/${p.id}`;
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  const genre = p.type_mime.split("/")[0];

  return (
    <Fenetre titre={p.nom} onFermer={onFermer}>
      {url && genre === "image" && <img className="apercu" src={url} alt={p.description || p.nom} />}
      {url && genre === "video" && <video className="apercu" src={url} controls />}
      {url && genre === "audio" && <audio src={url} controls />}
      {!url && ["image", "video", "audio"].includes(genre) && <button onClick={() => agir(async () => setUrl(URL.createObjectURL(await api.fichier(`${chemin}/fichier`))))}>Afficher (inscrit au registre)</button>}
      <Empreinte valeur={p.scelle.sha256} grande /><Hachage valeur={p.scelle.sha256} />
      <dl>
        <div><dt>Scellée le</dt><dd>{instant(p.scelle.date)}</dd></div>
        <div><dt>Capturée le (déclaré)</dt><dd>{p.capturee_le ? instant(p.capturee_le) : "Non indiqué"}</dd></div>
        <div><dt>Déposée par</dt><dd>{p.auteur.nom}, {ROLES[p.auteur.role].toLowerCase()}</dd></div>
        <div><dt>Registre</dt><dd>Entrée n° {p.scelle.numero}, {taille(p.scelle.taille)}</dd></div>
        <div><dt>Code</dt><dd><Link to={`/verifier/${p.scelle.code}`}>{p.scelle.code}</Link></dd></div>
        <div><dt>Origine (déclarée)</dt><dd>{p.directe ? "Caméra ou micro de Scellé" : "Fichier choisi sur l'appareil"}</dd></div>
        {p.origine && <div><dt>Autres infos (déclarées)</dt><dd>{p.origine}</dd></div>}
      </dl>
      {mienne ? <>
        <label>Description<textarea rows={2} maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} /></label>
        <label>Fait lié<select value={fait} onChange={(e) => setFait(e.target.value)}><option value="">Aucun</option>{d.faits.map((f) => <option key={f.id} value={f.id}>{jour(f.date)} : {f.texte.slice(0, 50)}</option>)}</select></label>
      </> : p.description && <p>{p.description}</p>}
      <div className="actions">
        {d.mon_role === "declarant" && <button className="lien rouge" onClick={() => { onFermer(); demander({ titre: "Supprimer cette preuve ?", texte: "Le fichier sera effacé. Le registre gardera la trace de sa suppression, sans son contenu.", action: "Supprimer la preuve", danger: true, faire: () => void agir(() => api.supprimer<TypeDossier>(chemin)) }); }}>Supprimer</button>}
        <button onClick={() => agir(() => telecharger(`${chemin}/fichier`, p.nom))}>Télécharger l'original</button>
        <button onClick={() => agir(() => telecharger(`${chemin}/certificat`, `certificat_${p.scelle.code}.pdf`))}>Certificat PDF</button>
        {mienne && <button className="principal" disabled={description === p.description && fait === (p.fait_id ?? "")} onClick={async () => { if (await agir(() => api.put<TypeDossier>(chemin, { description, fait_id: fait || null }))) onFermer(); }}>Enregistrer</button>}
      </div>
    </Fenetre>
  );
}

// --- Équipe -------------------------------------------------------------------

const STATUTS = { propose: "Proposé, votre accord est attendu", invite: "Invité, réponse attendue", actif: "Accès ouvert", refuse: "Demande refusée", revoque: "Accès fermé" };

function Equipe({ d, base, agir, demander }: Outils) {
  const { donnees: pros } = useDonnees<Personne[]>("/professionnels");
  const declarant = d.mon_role === "declarant";
  const peutAjouter = declarant || d.mon_role === "association";
  const decider = (id: string, decision: string) => agir(() => api.patch<TypeDossier>(`${base}/acces/${id}`, { decision }));
  const pris = new Set(d.equipe.filter((m) => !["refuse", "revoque"].includes(m.statut)).map((m) => m.id));
  const disponibles = pros?.filter((p) => !pris.has(p.id) && p.id !== d.moi);
  return (
    <>
      <section><h2>Qui voit ce dossier</h2>
        <ul className="liste plate">
          <li><span><strong>{d.declarant}</strong><small>Déclarant</small></span><span className="statut actif">Titulaire du dossier</span></li>
          {d.equipe.map((m) => (
            <li key={m.id}><span><strong>{m.nom}</strong><small>{ROLES[m.role]}, {m.organisation}</small></span><span className={`statut ${m.statut}`}>{declarant || m.statut !== "propose" ? STATUTS[m.statut] : "Proposé au déclarant"}</span>
              {declarant && m.statut === "propose" && <span className="actions"><button onClick={() => decider(m.id, "refuser")}>Refuser</button><button className="principal" onClick={() => decider(m.id, "accepter")}>Inviter</button></span>}
              {declarant && ["invite", "actif"].includes(m.statut) && <button onClick={() => demander({ titre: `Fermer l'accès de ${m.nom} ?`, texte: "Cette personne ne verra plus rien du dossier, dès maintenant. Les fichiers qu'elle a déjà téléchargés restent chez elle.", action: "Fermer l'accès", danger: true, faire: () => void decider(m.id, "revoquer") })}>Fermer l'accès</button>}
            </li>))}
        </ul></section>
      {peutAjouter && <section><h2>{declarant ? "Demander de l'aide" : "Orienter vers un professionnel"}</h2>
        <p><small>{declarant ? "Avant d'accepter, la personne voit seulement votre nom et le type de situation." : "Le déclarant devra donner son accord avant toute invitation."}</small></p>
        {disponibles && disponibles.length > 0 && <ul className="liste plate">{disponibles.map((p) => (
          <li key={p.id}><span><strong>{p.nom}</strong><small>{ROLES[p.role]}, {p.organisation}</small></span><span>{p.ville}</span>
            <button onClick={() => agir(() => api.post<TypeDossier>(`${base}/acces`, { utilisateur_id: p.id }))}>{declarant ? "Inviter" : "Proposer"}</button></li>))}</ul>}
        {disponibles?.length === 0 && <p className="vide">Aucun autre professionnel n'est inscrit pour le moment.</p>}</section>}
    </>
  );
}

// --- Messages -----------------------------------------------------------------

function Messages({ d, base, version }: Outils) {
  const declarant = d.mon_role === "declarant";
  const canaux = [{ id: "", nom: "Toute l'équipe" }, ...(declarant
    ? d.equipe.filter((m) => ["actif", "revoque"].includes(m.statut)).map((m) => ({ id: m.id, nom: `${m.nom} seul${m.role === "association" ? "e" : ""}` }))
    : [{ id: d.moi, nom: `${d.declarant}, en privé` }])];
  const [canal, setCanal] = useState("");
  const { donnees, erreur, recharger } = useDonnees<Message[]>(`${base}/messages${canal ? `?canal=${canal}` : ""}`);
  const [texte, setTexte] = useState("");
  const [piece, setPiece] = useState<File | null>(null);
  const [echec, setEchec] = useState("");
  const fil = useRef<HTMLDivElement>(null);
  const ferme = d.equipe.find((m) => m.id === canal)?.statut === "revoque";
  useEffect(() => { if (version) void recharger(); }, [version, recharger]);
  useEffect(() => { fil.current?.scrollTo({ top: fil.current.scrollHeight }); }, [donnees?.length]);
  async function envoyer(e: FormEvent) {
    e.preventDefault(); setEchec("");
    try {
      if (piece) {
        const corps = new FormData();
        corps.append("fichier", piece, piece.name); corps.append("texte", texte);
        if (canal) corps.append("canal", canal);
        await api.post(`${base}/messages/piece`, corps);
      } else await api.post(`${base}/messages`, { texte, canal: canal || null });
      setTexte(""); setPiece(null); await recharger(); } catch (err) { setEchec(texteErreur(err)); }
  }
  return (
    <section className="carte">
      <div className="canaux" role="group" aria-label="Conversation">{canaux.map((c) => <button key={c.id} aria-pressed={c.id === canal} onClick={() => setCanal(c.id)}>{c.nom}</button>)}</div>
      <div className="fil" ref={fil} role="log" tabIndex={0} aria-label="Messages">
        {erreur && <p className="erreur">{erreur}</p>}
        {donnees?.length === 0 && <p className="vide">{canal ? "Échange privé : le reste de l'équipe ne le voit pas." : "Aucun message. Toute l'équipe lira celui que vous écrirez ici."}</p>}
        {donnees?.map((m) => <article key={m.id} className={m.moi ? "moi" : ""}><header>{m.moi ? "Vous" : m.auteur} <small>{!m.moi && `${ROLES[m.role]}, `}{instant(m.date)}</small></header>{m.texte && <p>{m.texte}</p>}
          {m.piece && <button className="lien" onClick={() => telecharger(`${base}/messages/${m.id}/piece`, m.piece!.nom).catch((err) => setEchec(texteErreur(err)))}>{m.piece.nom} ({taille(m.piece.taille)})</button>}</article>)}
      </div>
      {ferme ? <p className="info">L'accès de cette personne est fermé. Vous gardez vos anciens échanges.</p> : (
        <form onSubmit={envoyer}><label>Votre message<textarea required={!piece} rows={2} maxLength={4000} value={texte} onChange={(e) => setTexte(e.target.value)} /></label>
          {echec && <p className="erreur" role="alert">{echec}</p>}
          <div className="actions"><label className="bouton fichier">{piece ? piece.name : "Joindre un document"}<input type="file" onChange={(e) => { setPiece(e.target.files?.[0] ?? null); e.target.value = ""; }} /></label>
            {piece && <button type="button" className="lien" onClick={() => setPiece(null)}>Retirer</button>}
            <button className="principal" disabled={!texte.trim() && !piece}>Envoyer</button></div>
          <p><small>Un document joint est chiffré, mais pas scellé. Pour une preuve, utilisez l'onglet Preuves.</small></p></form>)}
    </section>
  );
}

// --- Délais -------------------------------------------------------------------

function Delais({ d, base, agir }: Outils) {
  const [delai, setDelai] = useState({ regle: "", depart: "" });
  const [libre, setLibre] = useState({ libelle: "", date: "" });
  const gere = d.mon_role === "avocat" || d.mon_role === "association";
  return (
    <>
      {d.echeances.length === 0 && <p className="vide">Aucune échéance.{!gere && " L'avocat ou l'association les ajoutera ici."}</p>}
      {d.echeances.map((e) => (
        <article className={`carte echeance ${e.faite ? "faite" : ""}`} key={e.id}>
          <div className="titre"><div><h2>{e.libelle}</h2><p>{jour(e.date)}</p></div>
            <strong className={`jours ${e.faite ? "" : e.jours < 0 ? "depasse" : e.jours <= 7 ? "urgent" : ""}`}>{e.faite ? "Terminée" : e.jours < 0 ? "Dépassée" : e.jours === 0 ? "Aujourd'hui" : `J−${e.jours}`}</strong></div>
          {e.etapes.length > 0 && <details><summary>Détail du calcul</summary><ol>{e.etapes.map((x, i) => <li key={i}>{x.texte} <small>{x.article}</small></li>)}</ol></details>}
          {gere && <div className="actions gauche"><button onClick={() => agir(() => api.patch<TypeDossier>(`${base}/echeances/${e.id}`, { faite: !e.faite }))}>{e.faite ? "Rouvrir" : "Marquer comme terminée"}</button></div>}
        </article>))}
      {gere && <form className="carte" onSubmit={async (e) => { e.preventDefault(); if (await agir(() => api.post<TypeDossier>(`${base}/delais`, delai))) setDelai({ regle: "", depart: "" }); }}>
        <h2>Calculer un délai légal</h2><ChoixDelai valeur={delai} onChange={setDelai} />
        <div className="actions gauche"><button className="principal">Calculer et ajouter</button></div></form>}
      {gere && <form className="carte" onSubmit={async (e) => { e.preventDefault(); if (await agir(() => api.post<TypeDossier>(`${base}/echeances`, libre))) setLibre({ libelle: "", date: "" }); }}>
        <h2>Ajouter une autre date</h2><div className="deux">
          <label>Objet<input required maxLength={200} value={libre.libelle} onChange={(e) => setLibre({ ...libre, libelle: e.target.value })} /></label>
          <label>Date<input type="date" required value={libre.date} onChange={(e) => setLibre({ ...libre, date: e.target.value })} /></label></div>
        <div className="actions gauche"><button>Ajouter la date</button></div></form>}
    </>
  );
}

// --- Constats -----------------------------------------------------------------

function Constats({ d, base, agir, demander }: Outils) {
  const [edition, setEdition] = useState<Constat | "nouveau" | null>(null);
  const commissaire = d.mon_role === "commissaire";
  const chemin = (c: Constat) => `${base}/constats/${c.id}`;
  return (
    <>
      {d.constats.length === 0 && !edition && <p className="vide">{commissaire ? "Aucun constat. Rédigez le premier à partir des preuves scellées." : "Aucun constat. Invitez un commissaire de justice depuis l'onglet Équipe."}</p>}
      {d.constats.map((c) => edition !== null && edition !== "nouveau" && edition.id === c.id ? null : (
        <article className="carte" key={c.id}>
          <div className="titre"><div><h2>{c.titre}</h2><p>{c.auteur.nom}, {c.auteur.organisation}</p></div><span className={`statut ${c.scelle ? "actif" : "invite"}`}>{c.scelle ? `Signé le ${instant(c.scelle.date)}` : "Brouillon, visible par vous seul"}</span></div>
          <p className="texte">{c.observations}</p><p><small>{c.preuves.length} {c.preuves.length > 1 ? "pièces jointes" : "pièce jointe"}</small></p>
          {c.scelle ? <><Empreinte valeur={c.scelle.sha256} /><p><small>{c.signataire ? `Signé avec le certificat de « ${c.signataire} », délivré par ${c.signature_autorite ?? "une autorité non relevée"}${c.signature_reconnue ? ", autorité reconnue par ce site" : ". Ce site n'a pas contrôlé cette autorité"}.` : "Signé par la plateforme, au nom de ce compte."}</small></p><div className="actions gauche"><button className="principal" onClick={() => agir(() => telecharger(`${chemin(c)}/pdf`, `constat_${c.scelle?.code}.pdf`))}>Télécharger le PDF</button><Link to={`/verifier/${c.scelle.code}`}>Vérifier {c.scelle.code}</Link></div></>
            : <div className="actions gauche">
              <button className="principal" onClick={() => demander({ titre: "Signer ce constat ?", texte: "Chaque preuve sera recontrôlée, puis le PDF sera scellé. Il ne pourra plus être modifié.", action: "Signer et sceller", faire: () => void agir(() => api.post<TypeDossier>(`${chemin(c)}/signer`)) })}>Signer et sceller</button>
              {!c.a_signer && <button onClick={() => agir(() => api.post<TypeDossier>(`${chemin(c)}/preparer`))}>Signer avec mon certificat</button>}
              <button onClick={() => setEdition(c)}>Modifier</button>
              <button className="lien rouge" onClick={() => demander({ titre: "Abandonner ce brouillon ?", texte: "Le texte sera perdu. Les preuves ne changent pas.", action: "Abandonner", danger: true, faire: () => void agir(() => api.supprimer<TypeDossier>(chemin(c))) })}>Abandonner</button></div>}
          {c.a_signer && <div className="info pile"><p><strong>Signature avec votre certificat.</strong> Téléchargez ce PDF, signez-le dans votre logiciel de signature sans le réenregistrer autrement, puis importez-le.</p>
            <div className="actions gauche"><button onClick={() => agir(() => telecharger(`${chemin(c)}/a-signer`, "constat_a_signer.pdf"))}>Télécharger le PDF à signer</button>
              <label className="bouton principal fichier">Importer le PDF signé<input type="file" accept="application/pdf" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) { const corps = new FormData(); corps.append("fichier", f); void agir(() => api.post<TypeDossier>(`${chemin(c)}/importer`, corps)); } }} /></label></div></div>}
        </article>))}
      {commissaire && !edition && <div className="actions gauche"><button disabled={d.preuves.length === 0} onClick={() => setEdition("nouveau")}>Rédiger un constat</button></div>}
      {edition && <EditionConstat d={d} constat={edition === "nouveau" ? null : edition} onAnnuler={() => setEdition(null)}
        onEnregistrer={async (corps) => { if (await agir(() => edition === "nouveau" ? api.post<TypeDossier>(`${base}/constats`, corps) : api.put<TypeDossier>(chemin(edition), corps))) setEdition(null); }} />}
    </>
  );
}

function EditionConstat({ d, constat, onEnregistrer, onAnnuler }: { d: TypeDossier; constat: Constat | null; onEnregistrer: (c: object) => void; onAnnuler: () => void }) {
  const [champs, setChamps] = useState({ titre: constat?.titre ?? "", observations: constat?.observations ?? "", preuves: constat?.preuves ?? [] });
  const basculer = (id: string) => setChamps({ ...champs, preuves: champs.preuves.includes(id) ? champs.preuves.filter((p) => p !== id) : [...champs.preuves, id] });
  return (
    <form className="carte" onSubmit={(e) => { e.preventDefault(); onEnregistrer(champs); }}>
      <h2>{constat ? "Modifier le brouillon" : "Nouveau constat"}</h2>
      <label>Titre<input required maxLength={200} value={champs.titre} onChange={(e) => setChamps({ ...champs, titre: e.target.value })} /></label>
      <label>Observations<textarea required rows={7} maxLength={20000} value={champs.observations} onChange={(e) => setChamps({ ...champs, observations: e.target.value })} /></label>
      <fieldset><legend>Preuves jointes, dans l'ordre où vous les cochez</legend>{d.preuves.map((p) => (
        <label className="case" key={p.id}><input type="checkbox" checked={champs.preuves.includes(p.id)} onChange={() => basculer(p.id)} /><span>{p.nom}<small>{p.description || `Scellée le ${instant(p.scelle.date)}`}</small></span></label>))}</fieldset>
      <div className="actions"><button type="button" onClick={onAnnuler}>Annuler</button><button className="principal" disabled={champs.preuves.length === 0}>Enregistrer le brouillon</button></div>
    </form>
  );
}

// --- Registre -----------------------------------------------------------------

function Registre({ d, base, version }: Outils): ReactNode {
  const { donnees, erreur, recharger } = useDonnees<{ entrees: Entree[] }>(`${base}/registre`);
  useEffect(() => { if (version) void recharger(); }, [version, recharger]);
  if (erreur) return <p className="erreur">{erreur}</p>;
  const nomme = (id: string | null) => d.preuves.find((p) => p.id === id)?.nom ?? d.equipe.find((m) => m.id === id)?.nom ?? d.constats.find((c) => c.id === id)?.titre
    ?? d.faits.find((f) => f.id === id)?.texte.slice(0, 60) ?? d.echeances.find((e) => e.id === id)?.libelle;
  return (
    <section><p>Preuves, faits, échéances, accès, constats et exports laissent une trace signée, que personne ne peut modifier sans que cela se voie. Les messages n'y figurent pas, par discrétion.</p>
      <ol className="registre">{donnees?.entrees.map((e) => (
        <li key={e.numero} className={e.valide ? "" : "falsifiee"}><span className="numero">{e.numero}</span>
          <div><strong>{e.action}{nomme(e.objet) && ` : ${nomme(e.objet)}`}</strong><small>{e.acteur}, {instant(e.date)}</small>{!e.valide && <p className="erreur">Cette ligne a été modifiée après sa signature.</p>}</div>
          <Empreinte valeur={e.empreinte} /></li>))}</ol><Simulation /></section>
  );
}
