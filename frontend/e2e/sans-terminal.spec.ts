import { readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { strToU8, unzipSync, zipSync } from "fflate";
import { codeTelephone, fichier, image, lienRecu, MOT_DE_PASSE, nouvellePage, onglet } from "./outils";

const NEUF = "http://localhost:8102", AUTRE = "http://localhost:8103";
const lire = (extension: string) => readFileSync(join(tmpdir(), `scelle_autorite.${extension}`), "utf8");

test("installer, régler, sauvegarder puis restaurer un site, sans aucune commande", async ({ page, browser }) => {
  test.setTimeout(90_000);
  await page.goto(NEUF);
  await expect(page.getByRole("heading", { name: "Créer le compte éditeur" })).toBeVisible();
  await page.getByLabel("Votre nom").fill("Amine");
  await page.getByLabel("Votre e-mail d'éditeur").fill("amine@test.fr");
  await page.getByLabel("Clé API Brevo").fill("fausse");
  await page.getByLabel("Adresse d'expéditeur").fill("moi@test.fr");
  await page.getByLabel("Code d'installation").fill("au-hasard");
  const envoyer = page.getByRole("button", { name: "Envoyer mon lien de connexion" });
  await envoyer.click();
  await expect(page.locator(".erreur")).toContainText("incorrect");
  await page.getByLabel("Code d'installation").fill("code-installation-test");
  await envoyer.click();
  await expect(page.locator(".erreur")).toContainText("clé Brevo est refusée");
  await page.getByLabel("Clé API Brevo").fill("bonne-cle");
  await envoyer.click();
  await expect(page.getByRole("heading", { name: "Invitation envoyée" })).toBeVisible();
  await page.goto(await lienRecu("amine@test.fr"));
  await page.getByLabel("Mot de passe").fill(MOT_DE_PASSE);
  await page.getByLabel("Le même, encore une fois").fill(MOT_DE_PASSE);
  await page.getByRole("button", { name: "Ouvrir mon compte" }).click();

  await page.getByRole("button", { name: "Activer" }).click();
  await page.getByRole("dialog").getByLabel("Votre mot de passe").fill(MOT_DE_PASSE);
  await page.getByRole("button", { name: "Continuer" }).click();
  await page.getByLabel("Code à six chiffres").fill(codeTelephone(await page.locator(".qr code").innerText()));
  await page.getByRole("button", { name: "Valider le code" }).click();
  const secours = await page.locator(".secours li").first().innerText();
  await page.getByRole("button", { name: "Je les ai notés" }).click();
  await expect(page.getByRole("heading", { name: "Console éditeur" })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Prêt pour la production : \d+ sur 11/ })).toBeVisible();

  // L'éditeur invite l'administrateur du client : ni code d'installation, ni accès à l'hébergeur.
  await page.getByLabel("Nom", { exact: true }).fill("Sonia");
  await page.getByLabel("E-mail", { exact: true }).fill("sonia@neuf.fr");
  await page.getByRole("button", { name: "Envoyer l'invitation" }).click();
  await expect(page.locator(".succes")).toContainText("sonia@neuf.fr");
  const admin = await nouvellePage(browser);
  await admin.goto(await lienRecu("sonia@neuf.fr"));
  await admin.getByLabel("Mot de passe").fill(MOT_DE_PASSE);
  await admin.getByLabel("Le même, encore une fois").fill(MOT_DE_PASSE);
  await admin.getByRole("button", { name: "Ouvrir mon compte" }).click();
  await admin.getByRole("button", { name: "Activer" }).click();
  await admin.getByRole("dialog").getByLabel("Votre mot de passe").fill(MOT_DE_PASSE);
  await admin.getByRole("button", { name: "Continuer" }).click();
  await admin.getByLabel("Code à six chiffres").fill(codeTelephone(await admin.locator(".qr code").innerText()));
  await admin.getByRole("button", { name: "Valider le code" }).click();
  await admin.getByRole("button", { name: "Je les ai notés" }).click();
  await expect(admin.getByRole("heading", { name: "À faire" })).toBeVisible();

  await admin.getByRole("link", { name: "Réglages", exact: true }).click();
  const section = (nom: string) => admin.getByRole("form", { name: nom });
  const courriels = section("E-mails"), horodatage = section("Date certifiée par un tiers");
  await courriels.getByLabel("Clé API Brevo").fill("fausse");
  await courriels.getByLabel("Adresse d'expéditeur").fill("moi@test.fr");
  await courriels.getByRole("button", { name: "Enregistrer" }).click();
  await courriels.getByRole("button", { name: "Tester" }).click();
  await expect(courriels.locator(".erreur")).toContainText("clé Brevo est refusée");
  await courriels.getByLabel("Clé API Brevo").fill("bonne-cle");
  await courriels.getByRole("button", { name: "Enregistrer" }).click();
  await courriels.getByRole("button", { name: "Tester" }).click();
  await expect(courriels.locator(".succes")).toContainText("E-mail envoyé à sonia@neuf.fr");
  await horodatage.getByLabel("Adresse de l'autorité").fill(lire("url"));
  await horodatage.getByLabel("Certificat de l'autorité").fill(lire("pem"));
  await horodatage.getByRole("button", { name: "Enregistrer" }).click();
  await horodatage.getByRole("button", { name: "Tester" }).click();
  await expect(horodatage.locator(".succes")).toContainText("Autorite de test");
  const mentions = section("Mentions légales");
  await mentions.getByLabel("Éditeur").fill("Amine");
  await mentions.getByLabel("Contact").fill("contact@test.fr");
  await mentions.getByLabel("Hébergeur").fill("Render");
  await mentions.getByRole("button", { name: "Enregistrer" }).click();
  await expect(mentions.locator(".succes")).toBeVisible();

  // Une vraie personne s'inscrit et reçoit un vrai e-mail, avec l'adresse de ce site.
  const lina = await nouvellePage(browser);
  await lina.goto(`${NEUF}/inscription`);
  await lina.getByLabel("Nom").fill("Lina");
  await lina.getByLabel("E-mail").fill("lina@neuf.fr");
  await lina.getByLabel("Mot de passe").fill(MOT_DE_PASSE);
  await lina.getByRole("button", { name: "Ouvrir le compte" }).click();
  await expect(lina.getByRole("heading", { name: "Vérifiez vos e-mails" })).toBeVisible();
  const confirmation = await lienRecu("lina@neuf.fr");
  expect(confirmation).toContain(`${NEUF}/confirmer#`);
  await lina.goto(confirmation);
  await lina.getByLabel("Mot de passe").fill(MOT_DE_PASSE);
  await lina.getByRole("button", { name: "Confirmer et entrer" }).click();
  await expect(lina.getByRole("button", { name: "Se déconnecter" })).toBeVisible();

  await admin.getByRole("link", { name: "Administration" }).click();
  await admin.getByRole("button", { name: "Sauvegarder maintenant" }).click();
  await admin.getByRole("dialog").getByLabel("Votre mot de passe").fill(MOT_DE_PASSE);
  const attente = admin.waitForEvent("download");
  await admin.getByRole("button", { name: "Télécharger" }).click();
  const sauvegarde = await (await attente).path();
  await expect(admin.getByRole("heading", { name: "À faire" })).toHaveCount(0);
  await admin.getByLabel("Contrôler une sauvegarde").setInputFiles(sauvegarde);
  await expect(admin.locator(".succes")).toContainText("Sauvegarde valable");
  await expect(admin.locator(".succes")).toContainText("3 comptes");

  const ailleurs = await nouvellePage(browser);
  await ailleurs.goto(AUTRE);
  await ailleurs.getByRole("button", { name: "J'ai une sauvegarde" }).click();
  await ailleurs.getByLabel("Code d'installation").fill("code-installation-test");
  await ailleurs.locator("input[type=file]").setInputFiles(sauvegarde);
  await ailleurs.getByRole("button", { name: "Restaurer" }).click();
  await expect(ailleurs.getByRole("heading", { name: "Sauvegarde restaurée" })).toBeVisible();
  await ailleurs.getByRole("link", { name: "Se connecter" }).click();
  await ailleurs.getByLabel("E-mail").fill("amine@test.fr");
  await ailleurs.getByLabel("Mot de passe").fill(MOT_DE_PASSE);
  await ailleurs.getByRole("button", { name: "Se connecter" }).click();
  await ailleurs.getByLabel("Code de votre application").fill(secours);
  await ailleurs.getByRole("button", { name: "Se connecter" }).click();
  await expect(ailleurs.getByRole("heading", { name: "Console éditeur" })).toBeVisible();

  // Téléphone et mot de passe perdus
  const perdu = await nouvellePage(browser);
  await perdu.goto(`${NEUF}/mot-de-passe-oublie`);
  await perdu.getByRole("link", { name: "Je suis l'éditeur du service" }).click();
  await perdu.getByLabel("Code d'installation").fill("code-installation-test");
  await perdu.getByLabel("Votre e-mail d'éditeur").fill("amine@test.fr");
  await perdu.getByLabel("Nouveau mot de passe").fill("encore-un-secret");
  await perdu.getByRole("button", { name: "Retrouver l'accès" }).click();
  await expect(perdu.getByText("Une étape avant d'ouvrir vos dossiers")).toBeVisible();
});

