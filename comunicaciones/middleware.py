"""
Acceso libre: mientras PORTAL_ACCESO_LIBRE esté activo, nadie ve una pantalla de ingreso.
Cada visita entra con un usuario interno del portal, sin contraseña.

Para el despliegue real se desactiva (PORTAL_ACCESO_LIBRE=0) y se usa el inicio de sesión
corporativo, así «quién lo lanzó» y «lo vio» quedan ligados a cada cuenta.
"""
from django.conf import settings
from django.contrib.auth import get_user_model, login

USUARIO_PORTAL = "portal"


def usuario_portal():
    User = get_user_model()
    user, creado = User.objects.get_or_create(
        username=USUARIO_PORTAL,
        defaults=dict(first_name="Portal", last_name="GFAC", is_staff=True, is_superuser=True),
    )
    if creado:
        user.set_unusable_password()
        user.save()
    return user


def limpiar_cuenta(cuenta):
    """«CLARO\\alopez» o «alopez@claro.com.pe» -> «alopez»."""
    cuenta = (cuenta or "").strip()
    cuenta = cuenta.split("\\")[-1].split("@")[0]
    return cuenta.lower()[:150]


def usuario_de_cuenta(cuenta):
    """
    Devuelve el usuario de una cuenta de Windows. Si la cuenta es el código C (o el inicio del correo)
    de una persona de la lista, se usa el usuario de esa persona; si no, se crea uno con el nombre de la cuenta.
    """
    from .models import Destinatario

    User = get_user_model()
    persona = (Destinatario.objects.filter(codigo__iexact=cuenta).first()
               or Destinatario.objects.filter(correo__istartswith=f"{cuenta}@").first())
    if persona and persona.usuario_id:
        user = persona.usuario
    else:
        user, creado = User.objects.get_or_create(username=cuenta)
        if creado:
            user.set_unusable_password()
        if persona:
            partes = persona.nombre.split(" ", 1)
            user.first_name, user.last_name = partes[0], (partes[1] if len(partes) > 1 else "")
            persona.usuario = user
            persona.save(update_fields=["usuario"])
    if cuenta in settings.PORTAL_ADMINS or (persona and persona.codigo in settings.PORTAL_ADMIN_CODIGOS):
        user.is_staff = user.is_superuser = True
    user.save()
    return user


class CuentaWindowsMiddleware:
    """Identifica a la persona por la cuenta de Windows que entrega el servidor, sin pedirle nada."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if settings.PORTAL_ACCESO == "windows":
            cuenta = limpiar_cuenta(request.META.get(settings.PORTAL_VARIABLE_CUENTA, ""))
            if cuenta and (not request.user.is_authenticated or request.session.get("cuenta_windows") != cuenta):
                login(request, usuario_de_cuenta(cuenta), backend="django.contrib.auth.backends.ModelBackend")
                request.session["cuenta_windows"] = cuenta
        return self.get_response(request)


def nombre_de_cuenta(request):
    """Nombre de la persona si el portal la reconoce (por la IP de su laptop o por su cuenta); vacío si no."""
    persona = getattr(request, "persona", None)
    if persona:
        return persona.nombre
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated or user.get_username() == USUARIO_PORTAL:
        return ""
    persona = getattr(user, "destinatario", None)
    return (persona.nombre if persona else "") or user.get_full_name() or user.get_username()


class AccesoLibreMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if settings.PORTAL_ACCESO_LIBRE and not request.user.is_authenticated:
            login(request, usuario_portal(), backend="django.contrib.auth.backends.ModelBackend")
        return self.get_response(request)


COOKIE_VISITANTE = "gfac_visitante"
COOKIE_NOMBRE = "gfac_nombre"
UN_ANIO = 60 * 60 * 24 * 365


class VisitanteMiddleware:
    """Da a cada navegador un identificador anónimo para contar quién abre cada comunicado."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        import uuid
        from urllib.parse import unquote

        actual = request.COOKIES.get(COOKIE_VISITANTE, "")
        try:
            uuid.UUID(actual)
            nuevo = False
        except ValueError:
            actual, nuevo = str(uuid.uuid4()), True
        request.visitante = actual
        request.nombre_visitante = unquote(request.COOKIES.get(COOKIE_NOMBRE, ""))[:120]
        respuesta = self.get_response(request)
        if nuevo:
            respuesta.set_cookie(COOKIE_VISITANTE, actual, max_age=UN_ANIO, samesite="Lax", httponly=True)
        return respuesta



def ip_de(request):
    if settings.PORTAL_IP_DESDE_PROXY:
        reenviada = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if reenviada:
            return reenviada.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")


def es_generico(user):
    return not user.is_authenticated or user.get_username() == USUARIO_PORTAL


class IdentidadMiddleware:
    """
    Reconoce a la persona por la IP fija de su laptop y decide quién puede administrar.

    request.ip        IP desde la que llega la visita
    request.persona   persona de la lista que tiene esa IP (o la de su cuenta de Windows), si hay
    request.es_admin  puede entrar a «Administrar matriz y personas»
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.shortcuts import render

        from .models import Destinatario

        from django.contrib.auth.views import redirect_to_login

        from django.contrib.auth import logout

        request.ip = ip_de(request)
        user = request.user
        if settings.PORTAL_ACCESO == "login" and user.is_authenticated and user.get_username() == USUARIO_PORTAL:
            # Sesión que quedó abierta del modo libre: se cierra para que aparezca «Inicia sesión»
            logout(request)
            user = request.user
        if settings.PORTAL_ACCESO == "login":
            # Con inicio de sesión, la persona es la de su cuenta y administra quien es Superusuario
            request.persona = getattr(user, "destinatario", None) if user.is_authenticated else None
            request.es_admin = bool(user.is_authenticated and user.is_superuser)
        else:
            persona = Destinatario.objects.filter(ip=request.ip, activo=True).first() if request.ip else None
            if not persona and not es_generico(user):
                persona = getattr(user, "destinatario", None)
            request.persona = persona
            request.es_admin = (
                request.ip in settings.PORTAL_IPS_LOCALES
                or bool(persona and persona.administra_portal and persona.ip == request.ip)
                or (not es_generico(user) and user.is_staff)
            )
        if request.path.startswith("/admin/") and not request.es_admin:
            if not user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            return render(request, "comunicaciones/sin_permiso.html", status=403)
        return self.get_response(request)
