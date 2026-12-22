"""Certificat de scellement et constat, en PDF."""

import io
from datetime import datetime
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)

from app.config import config
from app.images import vignette
from app.service import ROLES
from app.tables import Ancre, Constat, Dossier, Preuve, Scelle, Utilisateur

ENCRE, VERT = colors.HexColor("#10231d"), colors.HexColor("#0a7d55")
TEXTE = ParagraphStyle("texte", fontName="Helvetica", fontSize=10, leading=14.5, textColor=ENCRE)
PETIT = ParagraphStyle("petit", parent=TEXTE, fontSize=8.5, leading=12)
CODE = ParagraphStyle("code", parent=PETIT, fontName="Courier", fontSize=8, wordWrap="CJK")
TITRE = ParagraphStyle("titre", parent=TEXTE, fontName="Helvetica-Bold", fontSize=17, leading=22)
SECTION = ParagraphStyle("section", parent=TEXTE, fontName="Helvetica-Bold", fontSize=11.5,
                         spaceBefore=12, spaceAfter=4)


def _p(texte: object, style: ParagraphStyle = TEXTE) -> Paragraph:
    # Le texte vient d'utilisateurs : il est échappé avant d'entrer dans le balisage.
    return Paragraph(escape(str(texte)).replace("\n", "<br/>"), style)


def heure(date: datetime | None) -> str:
    if date is None:
        return "Non indiquée"
    return date.astimezone(ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y à %H:%M:%S (heure de Paris)")


def adresse_verification(code: str) -> str:
    return f"{config.adresse_site.rstrip('/')}/verifier/{code}"


def _qr(code: str, taille: float = 32 * mm) -> Drawing:
    qr = QrCodeWidget(adresse_verification(code), barLevel="M")
    x1, y1, x2, y2 = qr.getBounds()
    dessin = Drawing(taille, taille,
                     transform=[taille / (x2 - x1), 0, 0, taille / (y2 - y1), 0, 0])
    dessin.add(qr)
    return dessin


def _fiche(lignes: list[tuple[str, object]], largeur: float = 170) -> Table:
    donnees = [[_p(nom, PETIT), v if not isinstance(v, str) else _p(v, PETIT)] for nom, v in lignes]
    return Table(donnees, colWidths=[42 * mm, (largeur - 42) * mm], style=TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.lightgrey),
        ("LEFTPADDING", (0, 0), (-1, -1), 0)]))


def _verification(code: str, explication: str) -> Table:
    texte = [_p("Vérifier ce document", SECTION), _p(explication, PETIT), Spacer(1, 2 * mm),
             _p(f"Code : {code}", ParagraphStyle("c", parent=TEXTE, fontName="Courier-Bold")),
             _p(adresse_verification(code), PETIT)]
    return Table([[_qr(code), texte]], colWidths=[40 * mm, 130 * mm],
                 style=TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                   ("LINEABOVE", (0, 0), (-1, 0), 1.2, VERT)]))


def _construire(titre: str, contenu: list, pied: str) -> bytes:
    def bas_de_page(toile, document):
        toile.setFont("Helvetica", 7.5)
        toile.setFillColor(colors.grey)
        toile.drawString(20 * mm, 10 * mm, pied)
        toile.drawRightString(190 * mm, 10 * mm, f"Page {document.page}")

    sortie = io.BytesIO()
    SimpleDocTemplate(sortie, pagesize=A4, title=titre, author="Scellé", leftMargin=20 * mm,
                      rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=20 * mm,
                      ).build(contenu, onFirstPage=bas_de_page, onLaterPages=bas_de_page)
    return sortie.getvalue()


def certificat(preuve: Preuve, entree: dict, ancre: Ancre | None) -> bytes:
    scelle = preuve.scelle
    return _construire("Certificat de scellement", [
        _p("Certificat de scellement", TITRE),
        _p("Ce fichier n'a pas été modifié depuis la date ci-dessous si son empreinte est identique."),
        Spacer(1, 4 * mm),
        _fiche([
            ("Fichier", preuve.nom), ("Taille", f"{scelle.taille:,} octets".replace(",", " ")),
            ("Déposé par", f"{preuve.auteur.nom} ({ROLES[preuve.auteur.role]})"),
            ("Scellé le", heure(scelle.date)),
            ("Capturé le (déclaré)", heure(preuve.capturee_le)),
            ("Origine (déclarée)", "Caméra de Scellé" if preuve.directe else "Fichier choisi sur l'appareil"),
            ("Autres informations (déclarées)", preuve.origine or "Aucune"),
            ("Empreinte SHA-256", _p(scelle.sha256, CODE)),
        ]),
        _p("Inscription au registre", SECTION),
        _fiche([("Entrée", f"N° {entree['numero']}"),
                ("Empreinte de l'entrée", _p(entree["empreinte"], CODE)),
                ("Entrée précédente", _p(entree["precedent"], CODE)),
                ("Signature Ed25519", _p(entree["signature"], CODE)),
                ("Clé publique", _p(entree["cle_publique"], CODE)),
                ("Date confirmée par un tiers",
                 f"{heure(ancre.date)}, par {ancre.autorite} (RFC 3161, entrée n° {ancre.numero})"
                 if ancre else "Pas encore. Téléchargez à nouveau ce certificat plus tard.")]),
        Spacer(1, 8 * mm),
        _verification(scelle.code, "Scannez le code, puis choisissez le fichier d'origine. "
                                   "Il reste sur votre appareil : seule son empreinte est comparée."),
        Spacer(1, 4 * mm),
        _p("Le scellement prouve l'intégrité du fichier depuis son dépôt. Il ne prouve ni la date de "
           "prise de vue, ni la réalité de la scène. Le juge apprécie la valeur de la preuve.", PETIT),
    ], f"Scellé {scelle.code}")


