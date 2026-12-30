"""
Carga la Matriz de Comunicación GFAC-MAT-003 y las plantillas de WhatsApp.

    python manage.py cargar_matriz           # matriz + plantillas
    python manage.py cargar_matriz --demo    # además: personas y comunicados de ejemplo

Si en la carpeta del proyecto está el Excel oficial (GFAC-MAT-*.xlsx), se importa al final
y sus textos reemplazan a los de esta lista. Se puede volver a ejecutar sin duplicar datos.
"""
import json
import random
import uuid
from datetime import timedelta
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from comunicaciones.importar import importar_matriz
from comunicaciones.importar_personas import importar_personas
from comunicaciones.management.commands.importar_matriz import buscar_excel
from comunicaciones.management.commands.importar_personas import buscar_puestos
from comunicaciones.models import (Area, Audiencia, Comunicacion, Destinatario, Envio, Medio, PlantillaWhatsApp,
                                   Recepcion, TipoComunicacion as T, Visualizacion)

MEDIOS = [
    (Medio.LANDING, "Landing page (SharePoint)", "Landing", "Se publica como noticia en el muro de la landing de Facturación.", True),
    (Medio.CORREO, "Correo electrónico", "Correo", "Se envía automáticamente a las listas de la gerencia con el flyer.", True),
    (Medio.WHATSAPP, "WhatsApp corporativo", "WhatsApp", "Al lanzar, el mensaje queda listo para copiarlo con el formato de WhatsApp.", False),
    (Medio.TEAMS, "Microsoft Teams", "Teams", "Publica una tarjeta en el canal o chat asignado al grupo.", True),
]

L, C, W = Medio.LANDING, Medio.CORREO, Medio.WHATSAPP
G, J, I = Audiencia.GERENCIA, Audiencia.JEFATURAS, Audiencia.INDIVIDUAL
ISO = "ISO 9001:2015"
JEF = "Gerente / Jefaturas de Facturación, Soporte Post Facturación y Control y Mejoras"

