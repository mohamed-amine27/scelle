"""Autorité d'horodatage locale, avec openssl, pour tester sans dépendre d'un site extérieur."""

import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CONFIGURATION = """
[req]
distinguished_name = dn
[dn]
[racine]
basicConstraints = critical,CA:TRUE
keyUsage = critical,keyCertSign
subjectKeyIdentifier = hash
[horodatage]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature
extendedKeyUsage = critical,timeStamping
authorityKeyIdentifier = keyid
[personne]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature,nonRepudiation
authorityKeyIdentifier = keyid
[tsa]
default_tsa = tsa1
[tsa1]
dir = {dossier}
serial = {dossier}/numero
signer_cert = {dossier}/tsa.pem
signer_key = {dossier}/tsa.key
signer_digest = sha256
default_policy = 1.2.3.4.1
digests = sha256
accuracy = secs:1
ess_cert_id_alg = sha256
"""


class Autorite:
    def __init__(self, dossier: Path):
        self.dossier, self.racine, self.demandes = dossier, dossier / "racine.pem", 0
        (dossier / "numero").write_text("01\n")
        (dossier / "ts.cnf").write_text(CONFIGURATION.format(dossier=dossier))
        cles = ("-newkey", "rsa:2048", "-nodes", "-config", "ts.cnf")
        self._ssl("req", "-x509", *cles, "-keyout", "racine.key", "-out", "racine.pem", "-days", "30",
                  "-subj", "/CN=Racine de test", "-extensions", "racine")
        self._ssl("req", *cles, "-keyout", "tsa.key", "-out", "tsa.csr", "-subj", "/CN=Autorite de test")
        self._ssl("x509", "-req", "-in", "tsa.csr", "-CA", "racine.pem", "-CAkey", "racine.key",
                  "-CAcreateserial", "-days", "30", "-out", "tsa.pem", "-extfile", "ts.cnf",
                  "-extensions", "horodatage")

    def certificat(self, nom: str) -> tuple[str, str]:
        """Clé et certificat d'une personne, pour signer un PDF."""
        base = "".join(c for c in nom if c.isalnum())
        self._ssl("req", "-newkey", "rsa:2048", "-nodes", "-config", "ts.cnf", "-utf8", "-keyout",
                  f"{base}.key", "-out", f"{base}.csr", "-subj", f"/CN={nom}")
        self._ssl("x509", "-req", "-in", f"{base}.csr", "-CA", "racine.pem", "-CAkey", "racine.key",
                  "-CAcreateserial", "-days", "30", "-out", f"{base}.pem", "-extfile", "ts.cnf",
                  "-extensions", "personne")
        return str(self.dossier / f"{base}.key"), str(self.dossier / f"{base}.pem")

    def _ssl(self, *arguments: str) -> None:
        subprocess.run(["openssl", *arguments], cwd=self.dossier, check=True, capture_output=True)

    def repondre(self, demande: bytes) -> bytes:
        self.demandes += 1
        (self.dossier / "demande.tsq").write_bytes(demande)
        self._ssl("ts", "-reply", "-config", "ts.cnf", "-queryfile", "demande.tsq", "-out", "reponse.tsr")
        return (self.dossier / "reponse.tsr").read_bytes()

    def demarrer(self, port: int = 0) -> str:
        autorite = self

        class Guichet(BaseHTTPRequestHandler):
            def do_POST(self):
                corps = autorite.repondre(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200)
                self.send_header("Content-Type", "application/timestamp-reply")
                self.end_headers()
                self.wfile.write(corps)

            def log_message(self, *_):
                pass

        self.serveur = ThreadingHTTPServer(("127.0.0.1", port), Guichet)
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self.serveur.server_port}"
