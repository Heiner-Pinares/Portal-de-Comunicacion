"""
Configuración del Portal de Comunicaciones GFAC.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_bool(nombre, predeterminado=False):
    valor = os.environ.get(nombre)
    if valor is None:
        return predeterminado
    return valor.strip().lower() in {"1", "true", "yes", "si", "sí"}


def _secret_key():
    directa = os.environ.get("DJANGO_SECRET_KEY", "").strip()
    if directa:
        return directa
    archivo = os.environ.get("DJANGO_SECRET_KEY_FILE", "").strip()
    if archivo:
        desde_archivo = Path(archivo).read_text(encoding="utf-8").strip()
        if desde_archivo:
            return desde_archivo
    return "dev-solo-local-cambiar-en-produccion"


def _secret_value(nombre, archivo_nombre):
    directa = os.environ.get(nombre, "").strip()
    if directa:
        return directa
    archivo = os.environ.get(archivo_nombre, "").strip()
    if archivo:
        try:
            return Path(archivo).read_text(encoding="utf-8").strip()
        except OSError:
            return ""
    return ""

# En producción: definir DJANGO_SECRET_KEY y DJANGO_DEBUG=0 como variables de entorno.
SECRET_KEY = _secret_key()
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "comunicaciones",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "comunicaciones.middleware.CuentaWindowsMiddleware",
    "comunicaciones.middleware.AccesoLibreMiddleware",
    "comunicaciones.middleware.VisitanteMiddleware",
    "comunicaciones.middleware.IdentidadMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "portal_gfac.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "comunicaciones.contexto.portal",
            ],
        },
    },
]

WSGI_APPLICATION = "portal_gfac.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-pe"
TIME_ZONE = "America/Lima"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = Path(os.environ.get("DJANGO_STATIC_ROOT", str(BASE_DIR / "staticfiles")))
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Cómo se identifica a las personas:
#   login    -> formulario de acceso; usa AD con código C/E cuando AD_ENABLED=true.
#   libre    -> todos entran directo; el portal pide el nombre una vez por navegador.
#   windows  -> la cuenta de Windows llega sola desde el servidor (IIS con «Autenticación de Windows»).
#               Si la cuenta no llega (por ejemplo con runserver en tu PC), se comporta como «libre».
PORTAL_ACCESO = os.environ.get("PORTAL_ACCESO", "login")
PORTAL_ACCESO_LIBRE = PORTAL_ACCESO != "login"
# Variable donde el servidor deja la cuenta. IIS la deja en REMOTE_USER (no la puede inventar el navegador).
PORTAL_VARIABLE_CUENTA = os.environ.get("PORTAL_VARIABLE_CUENTA", "REMOTE_USER")
# ---- Identificación por IP fija de cada laptop ----
# Si el portal queda detrás de un proxy o balanceador, la IP real llega en X-Forwarded-For: activar con 1.
PORTAL_IP_DESDE_PROXY = os.environ.get("PORTAL_IP_DESDE_PROXY", "0") == "1"
# Códigos corporativos autorizados para administrar. Con AD reciben is_staff e
# is_superuser después de validar siempre su contraseña de Windows; nunca se les
# crea una contraseña local.
PORTAL_ADMIN_CODIGOS = [c.strip().upper() for c in os.environ.get("PORTAL_ADMIN_CODIGOS", "").split(",") if c.strip()]
# Desde la misma máquina donde corre el portal siempre se puede administrar (para la primera configuración).
PORTAL_IPS_LOCALES = ["127.0.0.1", "::1"]
# Dominio para armar el correo de cada persona a partir de su código: C28134 -> C28134@claro.com.pe
PORTAL_DOMINIO_CORREO = os.environ.get("PORTAL_DOMINIO_CORREO", "claro.com.pe")

# Cuentas que entran como administradoras de la matriz y del portal, separadas por coma (p. ej. alopez,ctapia)
PORTAL_ADMINS = [c.strip().lower() for c in os.environ.get("PORTAL_ADMINS", "").split(",") if c.strip()]

# Active Directory corporativo. El backend usa bind NTLM y guarda solamente el
# perfil; la contrasena de Windows nunca se persiste. ``plano`` conserva la
# compatibilidad con el portal 4DX (LDAP 389). StartTLS y LDAPS quedan
# disponibles cuando Infraestructura entregue certificados vigentes.
AD_ENABLED = _env_bool("AD_ENABLED", False)
AD_HOST = os.environ.get("AD_HOST", "claro.pe").strip()
AD_NETBIOS_DOMAIN = os.environ.get("AD_NETBIOS_DOMAIN", "CLARO").strip()
AD_BASE_DN = os.environ.get("AD_BASE_DN", "dc=claro,dc=pe").strip()
_AD_MODE_RAW = os.environ.get("AD_MODE", "plano").strip().lower()
_AD_MODE_ALIASES = {"plano": "plano", "plain": "plano", "ldap": "plano", "starttls": "starttls", "ldaps": "ldaps"}
if _AD_MODE_RAW not in _AD_MODE_ALIASES:
    raise ValueError("AD_MODE debe ser plano, starttls o ldaps.")
AD_MODE = _AD_MODE_ALIASES[_AD_MODE_RAW]
AD_PORT = int(os.environ.get("AD_PORT", "636" if AD_MODE == "ldaps" else "389"))
AD_CA_CERT_FILE = os.environ.get("AD_CA_CERT_FILE", "").strip()
AD_CONNECT_TIMEOUT = int(os.environ.get("AD_CONNECT_TIMEOUT", "5"))
AD_RECEIVE_TIMEOUT = int(os.environ.get("AD_RECEIVE_TIMEOUT", "10"))
AD_USERNAME_REGEX = os.environ.get("AD_USERNAME_REGEX", r"^[CE][0-9]{5}$").strip()
AD_ALLOWED_EMAIL_DOMAINS = {
    d.strip().lower()
    for d in os.environ.get("AD_ALLOWED_EMAIL_DOMAINS", "claro.com.pe").split(",")
    if d.strip()
}
AD_DEFAULT_ROLE = os.environ.get("AD_DEFAULT_ROLE", "Consulta").strip()
AD_SYNC_PROFILE = _env_bool("AD_SYNC_PROFILE", True)
AD_RATE_LIMIT_ATTEMPTS = max(1, int(os.environ.get("AD_RATE_LIMIT_ATTEMPTS", "5")))
AD_RATE_LIMIT_WINDOW_SECONDS = max(1, int(os.environ.get("AD_RATE_LIMIT_WINDOW_SECONDS", "300")))

# Sugerencias de WhatsApp mediante el flujo corporativo de Power Automate/AI
# Builder usado por 4DX. La URL firmada permanece únicamente en el servidor.
AI_ASSISTANT_ENABLED = _env_bool("AI_ASSISTANT_ENABLED", False)
POWER_AUTOMATE_URL = _secret_value("POWER_AUTOMATE_URL", "POWER_AUTOMATE_URL_FILE")
AI_REQUEST_TIMEOUT = int(os.environ.get("AI_REQUEST_TIMEOUT", "90"))
AI_MAX_INPUT_LENGTH = int(os.environ.get("AI_MAX_INPUT_LENGTH", "1000"))
AI_MAX_CONTEXT_LENGTH = int(os.environ.get("AI_MAX_CONTEXT_LENGTH", "12000"))
AI_MAX_RESPONSE_LENGTH = int(os.environ.get("AI_MAX_RESPONSE_LENGTH", "4000"))
AI_RATE_LIMIT_REQUESTS = int(os.environ.get("AI_RATE_LIMIT_REQUESTS", "10"))
AI_RATE_LIMIT_WINDOW = int(os.environ.get("AI_RATE_LIMIT_WINDOW", "300"))
AI_MAX_CONCURRENT_REQUESTS = int(os.environ.get("AI_MAX_CONCURRENT_REQUESTS", "2"))
AI_DUPLICATE_CACHE_SECONDS = int(os.environ.get("AI_DUPLICATE_CACHE_SECONDS", "15"))
AI_ASSISTANT_ALLOWED_GROUPS = {
    value.strip()
    for value in os.environ.get("AI_ASSISTANT_ALLOWED_GROUPS", "").split(",")
    if value.strip()
}

AUTHENTICATION_BACKENDS = (
    [
        "comunicaciones.autenticacion.ActiveDirectoryBackend",
        "comunicaciones.autenticacion.SuperuserModelBackend",
    ]
    if AD_ENABLED
    else ["django.contrib.auth.backends.ModelBackend"]
)

LOGIN_URL = "login"
# Sin «Recordarme», la sesión se cierra al cerrar el navegador; con «Recordarme» dura 14 días.
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = _env_bool("DJANGO_SECURE_COOKIES", False)
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
SECURE_SSL_REDIRECT = _env_bool("DJANGO_SECURE_SSL_REDIRECT", False)
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_SECURE_HSTS_SECONDS", "0"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = _env_bool("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", False)
SECURE_HSTS_PRELOAD = _env_bool("DJANGO_SECURE_HSTS_PRELOAD", False)
if _env_bool("DJANGO_TRUST_X_FORWARDED_PROTO", False):
    # Solo activar cuando un proxy confiable (por ejemplo IIS) sobrescribe esta cabecera.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
LOGIN_REDIRECT_URL = "comunicaciones:comunicar"
LOGOUT_REDIRECT_URL = "login"

# Flyer: tamaño máximo en MB
FLYER_MAX_MB = 10

# ------------------------------------------------------------------
# Envíos
# ------------------------------------------------------------------
# Correo: en desarrollo los correos se imprimen en la consola.
# En producción, configurar SMTP de Office 365 (o Microsoft Graph).
EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend"
)
EMAIL_HOST = os.environ.get("EMAIL_HOST", "smtp.office365.com")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_USE_TLS = True
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
DEFAULT_FROM_EMAIL = os.environ.get(
    "DEFAULT_FROM_EMAIL", "comunicaciones.gfac@ejemplo.com"
)

# Listas de distribución de la gerencia, separadas por coma.
LISTAS_DISTRIBUCION = [
    c.strip()
    for c in os.environ.get(
        "GFAC_LISTAS_DISTRIBUCION", "lista.facturacion@ejemplo.com"
    ).split(",")
    if c.strip()
]

# Landing de SharePoint.
#   carpeta  -> copia el flyer a la carpeta de la biblioteca sincronizada con OneDrive
#               y OneDrive lo sube solo a SharePoint (no necesita permisos de TI).
#   graph    -> publicación directa por Microsoft Graph (cuando TI apruebe la app).
#   simulado -> no publica nada; solo lo registra (para pruebas).
# SHAREPOINT_CARPETA es la ruta que aparece en el Explorador de Windows después de
# pulsar «Sincronizar» en la biblioteca, por ejemplo:
#   C:\Users\aless\Claro\Gestión de Calidad Gerencia Facturación - Comunicaciones GFAC
#   manual   -> (por defecto) el portal prepara el archivo con su nombre ordenado y
#               quien lanza lo sube a la carpeta de SharePoint y pulsa «Ya lo subí».
SHAREPOINT_CARPETA = os.environ.get("SHAREPOINT_CARPETA", r"")
SHAREPOINT_MODO = os.environ.get("SHAREPOINT_MODO", "carpeta" if SHAREPOINT_CARPETA else "manual")
# Carpeta del SGC donde se guarda la divulgación (7.4 Comunicación)
SHAREPOINT_CARPETA_URL = os.environ.get(
    "SHAREPOINT_CARPETA_URL",
    "https://amovperu.sharepoint.com/sites/GestindeCalidadyOperacionesComerciales-Facturacin/"
    "Sistema%20de%20Gestin%20de%20Calidad%20Facturacin/Forms/AllItems.aspx?id=%2Fsites%2F"
    "GestindeCalidadyOperacionesComerciales%2DFacturacin%2FSistema%20de%20Gestin%20de%20Calidad"
    "%20Facturacin%2FSoporte%2F7%2E4%20Comunicaci%C3%B3n%2FDivulgaci%C3%B3n%20del%20Portal%20de%20Comunicaciones",
)
SHAREPOINT_SITE_URL = os.environ.get("SHAREPOINT_SITE_URL", "")

# Correo corporativo: el mensaje se entrega a sendmail mediante una conexion SSH
# con identidad de host fijada previamente. Se mantiene deshabilitado hasta que
# Infraestructura prepare el secreto y known_hosts en el servidor Windows.
CORREO_ENABLED = os.environ.get("CORREO_ENABLED", "0").strip().lower() in {"1", "true", "yes", "si", "sí"}
CORREO_SSH_HOST = os.environ.get("CORREO_SSH_HOST", "").strip()
CORREO_SSH_PORT = int(os.environ.get("CORREO_SSH_PORT", "22"))
CORREO_SSH_USER = os.environ.get("CORREO_SSH_USER", "").strip()
CORREO_SSH_PASSWORD_FILE = os.environ.get(
    "CORREO_SSH_PASSWORD_FILE", str(BASE_DIR / "secrets" / "correo_ssh_password.txt")
)
CORREO_SSH_TIMEOUT = int(os.environ.get("CORREO_SSH_TIMEOUT", "10"))
CORREO_SSH_KNOWN_HOSTS = os.environ.get(
    "CORREO_SSH_KNOWN_HOSTS", str(BASE_DIR / "secrets" / "correo_known_hosts")
)
CORREO_REMITENTE_NOMBRE = os.environ.get(
    "CORREO_REMITENTE_NOMBRE", "Portal de Comunicaciones GFAC"
).strip()
CORREO_REMITENTE_EMAIL = os.environ.get("CORREO_REMITENTE_EMAIL", "").strip()
PORTAL_PUBLIC_URL = os.environ.get("PORTAL_PUBLIC_URL", "").strip()

# Un archivo protegido por grupo. En Windows se usa la carpeta del portal publicado.
TEAMS_CONFIG_DIR = os.environ.get("TEAMS_CONFIG_DIR") or (
    Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "PortalComunicacionesGFAC" / "secrets"
    if os.name == "nt" else BASE_DIR / "secrets"
)

# Respaldo de la cabecera de la matriz si todavía no se importó el Excel oficial
MATRIZ_CODIGO = "GFAC-MAT-003"
MATRIZ_VERSION = "Versión 2.0 · 19/08/2026"
MATRIZ_PROCESO = "Facturación a Clientes"

# Colores sugeridos para flyers y piezas de difusión
PALETA_DIFUSION = [
    ("Rojo Claro", "#D52C21"),
    ("Azul", "#109ADA"),
    ("Amarillo", "#FECA00"),
    ("Rosado", "#FF67B9"),
    ("Negro", "#000000"),
    ("Blanco", "#FFFFFF"),
]
