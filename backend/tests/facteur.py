"""Petit serveur SMTP local : transmet chaque message reçu à une fonction."""

import socketserver
import threading
from collections.abc import Callable


def demarrer_facteur(recevoir: Callable[[str], object], port: int = 0) -> socketserver.ThreadingTCPServer:
    class Facteur(socketserver.StreamRequestHandler):
        def dire(self, texte: str) -> None:
            self.wfile.write(f"{texte}\r\n".encode())

        def handle(self) -> None:
            self.dire("220 test")
            while ligne := self.rfile.readline().decode().strip().upper():
                if ligne == "DATA":
                    self.dire("354 ok")
                    recevoir("".join(iter(lambda: self.rfile.readline().decode(), ".\r\n")))
                self.dire("221 fin" if ligne == "QUIT" else "250 ok")

    serveur = socketserver.ThreadingTCPServer(("127.0.0.1", port), Facteur)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    return serveur
