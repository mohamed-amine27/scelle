import { defineConfig, devices } from "@playwright/test";

// Les serveurs de test viennent du dossier backend. PYTHON permet de choisir l'environnement.
const python = process.env.PYTHON ?? (process.platform === "win32" ? ".venv\\Scripts\\python" : ".venv/bin/python");

export default defineConfig({
  testDir: "e2e",
  workers: 1, // les tests partagent la même base
  use: {
    ...devices["Desktop Chrome"],
    baseURL: "http://localhost:8100", locale: "fr-FR", timezoneId: "Europe/Paris", trace: "retain-on-failure",
    launchOptions: { args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] },
  },
  webServer: {
    command: `${python} -m tests.serveurs_interface`, cwd: "../backend",
    url: "http://localhost:8103/api/sante", timeout: 90_000, reuseExistingServer: false,
  },
});