# categoria, tema, botón, norma, quién, cuándo, a quién, audiencia, medios
MATRIZ = [
    (T.ORGANIZACION, "Misión, visión y planeamiento estratégico", "Misión, visión y planeamiento", "",
     "Gerente de Facturación / Responsable del SGC", "Cuando se actualice la planeación estratégica", "Todo el personal involucrado", G, [L, C]),
    (T.ORGANIZACION, "Cambios en regulaciones legales", "Cambios en regulaciones", ISO, "Área Legal y Regulatoria",
     "Cuando haya nuevas normativas legales, tributarias o regulatorias",
     "Gerente / Jefaturas de Facturación, Soporte Post Facturación y Control y Mejoras", J, [C]),
    (T.ORGANIZACION, "Cambios en la organización", "Cambios en la organización", "", JEF,
     "Cuando haya cambios en la organización", "Personal involucrado", G, [C, W]),
    (T.ORGANIZACION, "Cortes y mantenimiento de sistemas", "Cortes y mantenimiento de sistemas", "", "Dirección de Tecnología",
     "Mantenimientos o cortes programados y no programados", "Todo el personal involucrado y proveedor externo", G, [C]),
    (T.SGC, "Política de calidad", "Política de calidad", ISO, "Gerente de Facturación / Responsable del SGC",
     "Anual o cuando se actualice la política", "Todo el personal involucrado", G, [L, C, W]),
    (T.SGC, "Objetivos de calidad y OKR", "Objetivos de calidad y OKR", ISO, JEF,
     "Anual o cuando haya nuevos objetivos", "Todo el personal involucrado", G, [L, C]),
    (T.SGC, "Cambios en el SGC y en los procesos", "Cambios en el SGC y en los procesos", ISO, JEF,
     "Cuando se identifique un cambio que impacta en el SGC", "Todo el personal involucrado y proveedor externo", G, [L, C, W]),
    (T.SGC, "Difusión de documentos", "Difusión de documentos", ISO, "Responsable del SGC / Analista de Control y Mejoras",
     "Cuando haya documentos por difundir", "Personal involucrado", G, [L, C, W]),
    (T.SGC, "Informes de gestión", "Informes de gestión", ISO, JEF, "Mensual o al evaluar indicadores",
     "Todo el personal involucrado", G, [L, C]),
    (T.SGC, "Matriz de riesgos y oportunidades", "Riesgos y oportunidades", ISO, JEF,
     "Al identificar y planificar riesgos y oportunidades", "Personal involucrado", G, [L, C, W]),
    (T.SGC, "Documentación actualizada en repositorio", "Documentación en repositorio", ISO, "Responsable del SGC",
     "Cuando se actualice la documentación", "Personal involucrado", G, [L, C]),
    (T.SGC, "Despliegue operativo", "Despliegue operativo", ISO,
     "Jefaturas de Facturación, Soporte Post Facturación y Control y Mejoras", "Cuando se actualice la documentación",
     "Personal involucrado", G, [L, C, W]),
    (T.SGC, "Planificación y resultados de auditorías", "Auditorías del SGC", ISO,
     "Gerente / Jefe de Control y Mejoras / Responsable del SGC", "Al planificar y al finalizar la auditoría",
     "Personal involucrado", G, [L, C, W]),
    (T.SGC, "No conformidades y fallas", "No conformidades y fallas", ISO,
     "Control y Mejoras / Responsable del SGC / quien la detecta", "Cuando se identifique una no conformidad o falla",
     "Personal involucrado", G, [C, W]),
    (T.SGC, "Revisión por la Dirección", "Revisión por la Dirección", ISO, "Gerente de Facturación / Responsable del SGC",
     "Por cada comité de Revisión por la Dirección", "Director de Operaciones Comerciales y personal involucrado", G, [L, C]),
    (T.SGC, "Acuerdos dentro del SGC", "Acuerdos del SGC", "", "Jefe de Control y Mejoras / Responsable del SGC",
     "Por cada Comité de Gestión de Calidad", "Personal involucrado", G, [C]),
    (T.SGC, "Medición de satisfacción del cliente", "Satisfacción del cliente", ISO, "Jefe de Soporte Post Facturación",
     "Al tener resultados de la encuesta", "Gerencia de Facturación", G, [C]),
    (T.COLABORADORES, "Desempeño", "Desempeño", "", JEF, "Al finalizar la evaluación de desempeño",
     "Cada colaborador evaluado", I, []),
    (T.PROVEEDORES, "Planificación de ciclos de facturación", "Planificación de ciclos de facturación", "",
     "Jefe de Facturación / Jefe Soporte Post Facturación", "Cada inicio de mes, antes de facturar", "Proveedor externo", G, [L, C, W]),
    (T.PROVEEDORES, "Resultados de evaluación de proveedores", "Evaluación de proveedores", ISO,
     "Jefaturas de Facturación, Soporte Post Facturación y Control y Mejoras", "Después de evaluar a los proveedores",
     "Proveedor externo", G, [C]),
    (T.CLIENTES, "Oferta comercial", "Oferta comercial", ISO, "Procesos de Ventas", "Cuando se crea o actualiza una oferta",
     "Jefaturas de la Gerencia de Facturación", J, [L, C, W]),
    (T.CLIENTES, "Voz del cliente", "Voz del cliente", ISO, "Servicio al Cliente", "Cuando se escala o reporta la voz del cliente",
     "Gerencia de Facturación", G, [C]),
]

# Identificador fijo de cada fila (mismo orden que MATRIZ), usado al importar el Excel oficial
CLAVES = ["mision", "regulaciones", "organizacion", "cortes", "politica", "objetivos", "cambios_sgc", "difusion",
          "informes", "riesgos", "repositorio", "despliegue", "auditorias", "no_conformidades", "revision", "acuerdos",
          "satisfaccion", "desempeno", "ciclos", "proveedores", "oferta", "voz"]

AREAS = [
    ("Gerencia de Facturación a Clientes", "Gerencia"),
    ("Facturación a Clientes", "Facturación"),
    ("Soporte Operativo Post Facturación", "Soporte Post Facturación"),
    ("Control y Mejoras de Facturación", "Control y Mejoras"),
    ("Dirección de Tecnología", "Dirección de Tecnología"),
    ("Área Legal y Regulatoria", "Legal y Regulatoria"),
    ("Procesos de Ventas", "Ventas"),
    ("Servicio al Cliente", "Servicio al Cliente"),
]

