"""
Importa la Matriz de Comunicación oficial (GFAC-MAT-003) desde su Excel.

Lee la hoja «Matriz»: cabecera (código, versión, fecha, proceso), una fila por tema
(columnas B a I), la nota y la leyenda de los 9 medios. Cada tema se reconoce por
palabras clave, así que una nueva versión del Excel actualiza las mismas filas.

Medios de la matriz que usa el portal:
    1 WhatsApp Corporativo   -> WhatsApp
    4 Correo electrónico     -> Correo
    6 SharePoint / 8 Landing -> Landing page (SharePoint)
"""
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from django.core.files import File
from django.db import transaction
from django.utils.text import slugify
from openpyxl import load_workbook

from .models import Audiencia, DatosMatriz, Medio, TipoComunicacion as T

# Orden importa: «cambios_sgc» y «despliegue» mencionan «ofertas» y «política» en su texto.
CLAVES = [
    ("cambios_sgc", "sistema de gestion de calidad y en los procesos"),
    ("despliegue", "despliegue"),
    ("mision", "mision"),
    ("politica", "politica"),
    ("objetivos", "objetivos de calidad"),
    ("regulaciones", "regulaciones"),
    ("desempeno", "desempeno"),
    ("organizacion", "otras comunicaciones"),
    ("cortes", "cortes"),
    ("difusion", "difusion de documentos"),
    ("informes", "informes de gestion"),
    ("riesgos", "riesgos"),
    ("repositorio", "repositorio"),
    ("auditorias", "auditoria"),
    ("no_conformidades", "no conformidades"),
    ("revision", "revision por la direccion"),
    ("acuerdos", "acuerdos"),
    ("ciclos", "ciclos de facturacion"),
    ("proveedores", "evaluacion de proveedores"),
    ("satisfaccion", "satisfaccion"),
    ("oferta", "oferta comercial"),
    ("voz", "voz del cliente"),
]

CATEGORIAS = [("organizacion", T.ORGANIZACION), ("gestion de calidad", T.SGC), ("colaboradores", T.COLABORADORES),
              ("proveedores", T.PROVEEDORES), ("clientes", T.CLIENTES)]

PORTAL = {1: Medio.WHATSAPP, 4: Medio.CORREO, 6: Medio.LANDING, 8: Medio.LANDING}


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", texto).strip().lower()


def limpiar(texto):
    return re.sub(r"[ \t]+", " ", str(texto or "")).strip().rstrip(".").strip()


def clave_de(tema):
    t = normalizar(tema)
    for clave, palabra in CLAVES:
        if palabra in t:
            return clave
    return slugify(t)[:40]


def numeros_medios(texto):
    return sorted({int(n) for n in re.findall(r"\d+", str(texto or ""))})


def audiencia_de(a_quien):
    t = normalizar(a_quien)
    if t.startswith("cada colaborador"):
        return Audiencia.INDIVIDUAL
    if t.startswith(("gerente", "jefe")):
        return Audiencia.JEFATURAS
    return Audiencia.GERENCIA


def _texto_medios(nums):
    if not nums:
        return ""
    return ", ".join(map(str, nums[:-1])) + (" y " if len(nums) > 1 else "") + str(nums[-1])


def _valor_tras(texto):
    """«Código:\\nGFAC-MAT-003» -> «GFAC-MAT-003»."""
    texto = str(texto or "")
    return texto.split(":", 1)[1].strip() if ":" in texto else texto.strip()