def constat(brouillon: Constat, auteur: Utilisateur, preuves: list[tuple[Preuve, bytes]],
            code: str, date: datetime, externe: bool) -> bytes:
    blocs = []
    for rang, (preuve, donnees) in enumerate(preuves, start=1):
        s: Scelle = preuve.scelle
        contenu = [_p(f"Pièce {rang} : {preuve.nom}", SECTION)]
        if preuve.type_mime.startswith("image/") and (image := vignette(donnees)):
            photo = Image(io.BytesIO(image))
            echelle = min(120 * mm / photo.imageWidth, 85 * mm / photo.imageHeight)
            photo.drawWidth, photo.drawHeight = photo.imageWidth * echelle, photo.imageHeight * echelle
            photo.hAlign = "LEFT"
            contenu += [photo, Spacer(1, 2 * mm)]
        contenu.append(_fiche([
            ("Description", preuve.description or "Sans description"),
            ("Scellée le", heure(s.date)), ("Capturée le (déclaré)", heure(preuve.capturee_le)),
            ("Empreinte SHA-256", _p(s.sha256, CODE)),
            ("Registre et code", f"Entrée n° {s.entree}, code {s.code}")]))
        blocs.append(KeepTogether(contenu))
    return _construire(brouillon.titre, [
        _p("Constat", TITRE), _p(brouillon.titre), Spacer(1, 4 * mm),
        _fiche([("Établi par", f"{auteur.nom}, {ROLES[auteur.role].lower()}"),
                ("Étude", f"{auteur.organisation}, {auteur.ville}"), ("Établi le" if externe else "Signé le", heure(date)),
                ("Dossier", str(brouillon.dossier_id))]),
        _p("Observations", SECTION), _p(brouillon.observations), *blocs, Spacer(1, 10 * mm),
        KeepTogether([
            _verification(code, "Scannez le code, puis choisissez ce PDF : toute modification, "
                                "même d'un seul caractère, sera détectée."),
            Spacer(1, 3 * mm),
            _p("Document à signer par son auteur avec son propre certificat. Sans cette signature, il "
               "n'a pas de valeur de constat." if externe else
               "Document signé électroniquement par la plateforme Scellé au nom du compte ci-dessus. "
               "Ce n'est pas une signature électronique qualifiée.", PETIT)]),
    ], f"Constat scellé {code}")


def synthese(dossier: Dossier) -> bytes:
    """Le récit dans l'ordre des dates, avec le numéro et le code de chaque pièce."""
    numeros = {p.id: i for i, p in enumerate(dossier.preuves, 1)}

    def pieces(fait_id) -> list[str]:
        return [f"Pièce {numeros[p.id]} : {p.nom}" for p in dossier.preuves if p.fait_id == fait_id]

    faits = [KeepTogether([_p(f"{f.date:%d/%m/%Y}", SECTION), _p(f.texte),
                           *(_p(texte, PETIT) for texte in pieces(f.id))]) for f in dossier.faits]
    liste = [(f"Pièce {numeros[p.id]}", _p(
        f"{p.nom}\n{p.description or 'Sans description'}\nScellée le {heure(p.scelle.date)}, "
        f"code {p.scelle.code}", PETIT)) for p in dossier.preuves]
    dates = [(f"{e.date:%d/%m/%Y}", e.libelle + (" (terminée)" if e.faite else ""))
             for e in dossier.echeances]
    return _construire(dossier.titre, [
        _p(dossier.titre, TITRE), _p(f"Dossier de {dossier.declarant.nom}"),
        *([_p("Situation", SECTION), _p(dossier.description)] if dossier.description else []),
        Spacer(1, 4 * mm), _p("Chronologie", TITRE),
        *(faits or [_p("Aucun fait daté.")]),
        Spacer(1, 6 * mm), _p("Pièces", TITRE), _fiche(liste) if liste else _p("Aucune pièce."),
        *([Spacer(1, 6 * mm), _p("Échéances", TITRE), _fiche(dates)] if dates else []),
        Spacer(1, 6 * mm),
        _p(f"Chaque pièce se vérifie avec son code sur {config.adresse_site.rstrip('/')}/verifier. Les faits "
           "sont rapportés par les membres du dossier : ce document n'est ni une plainte ni un constat.", PETIT),
    ], "Synthèse établie avec Scellé")
