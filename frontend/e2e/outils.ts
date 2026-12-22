import { createHmac } from "node:crypto";
import { readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { deflateSync, crc32 } from "node:zlib";
import { expect, type Browser, type Page } from "@playwright/test";

export const SECOND_SERVEUR = "http://localhost:8101";
export const MOT_DE_PASSE = "demo123456";

/** Petite image PNG unie. `pixel` change une seule composante du premier pixel. */
export function image(pixel = 120): Buffer {
  const bloc = (type: string, donnees: Buffer) => {
    const corps = Buffer.concat([Buffer.from(type), donnees]);
    const taille = Buffer.alloc(4), controle = Buffer.alloc(4);
    taille.writeUInt32BE(donnees.length);
    controle.writeUInt32BE(crc32(corps));
    return Buffer.concat([taille, corps, controle]);
  };
  const entete = Buffer.from([0, 0, 0, 8, 0, 0, 0, 8, 8, 2, 0, 0, 0]);
  const lignes = Buffer.alloc(8 * 25, 120);
  for (let y = 0; y < 8; y++) lignes[y * 25] = 0;
  lignes[1] = pixel;
  return Buffer.concat([Buffer.from("89504e470d0a1a0a", "hex"), bloc("IHDR", entete), bloc("IDAT", deflateSync(lignes)), bloc("IEND", Buffer.alloc(0))]);
}
export const fichier = (name: string, buffer = image()) => ({ name, mimeType: "image/png", buffer });

export async function entrer(page: Page, email: string, serveur = "") {
  await page.goto(`${serveur}/connexion`);
  await page.getByLabel("E-mail").fill(email);
  await page.getByLabel("Mot de passe").fill(MOT_DE_PASSE);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(page.getByRole("button", { name: "Se déconnecter" })).toBeVisible();
}
export async function nouvellePage(navigateur: Browser) {
  return (await navigateur.newContext({ locale: "fr-FR", timezoneId: "Europe/Paris" })).newPage();
}
export async function creerDossier(page: Page, titre: string) {
  await page.getByRole("button", { name: "Nouveau dossier" }).click();
  await page.getByLabel("Titre").fill(titre);
  await page.getByLabel("Situation").selectOption("logement");
  await page.getByRole("button", { name: "Créer le dossier" }).click();
  await expect(page.getByRole("heading", { name: titre })).toBeVisible();
}
export const onglet = (page: Page, nom: string) => page.locator(".onglets").getByRole("button", { name: nom }).click();

/** Code à six chiffres, calculé comme le ferait un téléphone (RFC 6238). */
export function codeTelephone(secret: string): string {
  const bits = [...secret].map((c) => "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".indexOf(c).toString(2).padStart(5, "0")).join("");
  const cle = Buffer.from(bits.match(/.{8}/g)!.map((o) => parseInt(o, 2)));
  const pas = Buffer.alloc(8);
  pas.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000)));
  const h = createHmac("sha1", cle).update(pas).digest();
  return String((h.readUInt32BE(h[19] & 15) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

/** Attend le lien envoyé par e-mail à cette adresse. */
export async function lienRecu(email: string): Promise<string> {
  let lien = "";
  await expect.poll(() => {
    const courriel = readFileSync(join(tmpdir(), "scelle_courriels.txt"), "utf8").split("=====").find((c) => c.includes(`To: ${email}`));
    if (!courriel) return "";
    const corps = courriel.split(/\r?\n\r?\n/).slice(1).join("\n");
    const clair = /base64/i.test(courriel) ? Buffer.from(corps, "base64").toString()
      : corps.replace(/=\r?\n/g, "").replace(/=([0-9A-F]{2})/g, (_, o) => String.fromCharCode(parseInt(o, 16)));
    return (lien = /http\S+#[\w-]+/.exec(clair)?.[0] ?? "");
  }, { timeout: 15_000 }).not.toBe("");
  return lien;
}
