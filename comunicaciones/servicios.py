"""
Lógica de envíos, seguimiento y flyer. Aquí está lo que en la propuesta hacía Power Automate.

  LANDING  -> publica la noticia en la landing de Facturación (SharePoint).
  CORREO   -> un correo por persona, con su enlace de seguimiento («Lo vio»).
  WHATSAPP -> no se puede publicar en grupos de forma automática: queda el
              mensaje listo y la persona lo envía con un clic.
"""
import logging
import re
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.formats import date_format

from . import teams
from .correo_corporativo import CorreoCorporativoError, CorreoCorporativoService, ROL_CC, ROL_PARA
from .models import Audiencia, Destinatario, Envio, Medio, Recepcion, Visualizacion

log = logging.getLogger(__name__)

MARCA_ENLACE = "[enlace al comunicado en la Landing Page]"
ENCABEZADO = {Audiencia.GERENCIA: "📢 Equipo Facturación", Audiencia.JEFATURAS: "📢 Jefaturas GFAC"}


def encabezado_para(comunicacion):
    if comunicacion.grupo_destinatarios_id:
        return f"📢 {comunicacion.grupo_destinatarios.nombre}"
    return ENCABEZADO.get(comunicacion.audiencia, ENCABEZADO[Audiencia.GERENCIA])


# ------------------------------------------------------------------ destinatarios
def destinatarios_de(comunicacion):
    qs = Destinatario.objects.filter(activo=True).select_related("area")
    if comunicacion.grupo_destinatarios_id:
        qs = qs.filter(grupos_destinatarios=comunicacion.grupo_destinatarios)
    elif comunicacion.audiencia == Audiencia.JEFATURAS:
        qs = qs.filter(es_jefatura=True)
    return qs


# ------------------------------------------------------------------ medios
_NO_PERMITIDOS = re.compile(r'[\\/:*?"<>|#%\x00-\x1f]+')


def nombre_para_sharepoint(texto, largo=90):
    """Nombre de archivo válido en Windows y SharePoint (sin \\ / : * ? " < > | # %)."""
    limpio = re.sub(r"\s+", " ", _NO_PERMITIDOS.sub(" ", texto)).strip(" .")
    return (limpio[:largo].rstrip(" .") or "Comunicacion")


def archivo_para_sharepoint(comunicacion, request=None):
    """(nombre, contenido) del flyer que va a la carpeta de SharePoint, con un nombre ordenado.

    En SharePoint solo se suben imágenes PNG o JPG, por eso la Landing exige flyer.
    """
    if not comunicacion.flyer:
        raise ValueError("La comunicación no tiene flyer: en SharePoint solo se suben imágenes PNG o JPG.")
    fecha = timezone.localtime(comunicacion.fecha).strftime("%Y-%m-%d")
    base = nombre_para_sharepoint(f"{fecha} {comunicacion.tipo.nombre_corto or comunicacion.tipo.tema} - {comunicacion.titulo}")
    extension = Path(comunicacion.flyer.name).suffix.lower().replace(".jpeg", ".jpg")
    with comunicacion.flyer.open("rb") as f:
        return f"{base}{extension}", f.read()


def _publicar_en_carpeta(comunicacion, request):
    """Deja el archivo en la biblioteca sincronizada; OneDrive lo sube a SharePoint."""
    carpeta = Path(settings.SHAREPOINT_CARPETA)
    if not carpeta.is_dir():
        raise FileNotFoundError(f"No encuentro la carpeta de SharePoint: {carpeta}. Revisa que esté sincronizada.")
    nombre, contenido = archivo_para_sharepoint(comunicacion, request)
    (carpeta / nombre).write_bytes(contenido)
    return f"Publicado en la biblioteca de SharePoint: {nombre}"


