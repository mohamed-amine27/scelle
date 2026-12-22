import { Administrateurs } from "../composants/Administrateurs";
import { ROLES, useDonnees, useTitre } from "../outils";
import type { Role } from "../types";

interface Controle { titre: string; ok: boolean; conseil: string }
interface Etat { comptes: Partial<Record<Role, number>>; dossiers: number; essais: number; courriels: boolean; production: Controle[] }

/** Console de l'éditeur du service : les administrateurs du client et des chiffres, jamais un dossier. */
export default function Editeur() {
  useTitre("Console éditeur");
  const { donnees: e, erreur } = useDonnees<Etat>("/editeur");
  return (
    <>
      <h1>Console éditeur</h1>
      {erreur && <p className="erreur" role="alert">{erreur}</p>}
      {e && <section className="carte">
        <h2>Ce site</h2>
        <p>{e.dossiers} dossiers, dont vous ne voyez pas le contenu. {e.essais} essais en cours.</p>
        <p>{(["declarant", "association", "avocat", "commissaire", "admin"] as Role[]).map((r) => `${ROLES[r]} : ${e.comptes[r] ?? 0}`).join(" · ")}</p>
        {!e.courriels && <p className="erreur" role="alert">Les e-mails ne sont pas réglés : aucune invitation ne peut partir.</p>}
      </section>}
      {e && <Production controles={e.production} />}
      <Administrateurs editeur />
    </>
  );
}

/** Ce que l'application vérifie seule. Le reste (hébergement payant, audit, juriste) est dans le guide. */
function Production({ controles }: { controles: Controle[] }) {
  const faits = controles.filter((c) => c.ok).length;
  return (
    <section className="carte">
      <h2>Prêt pour la production : {faits} sur {controles.length}</h2>
      <ul className="liste plate">{controles.map((c) => (
        <li key={c.titre}><span><strong>{c.ok ? "✓" : "✗"} {c.titre}</strong>{c.conseil && <small>{c.conseil}</small>}</span></li>))}</ul>
    </section>
  );
}