test("essayer sans compte, changer de rôle, simuler une fraude et contrôler un export", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Essayer sans compte" }).click();
  await page.getByRole("link", { name: "Humidité dans mon logement" }).click();
  await page.locator("input[type=file]").first().setInputFiles(fichier("mur.png"));
  await expect(page.locator(".preuves li")).toHaveCount(3);

  await onglet(page, "Registre");
  for (const [fraude, motif] of [["Modifier une ligne", "modifié après sa signature"], ["Supprimer une ligne", "supprimée"]]) {
    await page.getByRole("button", { name: fraude }).click();
    await expect(page.locator(".simulation .resultat")).toContainText("Fraude détectée");
    await expect(page.locator(".simulation .resultat")).toContainText(motif);
  }
  const attente = page.waitForEvent("download");
  await page.getByRole("button", { name: "Exporter le dossier" }).click();
  const original = readFileSync(await (await attente).path());

  await page.getByRole("button", { name: "Hugo Lemaire" }).click();
  await page.getByRole("button", { name: "Accepter le dossier" }).click();
  await expect(page.getByRole("link", { name: "Humidité dans mon logement" })).toBeVisible();

  const controler = async (contenu: Uint8Array, verdict: string) => {
    await page.goto("/controler-export");
    await page.locator("input[type=file]").setInputFiles({ name: "dossier.zip", mimeType: "application/zip", buffer: Buffer.from(contenu) });
    await expect(page.locator(".verdict")).toHaveText(verdict);
  };
  await controler(original, "Dossier intact");
  const falsifie = unzipSync(original);
  const cible = Object.keys(falsifie).find((n) => n.endsWith("mur.png"))!;
  await controler(zipSync({ ...falsifie, [cible]: new Uint8Array(image(121)) }), "Dossier modifié");
  const manifeste = JSON.parse(Buffer.from(falsifie["manifeste.json"]).toString());
  manifeste.registre[0].date = "2020-01-01T00:00:00.000000Z";
  await controler(zipSync({ ...falsifie, "manifeste.json": strToU8(JSON.stringify(manifeste)) }), "Dossier modifié");
  await expect(page.locator(".resultat")).toContainText("falsifiées");

  await page.goto("/dossiers");
  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "Terminer l'essai" }).click();
  await expect(page.getByRole("heading", { name: "Se connecter" })).toBeVisible();
});
