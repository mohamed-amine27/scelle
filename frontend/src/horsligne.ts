// File d'attente des captures, gardée sur l'appareil (IndexedDB) jusqu'à leur envoi.
// Chaque capture est chiffrée avec la clé publique du serveur : l'appareil ne peut pas la relire.
import { useCallback, useEffect, useState } from "react";
import { api, ErreurApi, session } from "./api";
import { texteErreur } from "./outils";
import type { Moi, Resume } from "./types";

export interface Infos {
  nom: string; type: string; sha256: string; capturee_le: string; description: string; position: string; directe: boolean;
}
export interface Capture {
  id: string; utilisateur: string; dossier: string; chiffree: Blob; taille: number; capturee_le: string; erreur?: string;
}
/** Capture d'une version précédente, encore en clair. */
interface Ancienne extends Omit<Infos, "type" | "position" | "directe"> {
  id: string; utilisateur: string; dossier: string; fichier: Blob; position?: string; directe?: boolean;
}
export interface Cible { id: string; titre: string; utilisateur: string; cle: string }

const ouvrirBase = () => new Promise<IDBDatabase>((ok, echec) => {
  const demande = indexedDB.open("scelle", 1);
  demande.onupgradeneeded = () => {
    demande.result.createObjectStore("captures", { keyPath: "id" });
    demande.result.createObjectStore("dossiers", { keyPath: "id" });
  };
  demande.onsuccess = () => ok(demande.result);
  demande.onerror = () => echec(demande.error);
});

async function executer<T>(table: string, mode: IDBTransactionMode, action: (t: IDBObjectStore) => IDBRequest<T>) {
  const base = await ouvrirBase();
  try {
    return await new Promise<T>((ok, echec) => {
      const transaction = base.transaction(table, mode);
      const demande = action(transaction.objectStore(table));
      transaction.oncomplete = () => ok(demande.result);
      transaction.onerror = transaction.onabort = () => echec(transaction.error);
    });
  } finally { base.close(); }
}

const octets = (hexa: string) => Uint8Array.from(hexa.match(/../g) ?? [], (o) => parseInt(o, 16));

/** Clé éphémère (65 octets), sel (12), puis description et fichier chiffrés. Lu par coffre.py. */
async function chiffrer(cle: string, contexte: string, fichier: Blob, infos: Infos): Promise<Blob> {
  const courbe = { name: "ECDH", namedCurve: "P-256" };
  const serveur = await crypto.subtle.importKey("raw", octets(cle), courbe, false, []);
  const ephemere = await crypto.subtle.generateKey(courbe, false, ["deriveBits"]);
  const partage = await crypto.subtle.deriveBits({ name: "ECDH", public: serveur }, ephemere.privateKey, 256);
  const texte = new TextEncoder();
  const aes = await crypto.subtle.deriveKey(
    { name: "HKDF", hash: "SHA-256", salt: new Uint8Array(), info: texte.encode("scelle/capture") },
    await crypto.subtle.importKey("raw", partage, "HKDF", false, ["deriveKey"]),
    { name: "AES-GCM", length: 256 }, false, ["encrypt"]);
  const entete = texte.encode(JSON.stringify(infos));
  const longueur = new Uint8Array(4);
  new DataView(longueur.buffer).setUint32(0, entete.length);
  const sel = crypto.getRandomValues(new Uint8Array(12));
  const clair = await new Blob([longueur, entete, fichier]).arrayBuffer();
  const chiffre = await crypto.subtle.encrypt({ name: "AES-GCM", iv: sel, additionalData: texte.encode(contexte) }, aes, clair);
  return new Blob([await crypto.subtle.exportKey("raw", ephemere.publicKey), sel, chiffre]);
}

export const captures = {
  lister: () => executer<Capture[]>("captures", "readonly", (t) => t.getAll()),
  retirer: (id: string) => executer("captures", "readwrite", (t) => t.delete(id)),
  async garder(id: string, cible: Cible, fichier: Blob, infos: Infos) {
    const capture: Capture = {
      id, utilisateur: cible.utilisateur, dossier: cible.id, taille: fichier.size, capturee_le: infos.capturee_le,
      chiffree: await chiffrer(cible.cle, `${cible.id}/${id}`, fichier, infos),
    };
    await executer("captures", "readwrite", (t) => t.put(capture));
  },
  async signaler(capture: Capture, erreur: string) { await executer("captures", "readwrite", (t) => t.put({ ...capture, erreur })); },
};
export const cibles = {
  lister: () => executer<Cible[]>("dossiers", "readonly", (t) => t.getAll()),
  async remplacer(utilisateur: string, dossiers: Resume[], cle: string) {
    await executer("dossiers", "readwrite", (t) => t.clear());
    for (const { id, titre } of dossiers) {
      await executer("dossiers", "readwrite", (t) => t.put({ id, titre, utilisateur, cle }));
    }
  },
  effacer: () => executer("dossiers", "readwrite", (t) => t.clear()),
};

/** Chiffre les captures laissées en clair par une version précédente. */
async function convertirAnciennes() {
  const anciennes = (await captures.lister() as unknown as Ancienne[]).filter((c) => c.fichier);
  if (!anciennes.length) return;
  const connues = await cibles.lister();
  for (const c of anciennes) {
    const cible = connues.find((d) => d.id === c.dossier && d.cle);
    if (cible) await captures.garder(c.id, cible, c.fichier, { ...c, type: c.fichier.type, position: c.position ?? "", directe: c.directe ?? false });
  }
}

let enCours: Promise<void> | null = null;
async function vider() {
  await convertirAnciennes();
  if (!session.lire() || (await captures.lister()).length === 0) return;
  const moi = await api.get<Moi>("/moi");
  for (const c of (await captures.lister()).filter((x) => x.utilisateur === moi.id && x.chiffree)) {
    const corps = new FormData();
    corps.append("cle_envoi", c.id); // le serveur reconnaît un envoi répété
    corps.append("fichier", c.chiffree, "capture");
    try {
      await api.post(`/dossiers/${c.dossier}/captures`, corps);
      await captures.retirer(c.id);
    } catch (e) {
      if (!(e instanceof ErreurApi) || [0, 401, 429, 503].includes(e.code)) throw e;
      await captures.signaler(c, texteErreur(e)); // jamais supprimée sans l'accord de la personne
    }
  }
}
export const synchroniser = () => (enCours ??= vider().catch(() => undefined).finally(() => { enCours = null; }));

/** Captures en attente, envoyées dès que le réseau revient. */
export function useFile() {
  const [file, setFile] = useState<Capture[]>([]);
  const relire = useCallback(async () => setFile(await captures.lister().catch(() => [])), []);
  const envoyer = useCallback(async () => { await synchroniser(); await relire(); }, [relire]);
  useEffect(() => {
    void relire().then(envoyer);
    window.addEventListener("online", envoyer);
    const minuterie = setInterval(() => { if (navigator.onLine) void envoyer(); }, 30_000);
    return () => { window.removeEventListener("online", envoyer); clearInterval(minuterie); };
  }, [relire, envoyer]);
  return { file, relire, envoyer };
}
