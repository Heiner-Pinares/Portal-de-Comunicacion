"""Exportaciones a Excel: evidencia del requisito 7.4 de ISO 9001."""
from io import BytesIO

from django.conf import settings
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROJO = "D52C21"
GRIS = "F4F4F4"
BORDE = Border(bottom=Side(style="thin", color="DDDDDD"))


def _hoja(wb, titulo, subtitulo, encabezados, filas, anchos, envolver=(), nombre_hoja=None, nueva=False):
    ws = wb.create_sheet() if nueva else wb.active
    ws.title = (nombre_hoja or titulo)[:31]
    ws["A1"] = titulo
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"{subtitulo} · Generado el {timezone.localtime():%d/%m/%Y %H:%M}"
    ws["A2"].font = Font(italic=True, color="666666")
    fila_enc = 4
    for col, texto in enumerate(encabezados, start=1):
        celda = ws.cell(row=fila_enc, column=col, value=texto)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor=ROJO)
        celda.alignment = Alignment(vertical="center", wrap_text=True)
    ultima = fila_enc
    for ultima, valores in enumerate(filas, start=fila_enc + 1):
        for col, v in enumerate(valores, start=1):
            celda = ws.cell(row=ultima, column=col, value=v)
            celda.border = BORDE
            celda.alignment = Alignment(vertical="top", wrap_text=col in envolver)
            if ultima % 2 == 0:
                celda.fill = PatternFill("solid", fgColor=GRIS)
    for i, ancho in enumerate(anchos, start=1):
        ws.column_dimensions[get_column_letter(i)].width = ancho
    ws.freeze_panes = ws.cell(row=fila_enc + 1, column=1)
    if ultima > fila_enc:
        ws.auto_filter.ref = f"A{fila_enc}:{get_column_letter(len(encabezados))}{ultima}"
    return ws


def _bytes(wb):
    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()


def _fecha(dt):
    return timezone.localtime(dt).strftime("%d/%m/%Y %H:%M") if dt else ""


def libro_historico(comunicaciones):
    def estado_medio(c, codigo):
        for e in c.envios.all():
            if e.medio.codigo == codigo:
                if codigo == "TEAMS" and e.estado == "PENDIENTE":
                    return e.detalle
                return f"{e.get_estado_display()} {_fecha(e.fecha_envio)}".strip()
        return "No aplica"

    filas = [
        (c.pk, _fecha(c.fecha), c.tipo.get_categoria_display(), c.tipo.tema, c.audiencia_texto,
         c.titulo + (f" · {c.subtitulo}" if c.subtitulo else ""),
         c.mensaje, c.area.nombre, c.lanzado_por_nombre, estado_medio(c, "LANDING"), estado_medio(c, "CORREO"),
         estado_medio(c, "WHATSAPP"), estado_medio(c, "TEAMS"), c.personas, c.vieron_flyer if c.flyer else "Sin flyer")
        for c in comunicaciones
    ]
    wb = Workbook()
    _hoja(wb, "Histórico de comunicaciones", "Gerencia de Facturación a Clientes · requisito 7.4 ISO 9001",
          ["N.º", "Fecha y hora", "Categoría", "Tipo", "Para", "Título", "Mensaje", "Área que comunica", "Lanzó",
           "Landing", "Correo", "WhatsApp", "Teams", "Personas que lo vieron", "Abrieron el flyer"],
          filas, [6, 17, 22, 32, 16, 40, 60, 28, 22, 20, 20, 20, 36, 14, 14], envolver=(7, 13))
    return _bytes(wb)


def libro_detalle(c):
    subtitulo = f"{c.titulo} · {c.tipo.tema} · lanzada el {_fecha(c.fecha)} por {c.lanzado_por_nombre}"
    vistas = [
        (v.nombre or "Sin nombre", v.get_origen_display(), v.veces,
         "No aplica" if not c.flyer else ("Sí" if v.abrio_flyer else "No"), _fecha(v.primera), _fecha(v.ultima))
        for v in c.visualizaciones.all()
    ]
    wb = Workbook()
    _hoja(wb, "Quién lo vio", subtitulo, ["Persona", "Llegó por", "Veces", "¿Abrió el flyer?", "Primera vez", "Última vez"],
          vistas, [32, 13, 9, 16, 17, 17], nombre_hoja="Vistas")
    recepciones = [
        (r.destinatario.codigo or "", r.destinatario.nombre, r.destinatario.cargo, r.destinatario.area.nombre,
         r.recibio_por, "Sí" if r.recibido else "No", "Lo vio" if r.visto_en else "Pendiente", _fecha(r.visto_en),
         r.recordatorios)
        for r in c.recepciones.select_related("destinatario__area")
    ]
    if recepciones:
        _hoja(wb, "Destinatarios del correo", subtitulo,
              ["CC", "Nombre", "Cargo", "Área", "Recibió por", "¿La recibió?", "¿Lo vio?", "Fecha y hora", "Recordatorios"],
              recepciones, [10, 34, 38, 30, 15, 13, 12, 17, 14], nombre_hoja="Destinatarios", nueva=True)
    return _bytes(wb)


def libro_matriz(tipos):
    filas = [
        (t.tema_oficial or t.tema, t.get_categoria_display(), t.norma or "", t.quien_comunica, t.cuando, t.a_quien,
         t.get_audiencia_sugerida_display(), ", ".join(m.nombre_corto for m in t.medios.all()) or "No va por el portal")
        for t in tipos
    ]
    wb = Workbook()
    _hoja(wb, "Matriz de comunicación", f"{settings.MATRIZ_CODIGO} · {settings.MATRIZ_VERSION}",
          ["Tema", "Categoría", "Norma", "¿Quién comunica?", "¿Cuándo?", "¿A quién?", "Audiencia", "Medios en el portal"],
          filas, [36, 26, 14, 42, 40, 40, 16, 26], envolver=(1, 4, 5, 6))
    return _bytes(wb)
