"""Correo corporativo entregado a sendmail mediante una conexion SSH verificada."""

from __future__ import annotations

import logging
import shlex
import socket
from dataclasses import dataclass
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formataddr, formatdate, getaddresses, make_msgid
from pathlib import Path
from urllib.parse import urljoin

import paramiko
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.text import Truncator

from .models import Comunicacion, Envio, Medio, Recepcion

log = logging.getLogger(__name__)

ROL_PARA = "Correo (Para)"
ROL_CC = "Correo (CC)"


class CorreoCorporativoError(Exception):
    """Fallo controlado que puede mostrarse sin exponer secretos ni trazas."""

    def __init__(self, mensaje: str, *, codigo: str, incierto: bool = False):
        super().__init__(mensaje)
        self.codigo = codigo
        self.incierto = incierto


@dataclass(frozen=True)
class ResultadoCorreo:
    aceptado: bool
    duplicado: bool = False
    codigo_salida: int | None = None


def _normalizar_direcciones(valores: list[str]) -> list[str]:
    """Valida y elimina duplicados ignorando mayusculas y minusculas."""

    resultado: list[str] = []
    vistos: set[str] = set()
    for _, direccion in getaddresses(valores):
        direccion = direccion.strip()
        try:
            validate_email(direccion)
        except ValidationError as exc:
            raise CorreoCorporativoError(
                "Un destinatario tiene una direccion de correo no valida.",
                codigo="DIRECCION_INVALIDA",
            ) from exc
        clave = direccion.casefold()
        if clave not in vistos:
            vistos.add(clave)
            resultado.append(direccion)
    return resultado


def _ruta_configurada(valor: str) -> Path:
    ruta = Path(valor)
    return ruta if ruta.is_absolute() else Path(settings.BASE_DIR) / ruta


def _leer_flyer(flyer):
    try:
        with flyer.open("rb") as archivo:
            contenido = archivo.read()
    except OSError as exc:
        raise CorreoCorporativoError("No se pudo leer el flyer del correo.", codigo="FLYER_INACCESIBLE") from exc

    if contenido.startswith(b"\x89PNG\r\n\x1a\n"):
        return contenido, "png"
    if contenido.startswith(b"\xff\xd8\xff"):
        return contenido, "jpeg"
    if contenido.startswith((b"GIF87a", b"GIF89a")):
        return contenido, "gif"
    if contenido.startswith(b"RIFF") and contenido[8:12] == b"WEBP":
        return contenido, "webp"
    raise CorreoCorporativoError("El flyer del correo debe ser una imagen válida.", codigo="FLYER_FORMATO")


def _agregar_cuerpo(mensaje, comunicacion, url, dominio, *, codigo="", recordatorio=False):
    resumen = Truncator(" ".join(comunicacion.mensaje.split())).chars(280)
    imagen = None
    if comunicacion.flyer:
        try:
            imagen = _leer_flyer(comunicacion.flyer)
        except CorreoCorporativoError as exc:
            if not recordatorio:
                raise
            log.warning("Recordatorio de la comunicacion %s sin flyer: %s", comunicacion.pk, exc.codigo)

    cid = make_msgid(idstring="flyer", domain=dominio) if imagen else ""
    html = render_to_string("comunicaciones/correo_corporativo.html", {
        "c": comunicacion, "codigo": codigo, "url": url, "resumen": resumen,
        "flyer_cid": cid[1:-1], "recordatorio": recordatorio,
    })
    encabezado = f"{codigo} - {comunicacion.titulo}" if codigo else comunicacion.titulo
    texto = [encabezado, comunicacion.subtitulo, resumen, f"Ver comunicado: {url}"]
    mensaje.set_content("\n\n".join(parte for parte in texto if parte))
    mensaje.add_alternative(html, subtype="html")
    if imagen:
        contenido, subtipo = imagen
        cuerpo_html = mensaje.get_body(preferencelist=("html",))
        cuerpo_html.add_related(contenido, maintype="image", subtype=subtipo, cid=cid, disposition="inline")
        cuerpo_html.set_param("type", "text/html")


