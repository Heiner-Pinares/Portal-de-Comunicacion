"""Autenticacion corporativa contra Active Directory mediante LDAP/NTLM."""
import hashlib
import logging
import re
import ssl
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import BaseBackend, ModelBackend
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from ldap3 import Connection, NONE, NTLM, Server, Tls
from ldap3.utils.conv import escape_filter_chars

from .models import Area, Destinatario
from .usuarios import partes_del_nombre

log = logging.getLogger(__name__)

MODOS_AD = {
    "plano": "plano",
    "plain": "plano",
    "ldap": "plano",
    "starttls": "starttls",
    "ldaps": "ldaps",
}


class CredencialesADInvalidas(Exception):
    """Credenciales o cuenta no autorizada; se muestra siempre como error generico."""


class ServicioADNoDisponible(Exception):
    """Configuracion, red, TLS o directorio no disponibles."""


def _mascara(codigo):
    codigo = str(codigo or "")
    return f"{codigo[:1]}*****{codigo[-2:]}" if len(codigo) >= 3 else "***"


def _ip_cliente(request):
    if request is None:
        return "sin-ip"
    if settings.PORTAL_IP_DESDE_PROXY:
        reenviada = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if reenviada:
            return reenviada.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "sin-ip")


def _clave_limite(codigo, request):
    material = f"{codigo}|{_ip_cliente(request)}".encode("utf-8", errors="ignore")
    return "ad-login:" + hashlib.sha256(material).hexdigest()


def _bloqueado(codigo, request):
    return int(cache.get(_clave_limite(codigo, request), 0)) >= settings.AD_RATE_LIMIT_ATTEMPTS


def _registrar_fallo(codigo, request):
    clave = _clave_limite(codigo, request)
    if cache.add(clave, 1, timeout=settings.AD_RATE_LIMIT_WINDOW_SECONDS):
        return
    try:
        cache.incr(clave)
    except ValueError:
        cache.set(clave, 1, timeout=settings.AD_RATE_LIMIT_WINDOW_SECONDS)


def _limpiar_fallos(codigo, request):
    cache.delete(_clave_limite(codigo, request))


def _primero(atributos, nombre):
    valor = atributos.get(nombre)
    if isinstance(valor, (list, tuple)):
        valor = valor[0] if valor else ""
    return str(valor or "").strip()


def _validar_configuracion():
    obligatorias = (settings.AD_HOST, settings.AD_NETBIOS_DOMAIN, settings.AD_BASE_DN)
    if not all(obligatorias):
        raise ServicioADNoDisponible("configuracion incompleta")
    if str(settings.AD_MODE).strip().lower() not in MODOS_AD:
        raise ServicioADNoDisponible("modo no soportado")
    if settings.AD_CA_CERT_FILE and not Path(settings.AD_CA_CERT_FILE).is_file():
        raise ServicioADNoDisponible("certificado CA inexistente")


def _modo_ad():
    return MODOS_AD[str(settings.AD_MODE).strip().lower()]


