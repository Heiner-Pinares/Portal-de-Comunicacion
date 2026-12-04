"""Invalida claves locales de colaboradores antes de habilitar Active Directory."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from comunicaciones.models import Destinatario


class Command(BaseCommand):
    help = "Prepara las cuentas existentes para autenticarse exclusivamente con Active Directory."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.AD_ENABLED:
            raise CommandError("AD_ENABLED no está activo; no se modificaron cuentas.")
        User = get_user_model()
        personas = list(Destinatario.objects.select_related("usuario").exclude(usuario=None))
        for persona in personas:
            if not persona.codigo:
                raise CommandError(f"{persona.nombre} no tiene código corporativo.")
            conflicto = User.objects.filter(username__iexact=persona.codigo).exclude(pk=persona.usuario_id).first()
            if conflicto:
                raise CommandError(f"El código {persona.codigo} ya está asociado a otra cuenta.")

        grupo = Group.objects.get_or_create(name=settings.AD_DEFAULT_ROLE)[0] if settings.AD_DEFAULT_ROLE else None
        actualizadas = 0
        for persona in personas:
            user = persona.usuario
            user.username = persona.codigo.upper()
            user.is_active = persona.activo
            es_admin_ad = user.username in settings.PORTAL_ADMIN_CODIGOS
            user.is_staff = user.is_superuser = es_admin_ad
            if user.has_usable_password():
                user.set_unusable_password()
            user.save()
            if grupo:
                user.groups.add(grupo)
            actualizadas += 1
        self.stdout.write(self.style.SUCCESS(
            f"Autenticación AD preparada: {actualizadas} cuentas sin contraseña local; "
            "los códigos administradores recibieron sus permisos y los superusuarios de contingencia no fueron modificados."
        ))
