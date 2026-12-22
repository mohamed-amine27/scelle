// Contrôle d'une archive exportée, entièrement dans le navigateur : rien n'est envoyé.
import { verifyAsync } from "@noble/ed25519";
import { unzipSync } from "fflate";
import { api } from "./api";
import { empreinte } from "./outils";

interface Entree { [champ: string]: string | number | null; numero: number; date: string; sha256: string | null; empreinte: string; signature: string }
interface Manifeste { cle_publique: string; exporte_le: string; registre: Entree[]; fichiers: { chemin: string; sha256: string; entree: number; code: string }[] }
export interface Rapport { date: string; origine: boolean; entrees: number; fausses: number[]; fichiers: { nom: string; etat: "intact" | "modifie" | "absent"; code: string }[]; intact: boolean }

const octets = (hexa: string) => Uint8Array.from(hexa.match(/../g) ?? [], (o) => parseInt(o, 16));

async function entreeValide(e: Entree, cle: string) {
  const { empreinte: attendue, signature, ...champs } = e;
  // Même écriture que registre.py : clés triées, sans espace.
  const texte = JSON.stringify(Object.fromEntries(Object.entries(champs).sort(([a], [b]) => (a < b ? -1 : 1))));
  if (await empreinte(new TextEncoder().encode(texte).buffer) !== attendue) return false;
  return verifyAsync(octets(signature), octets(attendue), octets(cle)).catch(() => false);
}

export async function controlerExport(archive: File): Promise<Rapport> {
  let contenu: Record<string, Uint8Array>;
  let m: Manifeste;
  try {
    contenu = unzipSync(new Uint8Array(await archive.arrayBuffer()));
    m = JSON.parse(new TextDecoder().decode(contenu["manifeste.json"]));
  } catch { throw new Error("Ce fichier n'est pas un dossier exporté par Scellé, ou il est abîmé."); }
  const { cle_publique } = await api.get<{ cle_publique: string }>("/public/cle");
  const valides = new Map<number, Entree>();
  for (const e of m.registre) if (await entreeValide(e, m.cle_publique)) valides.set(e.numero, e);
  const fichiers: Rapport["fichiers"] = [];
  for (const f of m.fichiers) {
    const donnees = contenu[f.chemin];
    const etat = !donnees ? "absent" as const
      : valides.get(f.entree)?.sha256 === await empreinte(donnees.slice().buffer) ? "intact" as const : "modifie" as const;
    fichiers.push({ nom: f.chemin, etat, code: f.code });
  }
  const fausses = m.registre.filter((e) => !valides.has(e.numero)).map((e) => e.numero);
  const origine = m.cle_publique === cle_publique;
  return { date: m.exporte_le, origine, entrees: m.registre.length, fausses, fichiers, intact: origine && !fausses.length && fichiers.every((f) => f.etat === "intact") };
}