def _consultar_ad(codigo, password):
    """Valida el bind NTLM y devuelve solo atributos de perfil, nunca la clave."""
    _validar_configuracion()
    modo = _modo_ad()
    tls = None
    if modo in {"ldaps", "starttls"}:
        tls = Tls(
            validate=ssl.CERT_REQUIRED,
            ca_certs_file=settings.AD_CA_CERT_FILE or None,
        )
    servidor = Server(
        settings.AD_HOST,
        port=settings.AD_PORT,
        use_ssl=modo == "ldaps",
        tls=tls,
        connect_timeout=settings.AD_CONNECT_TIMEOUT,
        get_info=NONE,
    )
    conexion = Connection(
        servidor,
        user=f"{settings.AD_NETBIOS_DOMAIN}\\{codigo}",
        password=password,
        authentication=NTLM,
        receive_timeout=settings.AD_RECEIVE_TIMEOUT,
        auto_referrals=False,
        raise_exceptions=False,
    )
    try:
        abierto = conexion.open()
        if abierto is False:
            raise ServicioADNoDisponible("conexion rechazada")
        if modo == "starttls" and not conexion.start_tls():
            raise ServicioADNoDisponible("starttls rechazado")
        if not conexion.bind():
            descripcion = str((conexion.result or {}).get("description", ""))
            if descripcion == "invalidCredentials":
                raise CredencialesADInvalidas()
            raise ServicioADNoDisponible("bind rechazado")

        filtro = (
            "(&(objectCategory=person)(objectClass=user)"
            f"(sAMAccountName={escape_filter_chars(codigo)}))"
        )
        if not conexion.search(
            search_base=settings.AD_BASE_DN,
            search_filter=filtro,
            attributes=[
                "sAMAccountName", "displayName", "givenName", "sn", "mail",
                "department", "title", "userAccountControl",
            ],
            size_limit=2,
        ):
            raise ServicioADNoDisponible("busqueda rechazada")
        if len(conexion.entries) != 1:
            raise CredencialesADInvalidas()
        atributos = conexion.entries[0].entry_attributes_as_dict
        if _primero(atributos, "sAMAccountName").upper() != codigo:
            raise CredencialesADInvalidas()
        try:
            deshabilitada = int(_primero(atributos, "userAccountControl") or 0) & 2
        except ValueError:
            deshabilitada = 0
        if deshabilitada:
            raise CredencialesADInvalidas()
        return {
            "codigo": codigo,
            "nombre": _primero(atributos, "displayName"),
            "nombres": _primero(atributos, "givenName"),
            "apellidos": _primero(atributos, "sn"),
            "correo": _primero(atributos, "mail").lower(),
            "area": _primero(atributos, "department"),
            "cargo": _primero(atributos, "title"),
        }
    except (CredencialesADInvalidas, ServicioADNoDisponible):
        raise
    except (OSError, TimeoutError, ssl.SSLError) as exc:
        raise ServicioADNoDisponible(type(exc).__name__) from None
    except Exception as exc:
        # El detalle de la libreria no se propaga: puede contener datos del bind.
        raise ServicioADNoDisponible(type(exc).__name__) from None
    finally:
        try:
            conexion.unbind()
        except Exception as exc:
            log.debug("No se pudo cerrar la conexion AD (%s)", type(exc).__name__)
        try:
            conexion.password = None
        except Exception as exc:
            log.debug("No se pudo limpiar el objeto de conexion AD (%s)", type(exc).__name__)


def _correo_permitido(correo):
    if not correo:
        return True
    try:
        validate_email(correo)
    except ValidationError:
        return False
    dominio = correo.rsplit("@", 1)[-1].lower() if "@" in correo else ""
    return bool(dominio and dominio in settings.AD_ALLOWED_EMAIL_DOMAINS)


