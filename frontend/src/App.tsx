import { useEffect, useState, type ReactNode } from "react";
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, session } from "./api";
import Avis from "./composants/Avis";
import { Bandeau } from "./composants/Essai";
import { PageSimulation } from "./composants/Simulation";
import { captures, cibles, useFile } from "./horsligne";
import { ROLES, useConnexionDirecte, useDonnees } from "./outils";
import Accueil from "./pages/Accueil";
import Administration from "./pages/Administration";
import Capture from "./pages/Capture";
import Compte from "./pages/Compte";
import Bienvenue from "./pages/Bienvenue";
import ConfirmerInscription from "./pages/Confirmer";
import Connexion from "./pages/Connexion";
import ControleExport from "./pages/ControleExport";
import Delais from "./pages/Delais";
import Dossier from "./pages/Dossier";
import Dossiers from "./pages/Dossiers";
import Editeur from "./pages/Editeur";
import Installation from "./pages/Installation";
import { Conditions, Confidentialite, MentionsLegales, Pied } from "./pages/Legal";
import MotDePasse from "./pages/MotDePasse";
import Reglages from "./pages/Reglages";
import Verifier from "./pages/Verifier";
import type { Moi, Role } from "./types";

export const accueil = (role: Role) => (role === "editeur" ? "/editeur" : role === "admin" ? "/administration" : "/dossiers");

export const Marque = () => <span className="marque"><img src="/icone.svg" alt="" width={28} height={28} />Scellé</span>;

/** Pour une personne en danger : quitte la page sans laisser le site dans le bouton « Retour ». */
function quitter() {
  session.fermer();
  location.replace("https://www.service-public.gouv.fr/");
}

type Page = (moi: Moi, recharger: () => Promise<void>) => ReactNode;
function Cadre({ children }: { children: Page }) {
  const { donnees: moi, erreur, recharger } = useDonnees<Moi>("/moi");
  const { file } = useFile();
  const bloque = moi?.double_facteur_requis ?? false; // double authentification à activer d'abord
  useConnexionDirecte(moi !== null && !bloque);

  async function deconnecter() {
    if (moi?.essai) {
      if (!confirm("Terminer l'essai ? Son contenu sera effacé maintenant.")) return;
      await api.post("/essai/terminer").catch(() => undefined);
    }
    const restantes = (await captures.lister().catch(() => [])).length;
    if (restantes && !confirm(`${restantes} capture(s) attendent d'être envoyées. Elles resteront sur cet appareil. Se déconnecter ?`)) return;
    await cibles.effacer().catch(() => undefined);
    session.fermer();
  }

  return (
    <>
      <header className="entete">
        <Link to={moi ? accueil(moi.role) : "/dossiers"}><Marque /></Link>
        <nav aria-label="Navigation principale">
          {bloque ? null : moi?.role === "editeur" ? <NavLink to="/editeur">Console éditeur</NavLink> : moi?.role === "admin" ? <><NavLink to="/administration">Administration</NavLink><NavLink to="/reglages">Réglages</NavLink></> : <>
            <NavLink to="/dossiers">Dossiers</NavLink>
            <NavLink to="/capture">Capturer{file.length > 0 && ` (${file.length} en attente)`}</NavLink>
          </>}
          <NavLink to="/verifier">Vérifier</NavLink>
        </nav>
        <div className="compte">
          {moi?.essai ? <span>{moi.nom}<small>{ROLES[moi.role]}</small></span> : moi && <Link to="/compte">{moi.nom}<small>{ROLES[moi.role]}</small></Link>}
          {moi && !bloque && <Avis />}
          <button className="lien" onClick={deconnecter}>{moi?.essai ? "Terminer l'essai" : "Se déconnecter"}</button>
          {moi?.role === "declarant" && <button className="danger" onClick={quitter}>Quitter vite</button>}
        </div>
      </header>
      {moi?.essai && <Bandeau />}
      <main>
        {moi && !moi.email_confirme && <p className="info">Confirmez votre adresse {moi.email} avec le lien reçu par e-mail. <Link to="/compte">Renvoyer le lien ou corriger l'adresse</Link></p>}
        {moi ? bloque ? <Compte moi={moi} recharger={recharger} /> : children(moi, recharger) : erreur ? <p className="erreur" role="alert">{erreur} <Link to="/capture">Capturer sans réseau</Link></p> : <p>Chargement…</p>}</main>
      <Pied />
    </>
  );
}

export default function App() {
  const [connecte, setConnecte] = useState(session.lire() !== null);
  const { pathname } = useLocation();
  const naviguer = useNavigate();
  useEffect(() => session.surFermeture(() => setConnecte(false)), []);
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);

  const prive = (page: Page) => (connecte ? <Cadre>{page}</Cadre> : <Navigate to="/connexion" replace />);
  const acces = (nouveau: boolean) => (connecte ? <Navigate to="/dossiers" replace />
    : <Connexion key={String(nouveau)} nouveau={nouveau} onConnexion={() => setConnecte(true)} />);
  /** Chaque rôle a son espace : l'éditeur et l'administrateur ne voient jamais les dossiers. */
  const reserve = (espace: string, page: Page) => prive((moi, recharger) =>
    accueil(moi.role) === espace ? page(moi, recharger) : <Navigate to={accueil(moi.role)} replace />);

  return (
    <Routes>
      <Route path="/" element={<Accueil connecte={connecte} />} />
      <Route path="/verifier/:code?" element={<Verifier />} />
      <Route path="/capture" element={<Capture connecte={connecte} />} />
      <Route path="/installation" element={<Installation onConnexion={(jeton) => { session.ouvrir(jeton, false); setConnecte(true); naviguer("/editeur"); }} />} />
      <Route path="/controler-export" element={<ControleExport />} />
      <Route path="/simulation" element={<PageSimulation />} />
      <Route path="/reglages" element={reserve("/administration", () => <Reglages />)} />
      <Route path="/delais" element={<Delais />} />
      <Route path="/bienvenue" element={<Bienvenue onConnexion={() => { setConnecte(true); naviguer("/dossiers", { replace: true }); }} />} />
      <Route path="/mot-de-passe-oublie" element={<MotDePasse etape="demande" />} />
      <Route path="/nouveau-mot-de-passe" element={<MotDePasse etape="choix" />} />
      <Route path="/compte" element={prive((moi, recharger) => <Compte moi={moi} recharger={recharger} />)} />
      <Route path="/confirmer" element={<ConfirmerInscription onConnexion={() => { setConnecte(true); naviguer("/dossiers", { replace: true }); }} />} />
      <Route path="/mentions-legales" element={<MentionsLegales />} />
      <Route path="/confidentialite" element={<Confidentialite />} />
      <Route path="/conditions" element={<Conditions />} />
      <Route path="/connexion" element={acces(false)} />
      <Route path="/inscription" element={acces(true)} />
      <Route path="/dossiers" element={reserve("/dossiers", (moi) => <Dossiers moi={moi} />)} />
      <Route path="/dossiers/:id" element={reserve("/dossiers", () => <Dossier />)} />
      <Route path="/administration" element={reserve("/administration", () => <Administration />)} />
      <Route path="/editeur" element={reserve("/editeur", () => <Editeur />)} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
