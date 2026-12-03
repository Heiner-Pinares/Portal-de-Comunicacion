"""
Configuración del Portal de Comunicaciones GFAC.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# En producción: definir DJANGO_SECRET_KEY y DJANGO_DEBUG=0 como variables de entorno.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-solo-local-cambiar-en-produccion")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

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
STATIC_ROOT = BASE_DIR / "staticfiles"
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
#   login    -> pantalla «Inicia sesión»: usuario nombre.apellido y contraseña su código C (por defecto).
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
# Solo para el modo «libre»: códigos de colaborador que administran desde la IP registrada en su ficha.
# Con inicio de sesión (modo por defecto) administra únicamente el perfil aparte de Superusuario.
PORTAL_ADMIN_CODIGOS = [c.strip().upper() for c in os.environ.get("PORTAL_ADMIN_CODIGOS", "").split(",") if c.strip()]
# Desde la misma máquina donde corre el portal siempre se puede administrar (para la primera configuración).
PORTAL_IPS_LOCALES = ["127.0.0.1", "::1"]
# Dominio para armar el correo de cada persona a partir de su código: C28134 -> C28134@claro.com.pe
PORTAL_DOMINIO_CORREO = os.environ.get("PORTAL_DOMINIO_CORREO", "claro.com.pe")

# Cuentas que entran como administradoras de la matriz y del portal, separadas por coma (p. ej. alopez,ctapia)
PORTAL_ADMINS = [c.strip().lower() for c in os.environ.get("PORTAL_ADMINS", "").split(",") if c.strip()]

LOGIN_URL = "login"
# Sin «Recordarme», la sesión se cierra al cerrar el navegador; con «Recordarme» dura 14 días.
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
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
