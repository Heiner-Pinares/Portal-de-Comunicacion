"""Prueba interactiva de Active Directory sin mostrar ni persistir la contraseña."""
import getpass

from django.conf import settings
from django.contrib.auth import authenticate
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Prueba un inicio de sesión contra Active Directory y sincroniza su perfil."

    def add_arguments(self, parser):
        parser.add_argument("codigo", help="Código corporativo, por ejemplo C27826")

    def handle(self, *args, **options):
        if not settings.AD_ENABLED:
            raise CommandError("Configure AD_ENABLED=true antes de ejecutar esta prueba.")
        codigo = options["codigo"].strip().upper()
        password = getpass.getpass("Contraseña de Windows (no se mostrará): ")
        try:
            user = authenticate(username=codigo, password=password)
        finally:
            password = None
        if user is None:
            raise CommandError("Active Directory rechazó el acceso o no está disponible. Revise el log del servidor.")
        self.stdout.write(self.style.SUCCESS(
            f"Autenticación correcta para {codigo}. Perfil local sincronizado como {user.get_username()}."
        ))
