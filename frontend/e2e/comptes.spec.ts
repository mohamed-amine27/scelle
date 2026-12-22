import { expect, test } from "@playwright/test";
import { creerDossier, entrer, lienRecu, MOT_DE_PASSE, nouvellePage, onglet } from "./outils";

test("un compte ne s'ouvre qu'avec l'adresse confirmée", async ({ page, browser }) => {
  await page.goto("/inscription");
  await page.getByLabel("Nom").fill("Lina");
  await page.getByLabel("E-mail").fill("lina@test.fr");
  await page.getByLabel("Mot de passe").fill(MOT_DE_PASSE);
  await page.getByRole("button", { name: "Ouvrir le compte" }).click();
  await expect(page.getByRole("heading", { name: "Vérifiez vos e-mails" })).toBeVisible();

  await page.getByRole("link", { name: "Aller à la connexion" }).click();
  await page.getByLabel("E-mail").fill("lina@test.fr");
  await page.getByLabel("Mot de passe").fill(MOT_DE_PASSE);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(page.locator(".erreur")).toContainText("Confirmez d'abord");
  await page.getByRole("button", { name: "Recevoir un nouveau lien" }).click();
  await expect(page.locator(".succes")).toContainText("lina@test.fr");

  // Le lien s'ouvre dans un navigateur où l'administrateur est resté connecté : c'est le compte de Lina qui s'ouvre.
  const ailleurs = await nouvellePage(browser);
  await ailleurs.goto("/connexion");
  await ailleurs.getByLabel("E-mail").fill("admin@demo.fr");
  await ailleurs.getByLabel("Mot de passe").fill(MOT_DE_PASSE);
  await ailleurs.getByText("Rester connecté").click();
  await ailleurs.getByRole("button", { name: "Se connecter" }).click();
  await expect(ailleurs.getByRole("heading", { name: "Administration" })).toBeVisible();
  await ailleurs.goto(await lienRecu("lina@test.fr"));
  await ailleurs.getByLabel("Mot de passe").fill("pas-le-bon-mot");
  await ailleurs.getByRole("button", { name: "Confirmer et entrer" }).click();
  await expect(ailleurs.locator(".erreur")).toContainText("incorrect");
  await ailleurs.getByLabel("Mot de passe").fill(MOT_DE_PASSE);
  await ailleurs.getByRole("button", { name: "Confirmer et entrer" }).click();
  await expect(ailleurs.getByRole("link", { name: /Lina/ })).toBeVisible();
  await creerDossier(ailleurs, "Premier dossier");
  await onglet(ailleurs, "Équipe");
  await ailleurs.getByRole("button", { name: "Inviter" }).first().click();
  await expect(ailleurs.locator(".liste").first()).toContainText("réponse attendue");
});

test("l'administrateur ouvre un compte d'avocat, envoyé par e-mail", async ({ page, browser }) => {
  await entrer(page, "admin@demo.fr");
  const formulaire = page.locator("form.ajout", { hasText: "Inviter un professionnel" });
  await formulaire.getByLabel("Nom").fill("Léa Roy");
  await formulaire.getByLabel("Structure").fill("Cabinet Roy");
  await formulaire.getByLabel("Ville").fill("Lille");
  await formulaire.getByLabel("E-mail").fill("lea@test.fr");
  await formulaire.getByRole("button", { name: "Envoyer l'invitation" }).click();
  await expect(formulaire.locator(".succes")).toContainText("lea@test.fr");
  await expect(page.getByText("mot de passe pas encore choisi")).toBeVisible();

  const lea = await nouvellePage(browser);
  await lea.goto(await lienRecu("lea@test.fr"));
  await expect(lea.getByRole("heading", { name: "Bienvenue, Léa Roy" })).toBeVisible();
  await lea.getByLabel("Mot de passe").fill(MOT_DE_PASSE);
  await lea.getByLabel("Le même, encore une fois").fill(MOT_DE_PASSE);
  await lea.getByRole("button", { name: "Ouvrir mon compte" }).click();
  await expect(lea.getByRole("button", { name: "Se déconnecter" })).toBeVisible();
});

test("mot de passe oublié", async ({ page }) => {
  await page.goto("/mot-de-passe-oublie");
  await page.getByLabel("E-mail").fill("association@demo.fr");
  await page.getByRole("button", { name: "Recevoir un lien" }).click();
  await page.goto(await lienRecu("association@demo.fr"));
  await page.getByLabel("Nouveau mot de passe").fill("autre-mot-de-passe");
  await page.getByRole("button", { name: "Changer le mot de passe" }).click();
  await expect(page.locator(".succes")).toBeVisible();
});

test("les pages publiques tiennent sur un téléphone", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  for (const chemin of ["/", "/delais", "/verifier", "/connexion", "/inscription", "/mentions-legales", "/confidentialite", "/conditions", "/controler-export", "/simulation"]) {
    await page.goto(chemin);
    await expect(page.locator("h1")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), chemin).toBeLessThanOrEqual(0);
  }
});

test("calcul de délai sans compte", async ({ page }) => {
  await page.goto("/delais");
  await page.getByLabel("Démarche").selectOption("pourvoi");
  await page.getByLabel("Date de signification").fill("2026-11-25");
  await page.getByRole("button", { name: "Calculer" }).click();
  await expect(page.locator(".resultat")).toContainText("25 janvier 2027");
});

test("l'administrateur contrôle le registre", async ({ page }) => {
  await entrer(page, "admin@demo.fr");
  await page.getByRole("button", { name: "Contrôler le registre" }).click();
  await expect(page.locator(".resultat .verdict")).toHaveText("Registre intact");
});