# Nombres que usaban versiones anteriores del portal -> nombre oficial de la unidad organizativa
RENOMBRAR_AREAS = {
    "Jefatura de Facturación": "Facturación a Clientes",
    "Soporte Post Facturación": "Soporte Operativo Post Facturación",
    "Control y Mejoras": "Control y Mejoras de Facturación",
}

# Datos ficticios para probar el portal
PERSONAS = [
    ("Gerente de Facturación a Clientes", "Gerente de Facturación a Clientes", "Gerencia de Facturación a Clientes", True),
    ("Jefe de Facturación", "Jefe de Facturación", "Facturación a Clientes", True),
    ("Jefe de Soporte Post Facturación", "Jefe de Soporte Post Facturación", "Soporte Operativo Post Facturación", True),
    ("Jefe de Control y Mejoras", "Jefe de Control y Mejoras", "Control y Mejoras de Facturación", True),
] + [(f"Analista de Facturación {i}", "Analista de Facturación", "Facturación a Clientes", False) for i in range(1, 6)] + \
    [(f"Analista de Soporte {i}", "Analista de Soporte Post Facturación", "Soporte Operativo Post Facturación", False) for i in range(1, 4)] + \
    [(f"Analista de Control y Mejoras {i}", "Analista de Control y Mejoras", "Control y Mejoras de Facturación", False) for i in range(1, 3)]

DEMO = [
    # días atrás, tema, área, audiencia, título, mensaje, medios, urgente, whatsapp pendiente
    (1, "Cortes y mantenimiento de sistemas", "Dirección de Tecnología", G, "Mantenimiento programado del SGA",
     "El sábado de 22:00 a 02:00 el SGA no estará disponible por mantenimiento. Cierren sus transacciones antes de las 21:30.",
     [C], True, False),
    (3, "Difusión de documentos", "Control y Mejoras de Facturación", G,
     "Nueva versión del Procedimiento de Gestión del Cambio (SGC-GFAC-PRO-003)",
     "Se publicó la versión 4 del procedimiento. Los cambios aplican desde el lunes y la versión anterior queda obsoleta.",
     [L, C, W], False, False),
    (6, "Cambios en el SGC y en los procesos", "Facturación a Clientes", G,
     "Cambio en la validación previa al ciclo de facturación",
     "Desde el próximo ciclo la validación previa incluye la revisión de tramas observadas. Afecta a los analistas de emisión.",
     [L, C, W], False, True),
    (9, "Cambios en regulaciones legales", "Área Legal y Regulatoria", J,
     "Nueva disposición regulatoria que impacta la facturación",
     "Se publicó una disposición que modifica los plazos de emisión de comprobantes. Revisen el impacto con sus equipos.",
     [L, C], False, False),
    (13, "Acuerdos dentro del SGC", "Control y Mejoras de Facturación", J, "Acuerdos del Comité de Gestión de Calidad",
     "Compartimos los acuerdos del último comité, con responsables y fechas de cumplimiento.", [L, C], False, False),
    (18, "Cambios en la organización", "Gerencia de Facturación a Clientes", G, "Bienvenida a los nuevos integrantes del equipo",
     "Damos la bienvenida a las personas que se suman este mes a la gerencia.", [C, W], False, False),
]


