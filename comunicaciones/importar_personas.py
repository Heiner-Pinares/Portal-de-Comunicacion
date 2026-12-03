"""
Importa la lista de personas de la gerencia desde el Excel de puestos (p. ej. «Puestos Claro_Diciembre 2026.xlsx»).

Columnas que se leen (por nombre, en cualquier orden):
    CC                   código de colaborador  -> identifica a la persona y su cuenta
    Nombre
    Unidad Organizativa  -> área
    Posición             -> cargo
    Correo (opcional)    -> si no viene, se arma con el código: C28134@claro.com.pe
    IP (opcional)        -> IP fija de su laptop, para saber quién abre cada comunicado

Jefaturas: las posiciones que empiezan con «Gerente» o «Jefe» reciben lo marcado «Solo jefaturas».
Administradoras: los códigos de PORTAL_ADMIN_CODIGOS (settings) pueden entrar a la administración desde su IP.
Quien estaba en la lista y ya no aparece en el Excel queda inactiva (no se borra, para no perder el histórico).
"""
import re
import unicodedata
from pathlib import Path

from django.conf import settings
from django.db import transaction
from openpyxl import load_workbook

from .models import Area, Destinatario
from .usuarios import asignar_jefaturas, crear_o_actualizar_usuario

MINUSCULAS = {"de", "del", "la", "las", "los", "y", "e", "da", "do", "van", "von"}

# Unidad organizativa -> nombre corto que se muestra en tablas y tarjetas
NOMBRE_CORTO = {
    "facturacion a clientes": "Facturación",
    "soporte operativo post facturacion": "Soporte Post Facturación",
    "control y mejoras de facturacion": "Control y Mejoras",
}


def _norm(texto):
    texto = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", texto).strip().lower()


def nombre_propio(texto):
    """«CHRISTHIAN DE PAUL TAPIA» -> «Christhian de Paul Tapia»."""
    palabras = str(texto or "").split()
    return " ".join(
        p.lower() if i and p.lower() in MINUSCULAS else p[:1].upper() + p[1:].lower()
        for i, p in enumerate(palabras)
    )


def es_jefatura(posicion):
    return _norm(posicion).startswith(("gerente", "jefe"))


@transaction.atomic
def importar_personas(ruta, desactivar_ausentes=True):
    wb = load_workbook(Path(ruta), data_only=True, read_only=True)
    ws = wb.worksheets[0]
    filas = ws.iter_rows(values_only=True)

    encabezado = None
    for fila in filas:
        normal = [_norm(v) for v in fila]
        if "cc" in normal and "nombre" in normal:
            encabezado = normal
            break
    if not encabezado:
        raise ValueError("No encontré las columnas «CC» y «Nombre» en la primera hoja del Excel.")

    def col(*nombres):
        for n in nombres:
            if n in encabezado:
                return encabezado.index(n)
        return None

    i_cc, i_nombre = col("cc"), col("nombre")
    i_area, i_cargo = col("unidad organizativa", "area"), col("posicion", "cargo", "puesto")
    i_correo = col("correo", "correo electronico", "email")
    i_ip = col("ip", "direccion ip", "ip laptop")

    resultado = {"nuevos": 0, "actualizados": 0, "desactivados": 0, "jefaturas": [], "sin_area": 0, "administradoras": [],
                 "cuentas_nuevas": 0}
    vistos = set()
    for fila in filas:
        codigo = str(fila[i_cc] or "").strip().upper()
        nombre = nombre_propio(fila[i_nombre])
        if not codigo or not nombre:
            continue
        vistos.add(codigo)
        unidad = " ".join(str(fila[i_area] or "").split()) if i_area is not None else ""
        cargo = " ".join(str(fila[i_cargo] or "").split()) if i_cargo is not None else ""
        correo = str(fila[i_correo] or "").strip() if i_correo is not None else ""
        correo = correo or f"{codigo}@{settings.PORTAL_DOMINIO_CORREO}"
        ip = str(fila[i_ip] or "").strip() if i_ip is not None else ""

        if unidad:
            area, _ = Area.objects.get_or_create(nombre=unidad, defaults={"nombre_corto": NOMBRE_CORTO.get(_norm(unidad), unidad)})
        else:
            area, _ = Area.objects.get_or_create(nombre="Gerencia de Facturación a Clientes", defaults={"nombre_corto": "Gerencia"})
            resultado["sin_area"] += 1

        datos = {"nombre": nombre, "cargo": cargo, "area": area, "es_jefatura": es_jefatura(cargo), "activo": True,
                 "correo": correo, "administra_portal": codigo in settings.PORTAL_ADMIN_CODIGOS}
        if ip:  # sin columna IP no se toca la que ya se registró en la administración
            Destinatario.objects.filter(ip=ip).exclude(codigo=codigo).update(ip=None)
            datos["ip"] = ip
        persona, creada = Destinatario.objects.update_or_create(codigo=codigo, defaults=datos)
        resultado["nuevos" if creada else "actualizados"] += 1
        _, cuenta_nueva = crear_o_actualizar_usuario(persona)
        resultado["cuentas_nuevas"] += int(cuenta_nueva)
        if persona.es_jefatura:
            resultado["jefaturas"].append(f"{persona.nombre} ({persona.cargo})")
        if persona.administra_portal:
            resultado["administradoras"].append(f"{persona.nombre} (IP: {persona.ip or 'sin registrar'})")

    if desactivar_ausentes and vistos:
        ausentes = Destinatario.objects.filter(activo=True).exclude(codigo__in=vistos)
        resultado["desactivados"] = ausentes.count()
        for persona in ausentes:  # su cuenta también queda inactiva
            persona.activo = False
            persona.save(update_fields=["activo"])
            if persona.usuario_id:
                persona.usuario.is_active = False
                persona.usuario.save(update_fields=["is_active"])
    asignar_jefaturas(Destinatario.objects.select_related("area"))
    resultado["total"] = len(vistos)
    return resultado
