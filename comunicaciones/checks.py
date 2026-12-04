"""Comprobaciones de despliegue para la autenticacion corporativa."""
from pathlib import Path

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