class Command(BaseCommand):
    help = "Carga la Matriz de Comunicación GFAC-MAT-003, las plantillas de WhatsApp y, con --demo, datos de ejemplo."

    def add_arguments(self, parser):
        parser.add_argument("--demo", action="store_true", help="Crea personas y comunicados de ejemplo")
        parser.add_argument("--sin-excel", action="store_true", help="No importa el Excel oficial aunque esté en la carpeta")

    @transaction.atomic
    def handle(self, *args, **opts):
        medios = {}
        for i, (cod, nom, corto, desc, auto) in enumerate(MEDIOS):
            medios[cod], _ = Medio.objects.update_or_create(
                codigo=cod, defaults=dict(nombre=nom, nombre_corto=corto, descripcion=desc, automatico=auto, orden=i))

        for i, (cat, tema, corto, norma, quien, cuando, a_quien, aud, lista) in enumerate(MATRIZ):
            tipo, _ = T.objects.update_or_create(tema=tema, defaults=dict(
                clave=CLAVES[i], categoria=cat, nombre_corto=corto, norma=norma, quien_comunica=quien,
                cuando=cuando, a_quien=a_quien, audiencia_sugerida=aud, orden=i))
            tipo.medios.set([medios[c] for c in lista])

        for antiguo, nuevo in RENOMBRAR_AREAS.items():
            if Area.objects.filter(nombre=antiguo).exists() and not Area.objects.filter(nombre=nuevo).exists():
                Area.objects.filter(nombre=antiguo).update(nombre=nuevo)
        for nom, corto in AREAS:
            Area.objects.update_or_create(nombre=nom, defaults=dict(nombre_corto=corto))

        ruta = Path(__file__).resolve().parents[2] / "datos" / "plantillas_whatsapp.json"
        plantillas = json.loads(ruta.read_text(encoding="utf-8"))
        for i, p in enumerate(plantillas):
            PlantillaWhatsApp.objects.update_or_create(
                tipo=T.objects.get(tema=p["tema"]), nombre=p["nombre"], defaults=dict(texto=p["texto"], orden=i))

        self.stdout.write(self.style.SUCCESS(
            f"Matriz base cargada: {len(MATRIZ)} temas, {len(plantillas)} plantillas de WhatsApp, {len(AREAS)} áreas."))

        excel = None if opts["sin_excel"] else buscar_excel()
        if excel:
            r = importar_matriz(excel)
            self.stdout.write(self.style.SUCCESS(
                f"Excel oficial importado ({excel.name}): versión {r['datos'].version}, {r['actualizados']} temas."))
        puestos = None if opts["sin_excel"] else buscar_puestos()
        if puestos:
            r = importar_personas(puestos)
            self.stdout.write(self.style.SUCCESS(
                f"Personas importadas ({puestos.name}): {r['total']}, de ellas {len(r['jefaturas'])} jefaturas."))
        if opts["demo"]:
            self._demo(medios)

    def _demo(self, medios):
        for i, (nombre, cargo, area, jef) in enumerate(PERSONAS):
            Destinatario.objects.update_or_create(
                correo=f"persona{i + 1:02d}@ejemplo.com",
                defaults=dict(nombre=nombre, cargo=cargo, area=Area.objects.get(nombre=area), es_jefatura=jef))

        azar = random.Random(7)
        ahora = timezone.localtime()
        for dias, tema, area, aud, titulo, mensaje, lista, urgente, wa_pend in DEMO:
            if Comunicacion.objects.filter(titulo=titulo).exists():
                continue
            c = Comunicacion.objects.create(
                tipo=T.objects.get(tema=tema), area=Area.objects.get(nombre=area), audiencia=aud, titulo=titulo,
                mensaje=mensaje, urgente=urgente, lanzado_por_nombre="Equipo de Control y Mejoras")
            fecha = (ahora - timedelta(days=dias)).replace(hour=10, minute=15)
            Comunicacion.objects.filter(pk=c.pk).update(fecha=fecha)
            for cod in lista:
                pend = cod == W and wa_pend
                Envio.objects.create(comunicacion=c, medio=medios[cod], estado=Envio.PENDIENTE if pend else Envio.ENVIADO,
                                     fecha_envio=None if pend else fecha, detalle="Dato de ejemplo")
            personas = Destinatario.objects.filter(activo=True)
            if aud == J:
                personas = personas.filter(es_jefatura=True)
            por = "Correo" if C in lista else "Landing"
            for p in personas:
                visto = fecha + timedelta(hours=azar.randint(1, 40)) if azar.random() < 0.75 else None
                Recepcion.objects.create(comunicacion=c, destinatario=p, recibio_por=por, recibido=True, visto_en=visto)
                if visto:
                    origen = azar.choice([Visualizacion.CORREO, Visualizacion.PORTAL, Visualizacion.WHATSAPP])
                    Visualizacion.objects.create(
                        comunicacion=c, visitante=str(uuid.UUID(int=azar.getrandbits(128))), nombre=p.nombre,
                        destinatario=p, origen=origen, veces=azar.randint(1, 3))
                    Visualizacion.objects.filter(comunicacion=c, destinatario=p).update(primera=visto, ultima=visto)
        self.stdout.write(self.style.SUCCESS("Datos de ejemplo listos."))