def _publicar_landing(comunicacion, request):
    if settings.SHAREPOINT_MODO == "carpeta":
        return _publicar_en_carpeta(comunicacion, request)
    if settings.SHAREPOINT_MODO == "graph":
        # Punto de integración: POST a Microsoft Graph /sites/{site-id}/pages
        # con promotionKind = "newsPost". Requiere registrar la app en Entra ID
        # y el permiso Sites.ReadWrite.All.
        raise NotImplementedError("Integración con Microsoft Graph pendiente de permisos")
    return "Simulado: falta configurar la carpeta de SharePoint (SHAREPOINT_CARPETA)"


def _correo(comunicacion, recepcion, request, recordatorio=False):
    enlace = request.build_absolute_uri(recepcion.get_enlace_seguimiento())
    contexto = {"c": comunicacion, "enlace": enlace, "persona": recepcion.destinatario, "recordatorio": recordatorio}
    asunto = f"{'Recordatorio: ' if recordatorio else ''}[GFAC] {comunicacion.titulo}"
    texto = f"{comunicacion.titulo}\n\n{comunicacion.mensaje}\n\nVer el comunicado: {enlace}"
    correo = EmailMultiAlternatives(asunto, texto, settings.DEFAULT_FROM_EMAIL, [recepcion.destinatario.correo])
    correo.attach_alternative(render_to_string("comunicaciones/correo.html", contexto), "text/html")
    if comunicacion.flyer and not recordatorio:
        with comunicacion.flyer.open("rb") as f:
            correo.attach(Path(comunicacion.flyer.name).name, f.read())
    return correo


def _correo_a_listas(comunicacion, request):
    """Un solo correo a las listas de distribución, para cuando las personas no tienen correo cargado."""
    enlace = request.build_absolute_uri(comunicacion.get_absolute_url()) + "?o=correo"
    contexto = {"c": comunicacion, "enlace": enlace, "persona": None, "recordatorio": False}
    correo = EmailMultiAlternatives(f"[GFAC] {comunicacion.titulo}",
                                    f"{comunicacion.titulo}\n\n{comunicacion.mensaje}\n\nVer el comunicado: {enlace}",
                                    settings.DEFAULT_FROM_EMAIL, settings.LISTAS_DISTRIBUCION)
    correo.attach_alternative(render_to_string("comunicaciones/correo.html", contexto), "text/html")
    if comunicacion.flyer:
        with comunicacion.flyer.open("rb") as f:
            correo.attach(Path(comunicacion.flyer.name).name, f.read())
    return correo


def lanzar(comunicacion, medios, request, destinatarios_para=None, destinatarios_cc=None):
    """Crea los envíos y las recepciones, y ejecuta los medios automáticos."""
    codigos = {m.codigo for m in medios}
    recepciones = []
    if Medio.CORREO in codigos:
        para = list(destinatarios_para or [])
        ids_para = {d.pk for d in para}
        copia = [d for d in (destinatarios_cc or []) if d.pk not in ids_para]
        recepciones.extend(
            Recepcion.objects.create(comunicacion=comunicacion, destinatario=d, recibio_por=ROL_PARA)
            for d in para
        )
        recepciones.extend(
            Recepcion.objects.create(comunicacion=comunicacion, destinatario=d, recibio_por=ROL_CC)
            for d in copia
        )
    else:
        recibio_por = "Teams"
        if Medio.LANDING in codigos:
            recibio_por = "Landing"
        elif Medio.WHATSAPP in codigos:
            recibio_por = "WhatsApp"
        recepciones = [
            Recepcion.objects.create(comunicacion=comunicacion, destinatario=d, recibio_por=recibio_por)
            for d in destinatarios_de(comunicacion)
        ]

    for medio in medios:
        envio = Envio.objects.create(comunicacion=comunicacion, medio=medio)
        try:
            if medio.codigo == Medio.LANDING and settings.SHAREPOINT_MODO == "manual":
                envio.detalle = "Descarga el archivo, súbelo a la carpeta de SharePoint y confirma"
            elif medio.codigo == Medio.LANDING:
                envio.detalle = _publicar_landing(comunicacion, request)
                envio.estado = Envio.ENVIADO
                if Medio.CORREO not in codigos:
                    Recepcion.objects.filter(comunicacion=comunicacion).update(recibido=True)
            elif medio.codigo == Medio.CORREO:
                try:
                    CorreoCorporativoService.enviar(comunicacion)
                except CorreoCorporativoError as exc:
                    log.warning("No se completo el correo de la comunicacion %s: %s", comunicacion.pk, exc.codigo)
                continue
            elif medio.codigo == Medio.WHATSAPP:
                envio.detalle = "Mensaje listo para copiar y pegar en el grupo"
            elif medio.codigo == Medio.TEAMS:
                try:
                    destino = teams.publicar(comunicacion)
                except teams.TeamsError as exc:
                    envio.estado = Envio.PENDIENTE if exc.incierto else Envio.ERROR
                    envio.detalle = str(exc)
                    log.warning("Comunicacion %s, Teams: %s", comunicacion.pk, envio.detalle)
                else:
                    envio.detalle = f"Flujo aceptado para «{destino}». Verifica la publicación en Teams."
                    envio.fecha_envio = timezone.now()
            if envio.estado == Envio.ENVIADO:
                envio.fecha_envio = timezone.now()
        except Exception as exc:  # si un medio falla, los demás siguen
            log.exception("Falló el envío por %s", medio.codigo)
            envio.estado = Envio.ERROR
            envio.detalle = str(exc)[:250]
        envio.save()


