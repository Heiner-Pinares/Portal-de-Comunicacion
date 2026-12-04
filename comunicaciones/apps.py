from django.apps import AppConfig


class ComunicacionesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "comunicaciones"

    def ready(self):
        # Registra las comprobaciones de despliegue de Active Directory.
        from . import checks  # noqa: F401
