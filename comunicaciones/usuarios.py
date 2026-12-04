"""
Cuentas de acceso al portal a partir de la lista de personas.

    Con AD      código corporativo y contraseña de Windows; la contraseña no se guarda
    Sin AD      nombre.apellido y contraseña local (solo para desarrollo)
    Rol         Usuario para todas las personas. El Superusuario es un perfil aparte, sin persona
                (python manage.py crear_superusuario)
"""
import re
import unicodedata

from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils.crypto import get_random_string

PARTICULAS = {"de", "del", "la", "las", "los", "y", "da", "do", "van", "von", "san"}

PUESTOS = [
    ("practicante", "Practicante"), ("analista", "Analista"), ("especialista", "Especialista"),
    ("coordinador", "Coordinador"), ("coordinadora", "Coordinadora"), ("coord", "Coordinador"),
    ("supervisor", "Supervisor"), ("supervisora", "Supervisora"), ("jefe", "Jefe"), ("jefa", "Jefa"),
    ("gerente", "Gerente"), ("asistente", "Asistente"), ("director", "Director"), ("directora", "Directora"),
]


def sin_tildes(texto):
    texto = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return texto


def partes_del_nombre(nombre_completo):
    """
    Separa nombres y apellidos asumiendo dos apellidos al final (con sus partículas: «de la Cruz»).
    Devuelve (primer nombre, primer apellido, segundo apellido).
    """
    palabras = str(nombre_completo or "").split()
    if not palabras:
        return "", "", ""
    if len(palabras) == 1:
        return palabras[0], "", ""

    def tomar_apellido(fin):
        """Toma la última palabra antes de «fin» con las partículas que la preceden."""
        inicio = fin - 1
        while inicio - 1 > 0 and palabras[inicio - 1].lower() in PARTICULAS:
            inicio -= 1
        return inicio, " ".join(palabras[inicio:fin])

    if len(palabras) == 2:
        return palabras[0], palabras[1], ""
    inicio2, segundo = tomar_apellido(len(palabras))
    if inicio2 <= 1:
        return palabras[0], segundo, ""
    inicio1, primero = tomar_apellido(inicio2)
    if inicio1 < 1:
        return palabras[0], primero, segundo
    return palabras[0], primero, segundo


def _slug(texto):
    return re.sub(r"[^a-z]", "", sin_tildes(texto).lower())


def usuario_sugerido(nombre_completo, ocupados=(), propio=None):
    """alessandra.lopez; si ya existe, se agrega la inicial del segundo apellido: carlos.farfanc."""
    nombre, apellido1, apellido2 = partes_del_nombre(nombre_completo)
    base = f"{_slug(nombre)}.{_slug(apellido1)}".strip(".")
    User = get_user_model()
    candidatos = [base]
    if apellido2:
        candidatos.append(f"{base}{_slug(apellido2)[:1]}")
        candidatos.append(f"{base}{_slug(apellido2)}")
    for c in candidatos:
        en_uso = c in ocupados or User.objects.filter(username__iexact=c).exclude(pk=propio).exists()
        if not en_uso:
            return c
    n = 2
    while User.objects.filter(username__iexact=f"{base}{n}").exclude(pk=propio).exists() or f"{base}{n}" in ocupados:
        n += 1
    return f"{base}{n}"


def puesto_general(cargo):
    primera = _slug((cargo or "").split(" ")[0].rstrip("."))
    for clave, texto in PUESTOS:
        if primera == clave:
            return texto
    return (cargo or "").split(" ")[0].capitalize()


def crear_o_actualizar_usuario(persona):
    """
    Crea la cuenta de una persona si no tiene y mantiene sus datos al día.
    Con AD la contraseña local es inutilizable; sin AD solo se fija al crearla.
    """
    User = get_user_model()
    user = persona.usuario
    nombre, apellido1, apellido2 = partes_del_nombre(persona.nombre)
    if user is None:
        username = (persona.codigo or "").upper() if settings.AD_ENABLED else usuario_sugerido(persona.nombre)
        user = User(username=username)
        if settings.AD_ENABLED:
            user.set_unusable_password()
        else:
            user.set_password((persona.codigo or "").upper() or get_random_string(16))
        creado = True
    else:
        creado = False
        if settings.AD_ENABLED and persona.codigo:
            codigo = persona.codigo.upper()
            if not User.objects.filter(username__iexact=codigo).exclude(pk=user.pk).exists():
                user.username = codigo
            if user.has_usable_password():
                user.set_unusable_password()
    user.first_name = nombre[:150]
    user.last_name = " ".join(p for p in (apellido1, apellido2) if p)[:150]
    user.email = persona.correo or ""
    user.is_active = persona.activo
    es_admin_ad = bool(
        settings.AD_ENABLED
        and persona.codigo
        and persona.codigo.upper() in settings.PORTAL_ADMIN_CODIGOS
    )
    user.is_superuser = user.is_staff = es_admin_ad
    user.save()
    if persona.usuario_id != user.pk:
        persona.usuario = user
        persona.save(update_fields=["usuario"])
    return user, creado


def asignar_jefaturas(personas):
    """
    Si la persona no tiene jefatura asignada, toma la del jefe de su área; los jefes reportan al gerente.
    No cambia lo que ya se asignó a mano.
    """
    personas = list(personas)
    gerente = next((p for p in personas if p.activo and _slug(p.cargo).startswith("gerente")), None)
    jefes = {p.area_id: p for p in personas if p.activo and _slug(p.cargo).startswith("jefe")}
    for p in personas:
        if p.jefe_id:
            continue
        if p is gerente:
            continue
        if _slug(p.cargo).startswith("jefe"):
            jefe = gerente
        else:
            jefe = jefes.get(p.area_id) or gerente
        if jefe and jefe.pk != p.pk:
            p.jefe = jefe
            p.save(update_fields=["jefe"])