def recordar_pendientes(comunicacion, request):
    pendientes = list(comunicacion.recepciones.filter(visto_en__isnull=True, destinatario__correo__isnull=False)
                      .exclude(recibio_por="Teams")
                      .select_related("destinatario"))
    if not pendientes:
        return 0, 0
    enviados = 0
    fallidos = 0
    for r in pendientes:
        try:
            CorreoCorporativoService.enviar_recordatorio(comunicacion, r)
        except CorreoCorporativoError as exc:
            fallidos += 1
            log.warning(
                "No se completo el recordatorio de la comunicacion %s para la recepcion %s: %s",
                comunicacion.pk,
                r.pk,
                exc.codigo,
            )
            continue
        r.recordatorios += 1
        r.ultimo_recordatorio = timezone.now()
        r.save(update_fields=["recordatorios", "ultimo_recordatorio"])
        enviados += 1
    return enviados, fallidos


def marcar_visto(comunicacion, request):
    """Marca «Lo vio» en la lista de destinatarios si el portal reconoce a la persona (IP o cuenta)."""
    destinatario = getattr(request, "persona", None)
    if destinatario:
        comunicacion.recepciones.filter(destinatario=destinatario, visto_en__isnull=True).update(visto_en=timezone.now())


ORIGEN_POR_PARAMETRO = {
    "correo": Visualizacion.CORREO, "wa": Visualizacion.WHATSAPP,
    "landing": Visualizacion.LANDING, "teams": Visualizacion.TEAMS,
}


def registrar_vista(
    comunicacion, request, origen=Visualizacion.PORTAL, destinatario=None, flyer=False, contar_vista=True
):
    """Suma una vista de este navegador. Quien lanzó la comunicación no cuenta."""
    visitante = getattr(request, "visitante", "")
    if not visitante or visitante == comunicacion.visitante_autor:
        return None
    from .middleware import nombre_de_cuenta

    if destinatario is None:
        destinatario = getattr(request, "persona", None)
    nombre = (destinatario.nombre if destinatario else "") or nombre_de_cuenta(request) \
        or getattr(request, "nombre_visitante", "")
    vista, creada = Visualizacion.objects.get_or_create(
        comunicacion=comunicacion, visitante=visitante,
        defaults=dict(origen=origen, nombre=nombre, destinatario=destinatario, abrio_flyer=flyer,
                      ip=getattr(request, "ip", None) or None),
    )
    if not creada:
        if contar_vista:
            vista.veces += 1
        vista.ultima = timezone.now()
        vista.abrio_flyer = vista.abrio_flyer or flyer
        if nombre and nombre != vista.nombre and (not vista.nombre or nombre_de_cuenta(request)):
            vista.nombre = nombre
        if destinatario and not vista.destinatario_id:
            vista.destinatario = destinatario
        vista.save()
    return vista


