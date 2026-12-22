"""Imite l'API d'envoi de Brevo : refuse une mauvaise clé et un expéditeur inconnu."""

import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def demarrer_brevo(recevoir: Callable[[dict], object]) -> ThreadingHTTPServer:
    class Api(BaseHTTPRequestHandler):
        def do_POST(self):
            corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            code, reponse = 201, {"messageId": "1"}
            if self.headers["api-key"] != "bonne-cle":
                code, reponse = 401, {"message": "Key not found"}
            elif corps["sender"]["email"] == "ip@test.fr":
                code, reponse = 401, {"message": "We have detected you are using an unrecognised IP address 1.2.3.4"}
            elif corps["sender"]["email"] != "moi@test.fr":
                code, reponse = 400, {"message": "sender not valid"}
            else:
                recevoir(corps)
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(reponse).encode())

        def log_message(self, *_):
            pass

    serveur = ThreadingHTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    return serveur
