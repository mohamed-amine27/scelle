export class ErreurApi extends Error {
  constructor(public code: number, message: string) { super(message); }
}

const CLE = "scelle.session";
const ESSAI = "scelle.essai";
const FERMETURE = "scelle:fermeture";
/** Par défaut, la session s'efface avec l'onglet : utile sur un appareil partagé. */
export const session = {
  lire: () => sessionStorage.getItem(CLE) ?? localStorage.getItem(CLE),
  ouvrir: (jeton: string, garder: boolean) => (garder ? localStorage : sessionStorage).setItem(CLE, jeton),
  remplacer: (jeton: string) => (sessionStorage.getItem(CLE) ? sessionStorage : localStorage).setItem(CLE, jeton),
  fermer: () => {
    sessionStorage.removeItem(CLE);
    localStorage.removeItem(CLE);
    sessionStorage.removeItem(ESSAI);
    window.dispatchEvent(new Event(FERMETURE));
  },
  surFermeture: (action: () => void) => {
    window.addEventListener(FERMETURE, action);
    return () => window.removeEventListener(FERMETURE, action);
  },
};

/** Espace d'essai : une session par rôle, gardée le temps de l'onglet. */
export interface RoleEssai { nom: string; role: "declarant" | "association" | "avocat" | "commissaire"; jeton: string }
export const essai = {
  lire: (): RoleEssai[] => JSON.parse(sessionStorage.getItem(ESSAI) ?? "[]"),
  ouvrir: (roles: RoleEssai[]) => {
    localStorage.removeItem(CLE);
    sessionStorage.setItem(ESSAI, JSON.stringify(roles));
    session.ouvrir(roles[0].jeton, false);
  },
};

async function envoyer(methode: string, chemin: string, corps?: unknown): Promise<Response> {
  const jeton = session.lire();
  const entetes: Record<string, string> = jeton ? { Authorization: `Bearer ${jeton}` } : {};
  let contenu: BodyInit | undefined;
  if (corps instanceof FormData || corps instanceof URLSearchParams) contenu = corps;
  else if (corps !== undefined) {
    entetes["Content-Type"] = "application/json";
    contenu = JSON.stringify(corps);
  }
  let reponse: Response;
  try {
    reponse = await fetch(`/api${chemin}`, { method: methode, headers: entetes, body: contenu });
  } catch {
    throw new ErreurApi(0, "Pas de connexion au serveur.");
  }
  if (!reponse.ok) {
    if (reponse.status === 401 && jeton) session.fermer();
    const detail = (await reponse.json().catch(() => null))?.detail;
    throw new ErreurApi(reponse.status, typeof detail === "string" ? detail
      : Array.isArray(detail) ? "Certains champs sont vides ou invalides."
        : "Le serveur a rencontré une erreur. Réessayez.");
  }
  return reponse;
}

const json = async <T>(methode: string, chemin: string, corps?: unknown) => {
  const reponse = await envoyer(methode, chemin, corps);
  return (reponse.status === 204 ? undefined : await reponse.json()) as T;
};

export const api = {
  get: <T>(chemin: string) => json<T>("GET", chemin),
  post: <T>(chemin: string, corps?: unknown) => json<T>("POST", chemin, corps),
  put: <T>(chemin: string, corps: unknown) => json<T>("PUT", chemin, corps),
  patch: <T>(chemin: string, corps: unknown) => json<T>("PATCH", chemin, corps),
  supprimer: <T = void>(chemin: string) => json<T>("DELETE", chemin),
  fichier: async (chemin: string) => (await envoyer("GET", chemin)).blob(),
};

export async function telecharger(chemin: string, nom: string, corps?: unknown) {
  const url = URL.createObjectURL(corps ? await (await envoyer("POST", chemin, corps)).blob() : await api.fichier(chemin));
  Object.assign(document.createElement("a"), { href: url, download: nom }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
