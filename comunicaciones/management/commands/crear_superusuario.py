"""
Crea (o actualiza) el perfil aparte de Superusuario, que no corresponde a ninguna persona de la lista.

    python manage.py crear_superusuario
    python manage.py crear_superusuario --usuario superusuario.gfac

Pide la contraseña dos veces. El Superusuario ve la pestaña «Usuarios» y puede subir la matriz anual.
"""
import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Crea o actualiza el perfil de Superusuario del portal."

    def add_arguments(self, parser):
        parser.add_argument("--usuario", default="superusuario", help="Usuario de acceso (por defecto: superusuario)")
        parser.add_argument("--password", help="Solo para pruebas automáticas; si se omite, se pide en pantalla")

    def handle(self, *args, **opts):
        usuario = opts["usuario"].strip().lower()
        clave = opts["password"]
        if not clave:
            clave = getpass.getpass("Contraseña del superusuario: ")
            if clave != getpass.getpass("Repite la contraseña: "):
                raise CommandError("Las contraseñas no coinciden.")
        User = get_user_model()
        user, creado = User.objects.get_or_create(username=usuario)
        try:
            validate_password(clave, user)
        except ValidationError as e:
            if creado:
                user.delete()
            raise CommandError(" ".join(e.messages))
        if hasattr(user, "destinatario"):
            raise CommandError("Ese usuario es de una persona de la lista. El superusuario debe ser un perfil aparte.")
        user.first_name, user.last_name = "Superusuario", ""
        user.is_superuser = user.is_staff = user.is_active = True
        user.set_password(clave)
        user.save()
        self.stdout.write(self.style.SUCCESS(
            f"Superusuario «{usuario}» {'creado' if creado else 'actualizado'}. Ya puede iniciar sesión."))