@transaction.atomic
def _sincronizar_usuario(perfil):
    codigo = perfil["codigo"]
    correo_ad = perfil.get("correo", "").strip().lower()
    if not _correo_permitido(correo_ad):
        raise CredencialesADInvalidas()

    persona = Destinatario.objects.select_related("usuario", "area").filter(codigo__iexact=codigo).first()
    if persona is None and correo_ad:
        persona = Destinatario.objects.select_related("usuario", "area").filter(correo__iexact=correo_ad).first()
    if persona is None and not settings.AD_SYNC_PROFILE:
        raise CredencialesADInvalidas()
    if persona is not None and not persona.activo and not settings.AD_SYNC_PROFILE:
        raise CredencialesADInvalidas()

    area_nombre = (perfil.get("area", "").strip() or "Directorio Activo")[:80]
    if persona is None:
        area, _ = Area.objects.get_or_create(nombre=area_nombre, defaults={"nombre_corto": area_nombre[:40]})
        nombre = perfil.get("nombre", "").strip() or " ".join(
            p for p in (perfil.get("nombres", ""), perfil.get("apellidos", "")) if p
        ).strip() or codigo
        persona = Destinatario.objects.create(
            codigo=codigo,
            nombre=nombre[:120],
            correo=correo_ad or None,
            cargo=perfil.get("cargo", "").strip()[:120],
            area=area,
            activo=True,
        )
    elif settings.AD_SYNC_PROFILE:
        if perfil.get("nombre", "").strip():
            persona.nombre = perfil["nombre"].strip()[:120]
        if correo_ad:
            persona.correo = correo_ad
        if perfil.get("cargo", "").strip():
            persona.cargo = perfil["cargo"].strip()[:120]
        if perfil.get("area", "").strip() and persona.area.nombre != area_nombre:
            persona.area, _ = Area.objects.get_or_create(
                nombre=area_nombre, defaults={"nombre_corto": area_nombre[:40]}
            )
        persona.activo = True
        persona.codigo = codigo

    correo_final = (persona.correo or "").lower()
    if not _correo_permitido(correo_final):
        raise CredencialesADInvalidas()

    User = get_user_model()
    user = persona.usuario
    candidato = User.objects.filter(username__iexact=codigo).first()
    if user is None:
        user = candidato
    elif candidato is not None and candidato.pk != user.pk:
        raise CredencialesADInvalidas()
    if user is None and correo_final:
        user = User.objects.filter(email__iexact=correo_final, is_superuser=False).first()
    es_admin_ad = codigo in settings.PORTAL_ADMIN_CODIGOS
    if user is not None and user.is_superuser and not es_admin_ad:
        raise CredencialesADInvalidas()
    if user is not None:
        persona_del_usuario = getattr(user, "destinatario", None)
        if persona_del_usuario is not None and persona_del_usuario.pk != persona.pk:
            raise CredencialesADInvalidas()
    if user is None:
        user = User(username=codigo)

    nombre, apellido1, apellido2 = partes_del_nombre(persona.nombre)
    user.username = codigo
    user.first_name = nombre[:150]
    user.last_name = " ".join(p for p in (apellido1, apellido2) if p)[:150]
    user.email = correo_final
    user.is_active = True
    user.is_staff = user.is_superuser = es_admin_ad
    if user.has_usable_password():
        user.set_unusable_password()
    user.save()
    if persona.usuario_id != user.pk:
        persona.usuario = user
    persona.save()

    if settings.AD_DEFAULT_ROLE:
        grupo, _ = Group.objects.get_or_create(name=settings.AD_DEFAULT_ROLE)
        user.groups.add(grupo)
    return user


class ActiveDirectoryBackend(BaseBackend):
    """Autentica codigos corporativos contra AD sin persistir la contrasena."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not settings.AD_ENABLED:
            return None
        codigo = str(username or "").strip().upper()
        if _bloqueado(codigo, request):
            log.warning("Inicio AD limitado para %s", _mascara(codigo))
            return None
        if not password or not re.fullmatch(settings.AD_USERNAME_REGEX, codigo):
            _registrar_fallo(codigo, request)
            return None
        try:
            perfil = _consultar_ad(codigo, password)
            user = _sincronizar_usuario(perfil)
        except CredencialesADInvalidas:
            _registrar_fallo(codigo, request)
            log.warning("Inicio AD rechazado para %s", _mascara(codigo))
            return None
        except ServicioADNoDisponible as exc:
            log.error("Servicio AD no disponible (%s)", str(exc))
            return None
        except Exception as exc:
            # Evita que un error de sincronizacion genere un traceback con los
            # argumentos de authenticate; solo se registra el tipo de fallo.
            log.error("No se pudo sincronizar el perfil AD (%s)", type(exc).__name__)
            return None
        finally:
            password = None
        _limpiar_fallos(codigo, request)
        log.info("Inicio AD correcto para %s", _mascara(codigo))
        return user

    def get_user(self, user_id):
        user = get_user_model().objects.filter(pk=user_id).first()
        if user is None:
            return None
        codigo = str(user.username or "").strip().upper()
        if re.fullmatch(settings.AD_USERNAME_REGEX, codigo):
            es_admin_ad = codigo in settings.PORTAL_ADMIN_CODIGOS
            if user.is_staff != es_admin_ad or user.is_superuser != es_admin_ad:
                user.is_staff = user.is_superuser = es_admin_ad
                user.save(update_fields=["is_staff", "is_superuser"])
        return user


class SuperuserModelBackend(ModelBackend):
    """Acceso local de contingencia exclusivamente para superusuarios."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        user = super().authenticate(request, username=username, password=password, **kwargs)
        return user if user is not None and user.is_superuser else None
