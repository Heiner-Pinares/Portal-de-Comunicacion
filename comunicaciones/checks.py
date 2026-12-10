"""Comprobaciones de despliegue para la autenticacion corporativa."""
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.core.checks import Error, Warning, register

from .autenticacion import MODOS_AD


@register()
def comprobar_active_directory(app_configs, **kwargs):
    if not settings.AD_ENABLED:
        return []

    resultados = []
    obligatorias = (settings.AD_HOST, settings.AD_NETBIOS_DOMAIN, settings.AD_BASE_DN)
    if not all(obligatorias):
        resultados.append(
            Error(
                "La configuracion de Active Directory esta incompleta.",
                hint="Revise AD_HOST, AD_NETBIOS_DOMAIN y AD_BASE_DN.",
                id="comunicaciones.E001",
            )
        )
    modo = str(settings.AD_MODE).strip().lower()
    if modo not in MODOS_AD:
        resultados.append(
            Error(
                "AD_MODE debe ser plano, starttls o ldaps.",
                id="comunicaciones.E002",
            )
        )
    elif MODOS_AD[modo] == "plano":
        resultados.append(
            Warning(
                "Active Directory usa LDAP/NTLM por el puerto 389 sin TLS, como el portal 4DX.",
                hint="Migre a StartTLS o LDAPS cuando TI renueve y entregue los certificados.",
                id="comunicaciones.W001",
            )
        )
    if settings.AD_CA_CERT_FILE and not Path(settings.AD_CA_CERT_FILE).is_file():
        resultados.append(
            Error(
                f"No existe el certificado CA configurado: {settings.AD_CA_CERT_FILE}",
                id="comunicaciones.E003",
            )
        )
    return resultados


@register()
def comprobar_asistente_ia(app_configs, **kwargs):
    if not settings.AI_ASSISTANT_ENABLED:
        return []
    resultados = []
    if not settings.POWER_AUTOMATE_URL:
        resultados.append(
            Error(
                "AI_ASSISTANT_ENABLED esta activo, pero falta POWER_AUTOMATE_URL.",
                hint="Configure la URL firmada en el servidor o desactive el asistente.",
                id="comunicaciones.E010",
            )
        )
    else:
        parsed = urlsplit(settings.POWER_AUTOMATE_URL)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
            resultados.append(
                Error(
                    "POWER_AUTOMATE_URL debe ser una URL HTTPS valida sin credenciales embebidas ni fragmento.",
                    id="comunicaciones.E011",
                )
            )
    numeric = {
        "AI_REQUEST_TIMEOUT": settings.AI_REQUEST_TIMEOUT,
        "AI_MAX_INPUT_LENGTH": settings.AI_MAX_INPUT_LENGTH,
        "AI_MAX_CONTEXT_LENGTH": settings.AI_MAX_CONTEXT_LENGTH,
        "AI_MAX_RESPONSE_LENGTH": settings.AI_MAX_RESPONSE_LENGTH,
        "AI_RATE_LIMIT_REQUESTS": settings.AI_RATE_LIMIT_REQUESTS,
        "AI_RATE_LIMIT_WINDOW": settings.AI_RATE_LIMIT_WINDOW,
        "AI_MAX_CONCURRENT_REQUESTS": settings.AI_MAX_CONCURRENT_REQUESTS,
        "AI_DUPLICATE_CACHE_SECONDS": settings.AI_DUPLICATE_CACHE_SECONDS,
    }
    invalidos = [nombre for nombre, valor in numeric.items() if valor <= 0]
    if invalidos:
        resultados.append(
            Error(
                "La configuracion numerica de la IA debe contener valores positivos.",
                hint="Revise: " + ", ".join(invalidos),
                id="comunicaciones.E012",
            )
        )
    return resultados
