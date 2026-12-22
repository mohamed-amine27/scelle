import { expect, test } from "@playwright/test";
import { creerDossier, entrer, fichier, image, onglet } from "./outils";

test("un seul pixel modifié est détecté par un visiteur sans compte", async ({ page, browser }) => {
  await entrer(page, "sarah@demo.fr");
  await creerDossier(page, "Pixel");
  await page.locator("input[type=file]").first().setInputFiles(fichier("mur.png"));
  await page.locator(".preuves button").click();
  const code = await page.locator("dialog dd a").innerText();

  const visiteur = await (await browser.newContext()).newPage();
  for (const [pixel, verdict] of [[120, "Intact"], [121, "Modifié"]] as const) {
    await visiteur.goto(`/verifier/${code}`);
    await expect(visiteur.locator(".info")).toContainText(code);
    await visiteur.locator("input[type=file]").setInputFiles(fichier("recu.png", image(pixel)));
    await expect(visiteur.locator(".verdict")).toHaveText(verdict);
  }
  // L'autorité extérieure confirme la date quelques secondes plus tard.
  await expect(async () => {
    await visiteur.goto(`/verifier/${code}`);
    await visiteur.locator("input[type=file]").setInputFiles(fichier("recu.png"));
    await expect(visiteur.locator(".resultat")).toContainText("Autorite de test", { timeout: 1000 });
  }).toPass({ timeout: 15_000 });
});

test("une capture hors ligne est chiffrée sur l'appareil, puis scellée au retour du réseau", async ({ page, context }) => {
  await entrer(page, "sarah@demo.fr");
  await creerDossier(page, "Cave");
  await page.goto("/dossiers");
  await expect(page.getByRole("link", { name: "Cave" })).toBeVisible();
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.reload();
  await expect(page.getByRole("link", { name: "Cave" })).toBeVisible();

  await context.setOffline(true);
  await page.goto("/capture");
  await page.getByLabel("Dossier").selectOption({ label: "Cave" });
  await page.locator("input[type=file]").setInputFiles(fichier("secret.png"));
  await page.getByLabel("Description").fill("Texte confidentiel");
  await page.getByRole("button", { name: "Sceller cette preuve" }).click();
  await expect(page.locator(".attente li")).toHaveCount(1);

  const gardee = await page.evaluate(() => new Promise<string>((ok) => {
    const demande = indexedDB.open("scelle");
    demande.onsuccess = () => {
      const lecture = demande.result.transaction("captures").objectStore("captures").getAll();
      lecture.onsuccess = async () => {
        const [c] = lecture.result;
        ok(JSON.stringify(c) + new TextDecoder("latin1").decode(await c.chiffree.arrayBuffer()));
      };
    };
  }));
  for (const clair of ["secret.png", "confidentiel", "IHDR"]) expect(gardee).not.toContain(clair);

  await context.setOffline(false);
  await expect(page.locator(".attente li")).toHaveCount(0);
  await page.goto("/dossiers");
  await page.getByRole("link", { name: "Cave" }).click();
  await page.locator(".preuves button").click();
  await expect(page.locator("dialog")).toContainText("secret.png");
  await expect(page.getByLabel("Description")).toHaveValue("Texte confidentiel");
  await page.getByRole("button", { name: "Afficher" }).click();
  await expect(page.locator("dialog img")).toBeVisible();
});

test("une photo prise dans l'application est scellée avec sa position", async ({ page, context }) => {
  await context.grantPermissions(["camera", "geolocation"]);
  await context.setGeolocation({ latitude: 45.75, longitude: 4.85 });
  await entrer(page, "sarah@demo.fr");
  await creerDossier(page, "Photo");
  await page.getByRole("button", { name: "Photographier" }).click();
  await page.getByLabel("Joindre ma position").check();
  await page.locator("dialog").getByRole("button", { name: "Photographier" }).click();
  await page.locator(".preuves button").click();
  await expect(page.locator("dialog")).toContainText("Caméra ou micro de Scellé");
  await expect(page.locator("dialog")).toContainText("45.75000, 4.85000");
});

test("la correction d'un fait laisse une trace dans le registre", async ({ page }) => {
  await entrer(page, "sarah@demo.fr");
  await creerDossier(page, "Corrections");
  await page.getByLabel("Date").fill("2026-11-02");
  await page.getByLabel("Ce qui s'est passé").fill("Fuite");
  await page.getByRole("button", { name: "Ajouter à la chronologie" }).click();
  await page.getByRole("button", { name: "Corriger ce fait" }).click();
  await page.getByRole("dialog").getByLabel("Ce qui s'est passé").fill("Fuite au plafond");
  await page.getByRole("button", { name: "Enregistrer la correction" }).click();
  await expect(page.locator(".chronologie")).toContainText("Fuite au plafond");
  await onglet(page, "Registre");
  await expect(page.locator(".registre li").first()).toContainText("Fait modifié");
});

test("une capture laissée en clair par une ancienne version est envoyée", async ({ page }) => {
  await entrer(page, "sarah@demo.fr");
  await creerDossier(page, "Ancienne capture");
  await page.goto("/dossiers");
  await expect(page.getByRole("link", { name: "Ancienne capture" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  await page.evaluate(async () => {
    const base = await new Promise<IDBDatabase>((ok) => { const d = indexedDB.open("scelle"); d.onsuccess = () => ok(d.result); });
    const table = base.transaction("dossiers").objectStore("dossiers").getAll();
    const dossier = await new Promise<{ id: string; utilisateur: string }>((ok) => {
      table.onsuccess = () => ok(table.result.find((d: { titre: string }) => d.titre === "Ancienne capture"));
    });
    const contenu = new TextEncoder().encode("note");
    const sha256 = [...new Uint8Array(await crypto.subtle.digest("SHA-256", contenu))].map((o) => o.toString(16).padStart(2, "0")).join("");
    await new Promise((ok) => {
      const ajout = base.transaction("captures", "readwrite").objectStore("captures").put({
        id: crypto.randomUUID(), utilisateur: dossier.utilisateur, dossier: dossier.id, nom: "note.txt", description: "", sha256,
        fichier: new Blob([contenu], { type: "text/plain" }), capturee_le: new Date().toISOString(),
      });
      ajout.onsuccess = ok;
    });
  });
  await page.reload();
  await page.getByRole("link", { name: "Ancienne capture" }).click();
  await expect(page.locator(".preuves strong")).toHaveText("note.txt");
});
