"""Lecture prudente des photos : vignette et informations déclarées par l'appareil."""

import io

from PIL import ExifTags, Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 80_000_000  # au-delà, l'image est refusée (bombe de décompression)
ERREURS = (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning,
           OSError, ValueError, SyntaxError, TypeError, KeyError, ZeroDivisionError)


def _degres(valeur, repere: str) -> float:
    d, m, s = (float(x) for x in valeur)
    return round((d + m / 60 + s / 3600) * (-1 if repere in ("S", "W") else 1), 5)


def origine(donnees: bytes) -> str | None:
    """Date, appareil et position inscrits dans la photo. Modifiables avant le scellement."""
    try:
        with Image.open(io.BytesIO(donnees)) as image:
            exif = image.getexif()
            detail, gps = exif.get_ifd(ExifTags.IFD.Exif), exif.get_ifd(ExifTags.IFD.GPSInfo)
    except ERREURS:
        return None
    infos = []
    if date := detail.get(ExifTags.Base.DateTimeOriginal) or exif.get(ExifTags.Base.DateTime):
        infos.append(f"prise le {date}")
    modele = " ".join(str(exif.get(c, "")).strip("\x00 ") for c in (
        ExifTags.Base.Make, ExifTags.Base.Model)).strip()
    if modele:
        infos.append(f"appareil {modele}")
    try:
        latitude, longitude = _degres(gps[2], gps[1]), _degres(gps[4], gps[3])
        infos.append(f"position {latitude}, {longitude}")
    except ERREURS:
        pass
    return ", ".join(infos)[:500].replace("\x00", "") or None


def vignette(donnees: bytes, cote: int = 900) -> bytes | None:
    try:
        with Image.open(io.BytesIO(donnees)) as image:
            if image.format not in ("JPEG", "PNG", "WEBP", "GIF", "BMP", "TIFF"):
                return None
            image.draft("RGB", (cote, cote))
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((cote, cote))
            sortie = io.BytesIO()
            image.save(sortie, "JPEG", quality=82)
            return sortie.getvalue()
    except ERREURS:
        return None
