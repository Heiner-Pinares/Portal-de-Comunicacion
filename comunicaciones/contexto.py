from pathlib import Path

from django.conf import settings

_ESTATICOS = Path(__file__).resolve().parent / "static" / "comunicaciones"


def _version_estaticos():
    """Fecha del último cambio en CSS/JS/imágenes: obliga al navegador a bajar la versión nueva."""
    try:
        return str(int(max(f.stat().st_mtime for f in _ESTATICOS.rglob("*") if f.is_file())))
    except ValueError:
        return "1"


def portal(request):
    """Datos que usan todas las plantillas: modo de acceso y la persona que inició sesión."""
    user = getattr(request, "user", None)
    persona = getattr(request, "persona", None)
    sesion = bool(user and user.is_authenticated and user.get_username() != "portal")
    if sesion:
        nombre = persona.nombre_corto if persona else (user.get_full_name() or "Superusuario")
        puesto = persona.rol_corto if persona else ""
        iniciales = "".join(p[:1] for p in nombre.split()[:2]).upper()
    else:
        nombre = puesto = iniciales = ""
    return {
        "modo_acceso": settings.PORTAL_ACCESO,
        "ad_enabled": settings.AD_ENABLED,
        "ad_default_role": settings.AD_DEFAULT_ROLE,
        "v": _version_estaticos(),
        "sesion_iniciada": sesion,
        "sesion_nombre": nombre,
        "sesion_puesto": puesto,
        "sesion_iniciales": iniciales,
        "sesion_rol": "Superusuario" if sesion and user.is_superuser else "Usuario",
    }
