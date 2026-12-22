import { useState, type FormEvent, type ReactNode } from "react";
import { api, session } from "../api";
import Confirmation, { Fenetre, type Question } from "../composants/Confirmation";
import { ROLES, texteErreur, useDonnees, useTitre } from "../outils";
import type { Moi, Options } from "../types";

export default function Compte({ moi, recharger }: { moi: Moi; recharger: () => Promise<void> }) {
  useTitre("Mon compte");
  const { donnees: options } = useDonnees<Options>("/public/options");
  const [passe, setPasse] = useState({ actuel: "", mot_de_passe: "" });
  const [preparation, setPreparation] = useState<{ secret: string; qr: string } | null>(null);
  const [code, setCode] = useState("");
  const [secours, setSecours] = useState<string[] | null>(null);
  const [demande, setDemande] = useState<{ titre: string; action: string; faire: (mdp: string) => Promise<void> } | null>(null);
  const [question, setQuestion] = useState<Question | null>(null);
  const [adresse, setAdresse] = useState({ email: "", mot_de_passe: "" });
  const [message, setMessage] = useState("");
  const [erreur, setErreur] = useState("");

  const agir = async (action: () => Promise<void>, succes = "") => {
    setErreur(""); setMessage("");
    try { await action(); setMessage(succes); return true; } catch (e) { setErreur(texteErreur(e)); return false; }
  };
  // Le compte n'est relu qu'ici : sinon l'écran changerait avant que les codes soient notés.
  const noterCodes = () => { setSecours(null); void recharger(); };
  const changer = (e: FormEvent) => {
    e.preventDefault();
    void agir(async () => {
      const { access_token } = await api.post<{ access_token: string }>("/moi/mot-de-passe", passe);
      session.remplacer(access_token);
      setPasse({ actuel: "", mot_de_passe: "" });
    }, "Mot de passe changé. Vos autres sessions sont fermées.");
  };
  const activer = (e: FormEvent) => {
    e.preventDefault();
    void agir(async () => {
      setSecours((await api.post<{ codes_secours: string[] }>("/moi/double-facteur/activer", { code })).codes_secours);
      setPreparation(null); setCode("");
    });
  };
  const supprimer = () => setQuestion({
    titre: "Supprimer votre compte ?", danger: true, action: "Continuer",
    texte: "Tous vos dossiers, preuves et messages seront effacés, sans retour possible. Exportez-les avant si vous en avez besoin.",
    faire: () => setDemande({ titre: "Supprimer définitivement", action: "Supprimer mon compte", faire: async (mot_de_passe) => { await api.post("/moi/supprimer", { mot_de_passe }); session.fermer(); } }),
  });

  return (
    <>
      <div className="titre"><div><h1>Mon compte</h1><p>{moi.nom}, {ROLES[moi.role].toLowerCase()}, {moi.email}</p></div></div>
      {erreur && <p className="erreur" role="alert">{erreur}</p>}
      {message && <p className="succes" role="status">{message}</p>}
      {moi.double_facteur_requis && <p className="info"><strong>Une étape avant d'ouvrir vos dossiers :</strong> activez la double authentification. Elle protège les personnes qui vous confient leurs preuves.</p>}

      <section className="carte"><h2>Double authentification</h2>
        <p>{moi.double_facteur ? `Active. Il vous reste ${moi.codes_restants} codes de secours.` : "Un code de votre téléphone est demandé en plus du mot de passe. Une personne qui connaît votre mot de passe ne peut alors pas entrer."}</p>
        {!preparation && <div className="actions gauche">{moi.double_facteur
          ? !moi.double_facteur_impose && <button onClick={() => setDemande({ titre: "Désactiver la double authentification", action: "Désactiver", faire: async (mot_de_passe) => { await api.post("/moi/double-facteur/retirer", { mot_de_passe }); await recharger(); } })}>Désactiver</button>
          : <button className="principal" onClick={() => setDemande({ titre: "Activer la double authentification", action: "Continuer", faire: async (mot_de_passe) => setPreparation(await api.post("/moi/double-facteur", { mot_de_passe })) })}>Activer</button>}</div>}
        {preparation && <form onSubmit={activer} className="qr">
          <img src={preparation.qr} alt="QR code à scanner avec une application d'authentification" />
          <div><p>Scannez ce code avec une application d'authentification, ou saisissez cette clé :</p><code className="hachage">{preparation.secret}</code>
            <label className="court">Code à six chiffres<input required inputMode="numeric" autoComplete="one-time-code" maxLength={7} value={code} onChange={(e) => setCode(e.target.value)} /></label>
            <div className="actions gauche"><button type="button" onClick={() => setPreparation(null)}>Annuler</button><button className="principal">Valider le code</button></div></div>
        </form>}
      </section>

      <form className="carte" onSubmit={changer}><h2>Mot de passe</h2>
        <div className="deux">
          <label>Mot de passe actuel<input type="password" required autoComplete="current-password" value={passe.actuel} onChange={(e) => setPasse({ ...passe, actuel: e.target.value })} /></label>
          <label>Nouveau mot de passe<input type="password" required minLength={10} autoComplete="new-password" value={passe.mot_de_passe} onChange={(e) => setPasse({ ...passe, mot_de_passe: e.target.value })} /><small>10 caractères au minimum</small></label>
        </div>
        <div className="actions gauche"><button>Changer le mot de passe</button></div></form>

      <section className="carte"><h2>Adresse e-mail</h2>
        <p>{moi.email} <span className={`statut ${moi.email_confirme ? "actif" : "invite"}`}>{moi.email_confirme ? "confirmée" : "pas encore confirmée"}</span></p>
        {!moi.email_confirme && <><p><small>Ouvrez le lien envoyé à cette adresse. Sans confirmation, vous ne pourrez plus vous reconnecter.</small></p>
          <div className="actions gauche"><button onClick={() => agir(async () => { await api.post("/moi/confirmation"); }, "Un nouveau lien arrive dans la minute.")}>Renvoyer le lien</button></div></>}
        <details><summary>Changer d'adresse</summary>
          <form className="pile" onSubmit={(e) => { e.preventDefault(); void agir(async () => { await api.post("/moi/email", adresse); setAdresse({ email: "", mot_de_passe: "" }); await recharger(); }, "Adresse changée. Utilisez-la pour vous connecter."); }}>
            <div className="deux"><label>Nouvelle adresse<input type="email" required value={adresse.email} onChange={(e) => setAdresse({ ...adresse, email: e.target.value })} /></label>
              <label>Confirmez avec votre mot de passe<input type="password" required autoComplete="current-password" value={adresse.mot_de_passe} onChange={(e) => setAdresse({ ...adresse, mot_de_passe: e.target.value })} /></label></div>
            <div className="actions gauche"><button>Changer d'adresse</button></div></form></details></section>

      <section className="carte"><h2>E-mails</h2>
        <label className="case"><input type="checkbox" checked={moi.courriels_actifs} onChange={(e) => { const courriels_actifs = e.target.checked; void agir(async () => { await api.patch("/moi", { courriels_actifs }); await recharger(); }); }} />
          <span>Me prévenir par e-mail<small>L'e-mail ne cite ni dossier, ni nom, ni preuve. {moi.role === "declarant" && "Laissez cette case vide si quelqu'un surveille votre messagerie."}</small></span></label>
        {options && !options.courriels && <p className="info">Ce serveur n'envoie pas encore d'e-mails. L'administrateur peut les activer dans Réglages.</p>}</section>

      {moi.role === "declarant" ? <section className="carte"><h2>Supprimer le compte</h2><p>Efface vos dossiers, vos preuves et vos messages.</p>
        <div className="actions gauche"><button className="lien rouge" onClick={supprimer}>Supprimer mon compte</button></div></section>
        : !["admin", "editeur"].includes(moi.role) && <p><small>Vos constats et vos messages font partie des dossiers des déclarants. Pour fermer votre compte, écrivez à l'administrateur.</small></p>}

      {secours && <Fenetre titre="Vos codes de secours" onFermer={noterCodes}>
        <p>Chacun remplace une fois votre téléphone, si vous le perdez. Notez-les maintenant : ils ne seront plus affichés.</p>
        <ul className="secours">{secours.map((c) => <li key={c}><code>{c}</code></li>)}</ul>
        <div className="actions"><button className="principal" onClick={noterCodes}>Je les ai notés</button></div></Fenetre>}
      {question && <Confirmation question={question} onFermer={() => setQuestion(null)} />}
      {demande && <MotDePasse key={demande.titre} titre={demande.titre} action={demande.action} faire={demande.faire} onFermer={() => setDemande(null)} />}
    </>
  );
}

function MotDePasse({ titre, action, faire, onFermer }: { titre: string; action: string; faire: (mdp: string) => Promise<void>; onFermer: () => void }): ReactNode {
  const [valeur, setValeur] = useState("");
  const [erreur, setErreur] = useState("");
  return (
    <Fenetre titre={titre} onFermer={onFermer}>
      <form className="pile" onSubmit={async (e) => { e.preventDefault(); try { await faire(valeur); onFermer(); } catch (err) { setErreur(texteErreur(err)); } }}>
        <label>Votre mot de passe<input type="password" required autoFocus autoComplete="current-password" value={valeur} onChange={(e) => setValeur(e.target.value)} /></label>
        {erreur && <p className="erreur" role="alert">{erreur}</p>}
        <div className="actions"><button type="button" onClick={onFermer}>Annuler</button><button className="principal">{action}</button></div>
      </form>
    </Fenetre>
  );
}