class CorreoCorporativoService:
    """Construye, entrega y registra una sola vez el correo de una comunicacion."""

    BLOQUEAN_REENVIO = ("CORREO_INICIADO", "CORREO_ACEPTADO", "CORREO_INCIERTO")

    @staticmethod
    def _password() -> str:
        ruta = _ruta_configurada(settings.CORREO_SSH_PASSWORD_FILE)
        try:
            if not ruta.is_file() or ruta.stat().st_size == 0:
                raise FileNotFoundError(str(ruta))
            password = ruta.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise CorreoCorporativoError(
                "Falta preparar el secreto SSH del correo en el servidor.",
                codigo="SSH_SECRETO_NO_PREPARADO",
            ) from exc
        if not password:
            raise CorreoCorporativoError(
                "Falta preparar el secreto SSH del correo en el servidor.",
                codigo="SSH_SECRETO_NO_PREPARADO",
            )
        return password

    @classmethod
    def _configuracion(cls) -> str:
        if not settings.CORREO_ENABLED:
            raise CorreoCorporativoError(
                "El envio corporativo de correo esta deshabilitado en el servidor.",
                codigo="DESHABILITADO",
            )
        faltantes = [
            nombre
            for nombre, valor in (
                ("CORREO_SSH_HOST", settings.CORREO_SSH_HOST),
                ("CORREO_SSH_USER", settings.CORREO_SSH_USER),
                ("CORREO_REMITENTE_EMAIL", settings.CORREO_REMITENTE_EMAIL),
                ("PORTAL_PUBLIC_URL", settings.PORTAL_PUBLIC_URL),
            )
            if not str(valor).strip()
        ]
        if faltantes:
            raise CorreoCorporativoError(
                "Falta configurar el envio corporativo: " + ", ".join(faltantes) + ".",
                codigo="CONFIGURACION_INCOMPLETA",
            )
        remitente = _normalizar_direcciones([settings.CORREO_REMITENTE_EMAIL])
        cls._password()
        return remitente[0]

    @staticmethod
    def _destinatarios(comunicacion: Comunicacion):
        recepciones = list(
            comunicacion.recepciones.filter(recibio_por__in=[ROL_PARA, ROL_CC])
            .select_related("destinatario")
            .order_by("destinatario__nombre")
        )
        para_personas = [r.destinatario for r in recepciones if r.recibio_por == ROL_PARA]
        cc_personas = [r.destinatario for r in recepciones if r.recibio_por == ROL_CC]
        if not para_personas:
            raise CorreoCorporativoError(
                "Selecciona al menos una persona como destinatario directo.",
                codigo="SIN_DESTINATARIOS_PARA",
            )
        for persona in [*para_personas, *cc_personas]:
            if not persona.activo:
                raise CorreoCorporativoError(
                    f"{persona.nombre} ya no esta activo.", codigo="DESTINATARIO_INACTIVO"
                )
            if not (persona.correo or "").strip():
                raise CorreoCorporativoError(
                    f"{persona.nombre} no tiene un correo registrado.", codigo="DESTINATARIO_SIN_CORREO"
                )
        para = _normalizar_direcciones([p.correo for p in para_personas])
        copia = _normalizar_direcciones([p.correo for p in cc_personas])
        claves_para = {direccion.casefold() for direccion in para}
        copia = [direccion for direccion in copia if direccion.casefold() not in claves_para]
        return para, copia

    @classmethod
    def construir_mensaje(cls, comunicacion: Comunicacion) -> tuple[EmailMessage, list[str]]:
        remitente = cls._configuracion()
        comunicacion = Comunicacion.objects.select_related("tipo", "area").get(pk=comunicacion.pk)
        para, copia = cls._destinatarios(comunicacion)
        codigo = f"COM-{comunicacion.pk:06d}"
        url = urljoin(
            settings.PORTAL_PUBLIC_URL.rstrip("/") + "/",
            reverse("comunicaciones:detalle", args=[comunicacion.pk]).lstrip("/"),
        ) + "?o=correo"
        dominio = remitente.rsplit("@", 1)[-1]
        mensaje = EmailMessage(policy=SMTP)
        mensaje["From"] = formataddr((settings.CORREO_REMITENTE_NOMBRE, remitente))
        mensaje["To"] = ", ".join(para)
        if copia:
            mensaje["Cc"] = ", ".join(copia)
        mensaje["Subject"] = f"[GFAC] {codigo} - {comunicacion.titulo}"
        mensaje["Date"] = formatdate(localtime=True)
        mensaje["Message-ID"] = make_msgid(domain=dominio)
        _agregar_cuerpo(mensaje, comunicacion, url, dominio, codigo=codigo)
        return mensaje, [*para, *copia]

    @classmethod
    def construir_recordatorio(
        cls, comunicacion: Comunicacion, recepcion: Recepcion
    ) -> tuple[EmailMessage, list[str]]:
        """Construye un recordatorio individual con su enlace personal de seguimiento."""

        remitente = cls._configuracion()
        comunicacion = Comunicacion.objects.select_related("tipo", "area", "grupo_destinatarios").get(
            pk=comunicacion.pk
        )
        recepcion = Recepcion.objects.select_related("destinatario").get(
            pk=recepcion.pk, comunicacion=comunicacion
        )
        persona = recepcion.destinatario
        if not persona.activo:
            raise CorreoCorporativoError(
                f"{persona.nombre} ya no esta activo.", codigo="DESTINATARIO_INACTIVO"
            )
        destinatarios = _normalizar_direcciones([persona.correo or ""])
        enlace = urljoin(
            settings.PORTAL_PUBLIC_URL.rstrip("/") + "/",
            reverse("comunicaciones:abrir", args=[recepcion.token]).lstrip("/"),
        )
        dominio = remitente.rsplit("@", 1)[-1]
        mensaje = EmailMessage(policy=SMTP)
        mensaje["From"] = formataddr((settings.CORREO_REMITENTE_NOMBRE, remitente))
        mensaje["To"] = destinatarios[0]
        mensaje["Subject"] = f"Recordatorio: [GFAC] {comunicacion.titulo}"
        mensaje["Date"] = formatdate(localtime=True)
        mensaje["Message-ID"] = make_msgid(domain=dominio)
        _agregar_cuerpo(mensaje, comunicacion, enlace, dominio, recordatorio=True)
        return mensaje, destinatarios

    @classmethod
    def enviar_recordatorio(cls, comunicacion: Comunicacion, recepcion: Recepcion) -> ResultadoCorreo:
        """Entrega el recordatorio por el mismo SSH/sendmail corporativo del envío inicial."""

        mensaje, destinatarios = cls.construir_recordatorio(comunicacion, recepcion)
        codigo = cls._enviar_sendmail(mensaje, destinatarios)
        return ResultadoCorreo(aceptado=True, codigo_salida=codigo)

    @classmethod
    def _enviar_sendmail(cls, mensaje: EmailMessage, destinatarios: list[str]) -> int:
        if not destinatarios:
            raise CorreoCorporativoError(
                "No existe ningun destinatario valido para el correo.", codigo="SIN_DESTINATARIOS"
            )
        known_hosts = _ruta_configurada(settings.CORREO_SSH_KNOWN_HOSTS)
        try:
            if not known_hosts.is_file() or known_hosts.stat().st_size == 0:
                raise FileNotFoundError(str(known_hosts))
        except OSError as exc:
            raise CorreoCorporativoError(
                "Falta preparar la identidad SSH del servidor de correo.",
                codigo="SSH_IDENTIDAD_NO_PREPARADA",
            ) from exc

        cliente = paramiko.SSHClient()
        envio_iniciado = False
        try:
            try:
                cliente.load_host_keys(str(known_hosts))
            except (OSError, paramiko.SSHException) as exc:
                raise CorreoCorporativoError(
                    "No se pudo leer la identidad SSH verificada del servidor de correo.",
                    codigo="SSH_IDENTIDAD_NO_PREPARADA",
                ) from exc
            cliente.set_missing_host_key_policy(paramiko.RejectPolicy())
            cliente.connect(
                hostname=settings.CORREO_SSH_HOST,
                port=settings.CORREO_SSH_PORT,
                username=settings.CORREO_SSH_USER,
                password=cls._password(),
                timeout=settings.CORREO_SSH_TIMEOUT,
                banner_timeout=settings.CORREO_SSH_TIMEOUT,
                auth_timeout=settings.CORREO_SSH_TIMEOUT,
                allow_agent=False,
                look_for_keys=False,
            )
            comando = "sendmail -i -- " + " ".join(shlex.quote(d) for d in destinatarios)
            # Todas las direcciones fueron validadas por Django y cada argumento
            # queda citado para el shell POSIX remoto; no se incorpora texto libre.
            entrada, salida, _errores = cliente.exec_command(  # nosec B601
                comando, timeout=settings.CORREO_SSH_TIMEOUT
            )
            envio_iniciado = True
            entrada.write(mensaje.as_bytes())
            entrada.flush()
            entrada.channel.shutdown_write()
            codigo = salida.channel.recv_exit_status()
            if codigo != 0:
                log.warning("sendmail rechazo una comunicacion (codigo=%s)", codigo)
                raise CorreoCorporativoError(
                    f"El servidor de correo rechazo el mensaje (codigo {codigo}).",
                    codigo="SENDMAIL_RECHAZADO",
                )
            return codigo
        except paramiko.AuthenticationException as exc:
            raise CorreoCorporativoError(
                "El servidor de correo rechazo las credenciales SSH.", codigo="SSH_AUTENTICACION"
            ) from exc
        except paramiko.BadHostKeyException as exc:
            raise CorreoCorporativoError(
                "La identidad SSH del servidor de correo cambio; el envio fue bloqueado.",
                codigo="SSH_IDENTIDAD_CAMBIADA",
            ) from exc
        except CorreoCorporativoError:
            raise
        except (paramiko.ssh_exception.NoValidConnectionsError, socket.timeout, TimeoutError) as exc:
            raise CorreoCorporativoError(
                "El resultado del envio es incierto; no se reenviara automaticamente."
                if envio_iniciado
                else "No se pudo acceder al servidor de correo.",
                codigo="ENVIO_INCIERTO" if envio_iniciado else "SSH_INACCESIBLE",
                incierto=envio_iniciado,
            ) from exc
        except (paramiko.SSHException, OSError) as exc:
            raise CorreoCorporativoError(
                "El resultado del envio es incierto; no se reenviara automaticamente."
                if envio_iniciado
                else "No se pudo establecer la conexion segura con el servidor de correo.",
                codigo="ENVIO_INCIERTO" if envio_iniciado else "SSH_CONEXION",
                incierto=envio_iniciado,
            ) from exc
        finally:
            cliente.close()

    @classmethod
    def enviar(cls, comunicacion: Comunicacion) -> ResultadoCorreo:
        """Entrega una comunicacion una sola vez y conserva el resultado en Envio."""

        with transaction.atomic():
            envio = Envio.objects.select_for_update().get(
                comunicacion=comunicacion, medio__codigo=Medio.CORREO
            )
            if envio.estado == Envio.ENVIADO or envio.detalle.startswith(cls.BLOQUEAN_REENVIO):
                return ResultadoCorreo(aceptado=False, duplicado=True)
            envio.estado = Envio.PENDIENTE
            envio.detalle = "CORREO_INICIADO"
            envio.save(update_fields=["estado", "detalle"])

        try:
            mensaje, destinatarios = cls.construir_mensaje(comunicacion)
            codigo = cls._enviar_sendmail(mensaje, destinatarios)
        except CorreoCorporativoError as exc:
            envio.estado = Envio.ERROR
            prefijo = "CORREO_INCIERTO" if exc.incierto else "CORREO_FALLIDO"
            envio.detalle = f"{prefijo}:{exc.codigo} - {exc}"[:255]
            envio.save(update_fields=["estado", "detalle"])
            raise

        envio.estado = Envio.ENVIADO
        envio.fecha_envio = timezone.now()
        envio.detalle = "CORREO_ACEPTADO: sendmail acepto el mensaje; no confirma entrega en Outlook."
        envio.save(update_fields=["estado", "fecha_envio", "detalle"])
        comunicacion.recepciones.filter(recibio_por__in=[ROL_PARA, ROL_CC]).update(recibido=True)
        return ResultadoCorreo(aceptado=True, codigo_salida=codigo)
