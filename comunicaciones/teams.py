"""Publicación mediante un webhook de Flujos de trabajo de Microsoft Teams."""

import json
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from django.conf import settings
from django.utils.text import Truncator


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
        parsed = urlsplit(url)
        if (nombre and len(nombre) <= 100 and parsed.scheme == "https" and parsed.hostname
                and parsed.username is None and not parsed.fragment and parse_qs(parsed.query).get("sig")
                and not any(char.isspace() for char in url)):
            return nombre, url
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def publicar(comunicacion):
    destino = destino_del_grupo(comunicacion.grupo_destinatarios_id)
    if destino is None:
        raise TeamsError("El grupo no tiene un flujo de Teams configurado.")
    nombre, url = destino
    portal = settings.PORTAL_PUBLIC_URL.rstrip("/")
    if not portal:
        raise TeamsError("Falta configurar la URL pública del portal para Teams.")
    enlace = portal + comunicacion.get_absolute_url() + "?o=teams"
    cuerpo = [
        {"type": "TextBlock", "text": "Gerencia de Facturación a Clientes", "wrap": True},
        {"type": "TextBlock", "text": comunicacion.titulo, "size": "Large", "weight": "Bolder", "wrap": True},
    ]
    if comunicacion.subtitulo:
        cuerpo.append({"type": "TextBlock", "text": comunicacion.subtitulo, "wrap": True})
    cuerpo.append({"type": "TextBlock", "text": Truncator(comunicacion.mensaje).chars(1500), "wrap": True})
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
    try:
        peticion = Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), method="POST",
                           headers={"Content-Type": "application/json; charset=utf-8"})
        with build_opener(_SinRedireccion()).open(peticion, timeout=10) as respuesta:
            if 200 <= respuesta.status < 300:
                return nombre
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
