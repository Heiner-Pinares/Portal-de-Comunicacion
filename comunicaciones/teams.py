"""Publicación mediante un webhook de Flujos de trabajo de Microsoft Teams."""

import json
from base64 import b64encode
from html import escape
from http.client import HTTPException
from io import BytesIO
from pathlib import Path
from typing import NamedTuple
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from django.conf import settings
from django.utils.text import Truncator
from PIL import Image, ImageOps


# El conector de Teams admite aproximadamente 28 KB por mensaje.
MAX_BYTES_SOLICITUD = 24_000
# Límite de hostedContents de Microsoft Graph para la imagen original.
MAX_BYTES_ORIGINAL = 4_000_000


class DestinoTeams(NamedTuple):
    nombre: str
    url: str
    modo: str


class TeamsError(Exception):
    def __init__(self, mensaje, incierto=False):
        super().__init__(mensaje)
        self.incierto = incierto


class _SinRedireccion(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def destino_del_grupo(grupo_id):
    """Lee el nombre y webhook asignados a un ID de grupo de la base de datos."""
    if not grupo_id:
        return None
    ruta = Path(settings.TEAMS_CONFIG_DIR) / f"teams_grupo_{grupo_id}.json"
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
        nombre = datos["destino"].strip()
        url = datos["url"].strip()
        modo = datos.get("modo", "tarjeta")
        parsed = urlsplit(url)
        if (modo in ("tarjeta", "original") and nombre and len(nombre) <= 100
                and parsed.scheme == "https" and parsed.hostname
                and parsed.username is None and not parsed.fragment and parse_qs(parsed.query).get("sig")
                and not any(char.isspace() for char in url)):
            return DestinoTeams(nombre, url, modo)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def _flyer_comprimido(flyer, max_bytes):
    """Genera una copia para la tarjeta conservando las proporciones del flyer."""
    try:
        with flyer.open("rb") as archivo, Image.open(archivo, formats=["PNG", "JPEG", "GIF", "WEBP"]) as fuente:
            imagen = ImageOps.exif_transpose(fuente)
            imagen.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
            rgba = imagen.convert("RGBA")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise TeamsError("No se pudo leer el flyer para Teams. Sube una imagen PNG o JPG válida.") from None

    fondo = Image.new("RGB", rgba.size, "white")
    fondo.paste(rgba, mask=rgba.getchannel("A"))
    for lado in (1024, 768, 576, 432, 324, 216, 128):
        fondo.thumbnail((lado, lado), Image.Resampling.LANCZOS)
        for calidad in (85, 72, 58):
            with BytesIO() as buffer:
                fondo.save(buffer, format="JPEG", quality=calidad, optimize=True)
                if buffer.tell() <= max_bytes:
                    return buffer.getvalue()
    raise TeamsError("El flyer no cabe en la tarjeta de Teams. Sube una imagen más ligera.")


def _json_utf8(payload):
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _tarjeta(comunicacion, enlace):
    cuerpo = [
        {"type": "TextBlock", "text": comunicacion.titulo, "size": "Large", "weight": "Bolder", "wrap": True},
        {"type": "TextBlock", "text": Truncator(comunicacion.mensaje).chars(1500), "wrap": True},
    ]
    payload = {
        "type": "message",
        "attachments": [{
            "contentType": "application/vnd.microsoft.card.adaptive",
            "contentUrl": None,
            "content": {
                "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                "type": "AdaptiveCard",
                "version": "1.2",
                "body": cuerpo,
                "actions": [{"type": "Action.OpenUrl", "title": "Ver comunicado", "url": enlace}],
            },
        }],
    }
    if comunicacion.flyer:
        imagen = {"type": "Image", "url": "data:image/jpeg;base64,", "size": "Stretch",
                  "altText": f"Flyer de {comunicacion.titulo}"}
        cuerpo.append(imagen)
        espacio_base64 = MAX_BYTES_SOLICITUD - len(_json_utf8(payload))
        flyer = _flyer_comprimido(comunicacion.flyer, espacio_base64 // 4 * 3)
        imagen["url"] += b64encode(flyer).decode("ascii")
    return _json_utf8(payload)


def _contenido_original(flyer):
    """Lee el PNG o JPEG tal cual para que Teams aloje la imagen."""
    try:
        with flyer.open("rb") as archivo:
            datos = archivo.read(MAX_BYTES_ORIGINAL + 1)
        if len(datos) > MAX_BYTES_ORIGINAL:
            raise TeamsError("El flyer supera los 4 MB admitidos para una imagen original en Teams.")
        with Image.open(BytesIO(datos), formats=["PNG", "JPEG"]) as imagen:
            tipo = imagen.get_format_mimetype()
            imagen.verify()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise TeamsError("No se pudo leer el flyer para Teams. Sube una imagen PNG o JPG válida.") from None
    return {"@microsoft.graph.temporaryId": "1", "contentType": tipo, "contentBytes": b64encode(datos).decode("ascii")}


def _mensaje_graph(comunicacion, enlace):
    titulo = escape(comunicacion.titulo)
    mensaje = "<br>".join(escape(linea) for linea in Truncator(comunicacion.mensaje).chars(1500).splitlines())
    partes = [f"<p><strong>{titulo}</strong></p>", f"<p>{mensaje}</p>"]
    payload = {}
    if comunicacion.flyer:
        payload["hostedContents"] = [_contenido_original(comunicacion.flyer)]
        partes.append(f'<p><img src="../hostedContents/1/$value" alt="Flyer de {titulo}"></p>')
    partes.append(f'<p><a href="{escape(enlace)}">Ver comunicado</a></p>')
    payload["body"] = {"contentType": "html", "content": "".join(partes)}
    return _json_utf8(payload)


def publicar(comunicacion):
    destino = destino_del_grupo(comunicacion.grupo_destinatarios_id)
    if destino is None:
        raise TeamsError("El grupo no tiene un flujo de Teams configurado.")
    portal = settings.PORTAL_PUBLIC_URL.rstrip("/")
    if not portal:
        raise TeamsError("Falta configurar la URL pública del portal para Teams.")
    enlace = portal + comunicacion.get_absolute_url() + "?o=teams"
    if destino.modo == "original":
        contenido = _mensaje_graph(comunicacion, enlace)
        espera = 30
    else:
        contenido = _tarjeta(comunicacion, enlace)
        espera = 10
    try:
        peticion = Request(destino.url, data=contenido, method="POST",
                           headers={"Content-Type": "application/json; charset=utf-8"})
        with build_opener(_SinRedireccion()).open(peticion, timeout=espera) as respuesta:
            if 200 <= respuesta.status < 300:
                return destino.nombre
    except HTTPError as error:
        if error.code >= 500 or error.code == 408:
            raise TeamsError(f"Power Automate respondió HTTP {error.code}. Revisa el historial del flujo.",
                             incierto=True) from None
        raise TeamsError(f"Power Automate rechazó la solicitud (HTTP {error.code}). Revisa el flujo.") from None
    except (URLError, OSError, ValueError, HTTPException):
        raise TeamsError("No se obtuvo respuesta de Power Automate. Revisa el historial del flujo.",
                         incierto=True) from None
    raise TeamsError("Power Automate devolvió una respuesta inesperada. Revisa el historial del flujo.",
                     incierto=True)