def asignar_nombre(request, nombre, persona=None):
    """Pone nombre (y persona) a las vistas anónimas que ya hizo este navegador o esta IP."""
    anonimas = Visualizacion.objects.filter(nombre="", comunicacion__borrada_en__isnull=True)
    filtro = Q(visitante=request.visitante)
    if getattr(request, "ip", "") and request.ip not in settings.PORTAL_IPS_LOCALES:
        filtro |= Q(ip=request.ip)
    anonimas.filter(filtro).update(nombre=nombre, destinatario=persona)


# ------------------------------------------------------------------ WhatsApp
def texto_whatsapp(comunicacion, request):
    enlace = request.build_absolute_uri(comunicacion.get_absolute_url()) + "?o=wa"
    texto = comunicacion.mensaje_whatsapp.strip()
    if not texto:
        texto = "\n".join([encabezado_para(comunicacion),
                           f"*{comunicacion.titulo}*", "", comunicacion.mensaje.strip(), "", f"🔗 {MARCA_ENLACE}"])
    return texto.replace(MARCA_ENLACE, enlace)



# ------------------------------------------------------------------ flyer
RUTA_PLANTILLA_FLYER = Path(__file__).resolve().parent / "static" / "comunicaciones" / "plantillas" / "Flyer_GFAC_plantilla.pptx"


def flyer_prellenado(titulo="", cuerpo="", subtitulo="", frase=""):
    """
    Devuelve la plantilla del flyer con los textos ya escritos (sigue siendo editable en PowerPoint).
    Lo que se deja vacío queda en blanco, para que no aparezcan las palabras guía de la plantilla.
    """
    from pptx import Presentation  # import local: solo se necesita aquí
    from pptx.util import Pt

    titulo, subtitulo, frase = titulo.strip(), subtitulo.strip(), frase.strip()
    cuerpo = " ".join(cuerpo.split())
    if len(cuerpo) > 280:
        cuerpo = cuerpo[:277].rsplit(" ", 1)[0] + "…"
    reemplazos = {
        "TITULO": titulo,
        "SUBTITULO": subtitulo,
        "FRASE MOTIVADORA": frase.upper(),
        "MES (ENERO) AÑO(2026)": date_format(timezone.localdate(), "F Y").upper(),
    }

    # El título de la plantilla va a 66 pt en una línea (caja de 8.6" de ancho y 1.16" de alto).
    # Corto: una línea, con la letra lo más grande posible. Largo: dos líneas de hasta 36 pt con
    # interlineado ajustado, que entran en la misma altura y no se montan sobre el subtítulo.
    n = len(titulo)
    dos_lineas = n > 26
    if not n:
        tam_titulo = None
    elif dos_lineas:
        tam_titulo = max(24, min(36, int(2388 / n)))
    else:
        tam_titulo = min(66, int(600 / (0.56 * n)))

    prs = Presentation(RUTA_PLANTILLA_FLYER)

    def recorrer(formas):
        for forma in formas:
            if forma.shape_type == 6:  # grupo
                recorrer(forma.shapes)
            elif forma.has_text_frame:
                for parrafo in forma.text_frame.paragraphs:
                    runs = parrafo.runs
                    if not runs:
                        continue
                    actual = "".join(r.text for r in runs).strip()
                    if actual in reemplazos:
                        nuevo = reemplazos[actual] or " "
                    elif actual.startswith("Cuerpo"):
                        nuevo = cuerpo or " "
                    else:
                        continue
                    runs[0].text = nuevo
                    for r in runs[1:]:
                        r.text = ""
                    if actual == "TITULO" and tam_titulo:
                        runs[0].font.size = Pt(tam_titulo)
                        if dos_lineas:
                            parrafo.line_spacing = 0.88

    recorrer(prs.slides[0].shapes)
    salida = BytesIO()
    prs.save(salida)
    return salida.getvalue()