@transaction.atomic
def importar_matriz(ruta):
    ruta = Path(ruta)
    wb = load_workbook(ruta, data_only=True)
    ws = wb["Matriz"] if "Matriz" in wb.sheetnames else wb.worksheets[0]

    # Cabecera y fila de títulos («TEMA DE COMUNICACIÓN»)
    cab = {}
    fila_titulos = None
    for fila in ws.iter_rows(min_row=1, max_row=15):
        for celda in fila:
            v = normalizar(celda.value)
            if v.startswith("codigo"):
                cab["codigo"] = _valor_tras(celda.value)
            elif v.startswith("version"):
                cab["version"] = _valor_tras(celda.value)
            elif v.startswith("fecha"):
                cab["fecha"] = _valor_tras(celda.value)
            elif v == "proceso":
                cab["proceso"] = ws.cell(celda.row, celda.column + 1).value
            elif v.startswith("tema de comunicacion"):
                fila_titulos = celda.row
    if not fila_titulos:
        raise ValueError("No se encontró la columna «TEMA DE COMUNICACIÓN» en la hoja de la matriz.")

    columnas = {}
    for celda in ws[fila_titulos]:
        v = normalizar(celda.value)
        # normalizar() ya quita los signos «¿»
        for nombre, inicio in (("tipo", "tipo de comunicacion"), ("norma", "norma"), ("tema", "tema"),
                               ("quien", "quien"), ("cuando", "cuando"), ("a_quien", "a quien"), ("medio", "medio")):
            if v.startswith(inicio) and nombre not in columnas:
                columnas[nombre] = celda.column
                break

    medios_portal = {m.codigo: m for m in Medio.objects.all()}
    resultado = {"actualizados": 0, "nuevos": 0, "temas": []}
    nota, leyenda = "", {}

    for r in range(fila_titulos + 1, ws.max_row + 1):
        celda_b = ws.cell(r, columnas.get("tipo", 2)).value
        tema = ws.cell(r, columnas["tema"]).value
        texto_b = normalizar(celda_b)
        if texto_b.startswith("nota"):
            nota = limpiar(celda_b) + "."
            continue
        # Leyenda «1. WhatsApp Corporativo», en cualquier columna de la fila
        for celda in ws[r]:
            m = re.match(r"^\s*(\d)\.\s*(.+)$", str(celda.value or ""))
            if m and not tema:
                leyenda[m.group(1)] = limpiar(m.group(2)).replace("Electrónico@claro.com.pe", "electrónico")
        if not tema or not celda_b:
            continue

        categoria = next((c for palabra, c in CATEGORIAS if palabra in texto_b), T.ORGANIZACION)
        nums = numeros_medios(ws.cell(r, columnas["medio"]).value)
        a_quien = re.sub(r"(^|\n)\s*\d\.\s*", r"\1", str(ws.cell(r, columnas["a_quien"]).value or "")).strip()
        norma = limpiar(ws.cell(r, columnas["norma"]).value)
        datos = dict(
            categoria=categoria,
            tema_oficial=limpiar(tema),
            norma="" if norma in ("-", "") else norma,
            quien_comunica=limpiar(ws.cell(r, columnas["quien"]).value),
            cuando=limpiar(ws.cell(r, columnas["cuando"]).value),
            a_quien=a_quien.replace("\n", " / "),
            audiencia_sugerida=audiencia_de(a_quien),
            medios_matriz=_texto_medios(nums),
        )
        clave = clave_de(tema)
        tipo = T.objects.filter(clave=clave).first()
        if tipo:
            for k, v in datos.items():
                setattr(tipo, k, v)
            tipo.save()
            resultado["actualizados"] += 1
        else:
            corto = limpiar(tema)[:60]
            tipo = T.objects.create(clave=clave, tema=limpiar(tema)[:100], nombre_corto=corto, orden=100 + r, **datos)
            resultado["nuevos"] += 1
        codigos = {PORTAL[n] for n in nums if n in PORTAL}
        tipo.medios.set([medios_portal[c] for c in codigos if c in medios_portal])
        resultado["temas"].append(tipo)

    fecha = None
    if cab.get("fecha"):
        try:
            fecha = datetime.strptime(cab["fecha"], "%d/%m/%Y").date()
        except ValueError:
            pass

    datos_matriz = DatosMatriz.vigente() or DatosMatriz()
    datos_matriz.codigo = cab.get("codigo") or "GFAC-MAT-003"
    datos_matriz.version = cab.get("version") or ""
    datos_matriz.fecha = fecha
    datos_matriz.proceso = limpiar(cab.get("proceso")) or "Facturación a Clientes"
    datos_matriz.nota = nota
    datos_matriz.medios = dict(sorted(leyenda.items()))
    if datos_matriz.archivo:  # reemplaza la copia anterior en lugar de acumular duplicados
        datos_matriz.archivo.delete(save=False)
    with ruta.open("rb") as f:
        datos_matriz.archivo.save(ruta.name, File(f), save=False)
    datos_matriz.save()
    resultado["datos"] = datos_matriz
    return resultado
