import { useCallback, useEffect, useRef, useState } from "react";
import { api, session } from "./api";
import type { Nature, Role } from "./types";

export const ROLES: Record<Role, string> = {
  declarant: "Déclarant", association: "Association", avocat: "Avocat",
  commissaire: "Commissaire de justice", admin: "Administrateur", editeur: "Éditeur",
};
export const NATURES: Record<Nature, string> = {
  harcelement: "Harcèlement", violences: "Violences", logement: "Logement", travail: "Travail",
  voisinage: "Voisinage", arnaque: "Arnaque", autre: "Autre situation",
};

export const texteErreur = (e: unknown) => (e instanceof Error ? e.message : "Erreur inattendue.");
// « T00:00 » : sans heure, JavaScript lirait la date en UTC et pourrait la décaler d'un jour.
export const jour = (iso: string) => new Date(`${iso}T00:00`).toLocaleDateString("fr-FR", { dateStyle: "long" });
export const instant = (iso: string) =>
  new Date(iso).toLocaleString("fr-FR", { dateStyle: "medium", timeStyle: "short" });
export const taille = (octets: number) =>
  octets < 1024 ? `${octets} octets` : octets < 1048576 ? `${Math.round(octets / 1024)} Ko`
    : `${(octets / 1048576).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} Mo`;

/** Empreinte calculée dans le navigateur : le fichier ne quitte pas l'appareil. */
export async function empreinte(donnees: Blob | ArrayBuffer): Promise<string> {
  if (!crypto.subtle) throw new Error("Votre navigateur exige une adresse https pour calculer une empreinte.");
  const octets = donnees instanceof Blob ? await donnees.arrayBuffer() : donnees;
  const resultat = new Uint8Array(await crypto.subtle.digest("SHA-256", octets));
  return Array.from(resultat, (o) => o.toString(16).padStart(2, "0")).join("");
}

export function useTitre(titre: string) {
  useEffect(() => { document.title = titre ? `${titre} | Scellé` : "Scellé"; }, [titre]);
}

export function useDonnees<T>(chemin: string | null) {
  const [donnees, setDonnees] = useState<T | null>(null);
  const [erreur, setErreur] = useState("");
  const demande = useRef(0);
  const recharger = useCallback(async () => {
    if (!chemin) return;
    const numero = ++demande.current; // ignore une réponse dépassée par une plus récente
    try {
      const recues = await api.get<T>(chemin);
      if (numero === demande.current) { setDonnees(recues); setErreur(""); }
    } catch (e) {
      if (numero === demande.current) setErreur(texteErreur(e));
    }
  }, [chemin]);
  useEffect(() => { setDonnees(null); void recharger(); }, [recharger]);
  return { donnees, setDonnees, erreur, recharger };
}

const MAJ = "scelle:maj";
export const AVIS_LUS = "scelle:avis-lus";

/** Appelle `maj` quand un dossier change. */
export function useTempsReel(maj: () => void) {
  const action = useRef(maj);
  action.current = maj;
  useEffect(() => {
    const ecouter = () => action.current();
    window.addEventListener(MAJ, ecouter);
    return () => window.removeEventListener(MAJ, ecouter);
  }, []);
}

/** Une seule connexion en direct pour toute l'application, rouverte après une coupure. */
export function useConnexionDirecte(active: boolean) {
  useEffect(() => {
    if (!active) return;
    let canal: WebSocket | null = null;
    let attente = 1000;
    let arrete = false;
    const ouvrir = () => {
      canal = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/temps-reel`);
      canal.onopen = () => canal?.send(JSON.stringify({ jeton: session.lire() }));
      canal.onmessage = () => { attente = 1000; window.dispatchEvent(new Event(MAJ)); };
      canal.onclose = (e) => {
        if (arrete || e.code === 4401) return;
        minuterie = window.setTimeout(ouvrir, attente);
        attente = Math.min(attente * 2, 30000);
      };
    };
    let minuterie = window.setTimeout(ouvrir, 50);
    return () => { arrete = true; clearTimeout(minuterie); canal?.close(); };
  }, [active]);
}
