import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { AVIS_LUS, instant, useDonnees, useTempsReel } from "../outils";
import { Fenetre } from "./Confirmation";

interface Notification { id: number; type: string; texte: string; date: string; lue: boolean; dossier_id: string | null; dossier: string | null }
const ONGLETS: Record<string, string> = {
  message: "messages", constat: "constats", echeance: "delais", proposition: "equipe", acceptee: "equipe", refusee: "equipe",
};
const cible = (n: Notification) => n.type === "compte" ? "/administration"
  : n.dossier_id ? `/dossiers/${n.dossier_id}?vue=${ONGLETS[n.type] ?? "preuves"}` : "/dossiers";

export default function Avis() {
  const { donnees, recharger } = useDonnees<{ non_lues: number; notifications: Notification[] }>("/notifications");
  const [ouvert, setOuvert] = useState(false);
  useTempsReel(() => void recharger());
  useEffect(() => {
    const relire = () => void recharger();
    window.addEventListener(AVIS_LUS, relire);
    return () => window.removeEventListener(AVIS_LUS, relire);
  }, [recharger]);
  async function fermer() {
    setOuvert(false);
    await api.post("/notifications/lues", {}).catch(() => undefined);
    await recharger();
  }
  const nombre = donnees?.non_lues ?? 0;
  return (
    <>
      <button className="lien" onClick={() => setOuvert(true)}>Nouveautés{nombre > 0 && <span className="pastille">{nombre}</span>}</button>
      {ouvert && <Fenetre titre="Nouveautés" onFermer={() => void fermer()}>
        {donnees?.notifications.length === 0 && <p className="vide">Rien de nouveau pour le moment.</p>}
        <ul className="avis">{donnees?.notifications.map((n) => (
          <li key={n.id} className={n.lue ? "" : "nouvelle"}><Link to={cible(n)} onClick={() => void fermer()}>{n.texte}</Link>
            <small>{n.dossier && `${n.dossier}, `}{instant(n.date)}</small></li>))}</ul>
        <div className="actions"><button onClick={() => void fermer()}>Fermer</button></div>
      </Fenetre>}
    </>
  );
}
