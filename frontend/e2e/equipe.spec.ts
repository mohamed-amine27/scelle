import { expect, test } from "@playwright/test";
import { codeTelephone, creerDossier, entrer, fichier, MOT_DE_PASSE, nouvellePage, onglet, SECOND_SERVEUR } from "./outils";

test("un avocat sur l'autre serveur doit se protéger, puis reçoit un message privé en direct", async ({ page, browser }) => {
  await entrer(page, "sarah@demo.fr");
  await creerDossier(page, "Deux serveurs");
  await onglet(page, "Équipe");
  await page.locator(".liste li", { hasText: "Hugo Lemaire" }).getByRole("button", { name: "Inviter" }).click();

  const avocat = await nouvellePage(browser);
  await entrer(avocat, "avocat@demo.fr", SECOND_SERVEUR);
  await expect(avocat.getByText("Une étape avant d'ouvrir vos dossiers")).toBeVisible();
  await avocat.getByRole("button", { name: "Activer" }).click();
  await avocat.getByRole("dialog").getByLabel("Votre mot de passe").fill(MOT_DE_PASSE);
  await avocat.getByRole("button", { name: "Continuer" }).click();
  await avocat.getByLabel("Code à six chiffres").fill(codeTelephone(await avocat.locator(".qr code").innerText()));
  await avocat.getByRole("button", { name: "Valider le code" }).click();
  await expect(avocat.locator(".secours li")).toHaveCount(8); // affichés avant de quitter l'écran
  await avocat.getByRole("button", { name: "Je les ai notés" }).click();

  await avocat.locator(".invitation", { hasText: "Sarah Morel" }).last().getByRole("button", { name: "Accepter" }).click();
  await avocat.getByRole("link", { name: "Deux serveurs" }).click();
  await onglet(avocat, "Messages");
  await avocat.getByRole("button", { name: "en privé" }).click();

  // L'acceptation, faite sur l'autre serveur, apparaît ici sans recharger la page.
  await expect(page.locator(".liste li", { hasText: "Hugo Lemaire" })).toContainText("Accès ouvert");
  await onglet(page, "Messages");
  await page.getByRole("button", { name: "Hugo Lemaire seul" }).click();
  await page.getByLabel("Votre message").fill("Pour vous seul");
  await page.getByRole("button", { name: "Envoyer" }).click();
  await expect(avocat.locator(".fil")).toContainText("Pour vous seul");
});

test("un constat signé se vérifie sans compte", async ({ page, browser }) => {
  await entrer(page, "sarah@demo.fr");
  await creerDossier(page, "Constat");
  await page.locator("input[type=file]").first().setInputFiles(fichier("mur.png"));
  await expect(page.locator(".preuves li")).toHaveCount(1);
  await onglet(page, "Équipe");
  await page.locator(".liste li", { hasText: "Nadia Ferrand" }).getByRole("button", { name: "Inviter" }).click();

  const commissaire = await nouvellePage(browser);
  await entrer(commissaire, "commissaire@demo.fr");
  await commissaire.getByRole("button", { name: "Accepter le dossier" }).click();
  await commissaire.getByRole("link", { name: "Constat" }).click();
  await onglet(commissaire, "Constats");
  await commissaire.getByRole("button", { name: "Rédiger un constat" }).click();
  await commissaire.getByLabel("Titre").fill("Humidité");
  await commissaire.getByLabel("Observations").fill("Je constate une tache.");
  await commissaire.locator("fieldset input").first().check();
  await commissaire.getByRole("button", { name: "Enregistrer le brouillon" }).click();
  await commissaire.getByRole("button", { name: "Signer et sceller" }).click();
  await commissaire.getByRole("dialog").getByRole("button", { name: "Signer et sceller" }).click();
  const attente = commissaire.waitForEvent("download");
  await commissaire.getByRole("button", { name: "Télécharger le PDF" }).click();

  await page.goto("/verifier");
  await page.locator("input[type=file]").setInputFiles(await (await attente).path());
  await expect(page.locator(".verdict")).toHaveText("Intact");
  await expect(page.locator(".resultat")).toContainText("Constat signé");
});
