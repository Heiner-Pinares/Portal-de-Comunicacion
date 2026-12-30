import json
import mimetypes
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_POST, require_http_methods

from . import exportar, servicios, teams
from .forms import NuevaComunicacionForm, tipos_del_portal
from .middleware import COOKIE_NOMBRE, UN_ANIO, es_generico, nombre_de_cuenta
from .models import (Area, Audiencia, Comunicacion, DatosMatriz, Destinatario, Envio, GrupoDestinatarios, Medio, Recepcion,
                     TipoComunicacion, Visualizacion)
from .vistas_ia import _puede_usar as puede_usar_ia

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


# ------------------------------------------------------------------ utilidades
def _comunicaciones():
    return (
        Comunicacion.objects.vigentes().select_related("tipo", "area", "grupo_destinatarios")
        .prefetch_related(Prefetch("envios", queryset=Envio.objects.select_related("medio")))
        .annotate(
            total_dest=Count("recepciones", distinct=True),
            vistos=Count("recepciones", filter=Q(recepciones__visto_en__isnull=False), distinct=True),
            envios_pend=Count("envios", filter=~Q(envios__estado=Envio.ENVIADO), distinct=True),
            personas=Count("visualizaciones", distinct=True),
            vieron_flyer=Count("visualizaciones", filter=Q(visualizaciones__abrio_flyer=True), distinct=True),
        )
        .order_by("-fecha")  # con agregaciones Django no aplica Meta.ordering
    )


def _es_jefatura(user):
    d = getattr(user, "destinatario", None)
    return bool(d and d.es_jefatura)


def _visibles(qs, user):
    """Los grupos controlan quién puede ver cada comunicación; se conserva compatibilidad con las antiguas."""
    if user.is_staff:
        return qs
    filtros = Q(lanzado_por=user) | Q(grupo_destinatarios__isnull=True, audiencia=Audiencia.GERENCIA)
    destinatario = getattr(user, "destinatario", None)
    if destinatario:
        filtros |= Q(grupo_destinatarios__miembros=destinatario)
        if destinatario.es_jefatura:
            filtros |= Q(grupo_destinatarios__isnull=True, audiencia=Audiencia.JEFATURAS)
    return qs.filter(filtros).distinct()


def _puede_ver_seguimiento(user, c):
    if c.grupo_destinatarios_id:
        return user.is_staff or c.lanzado_por_id == user.pk
    return user.is_staff or _es_jefatura(user) or c.lanzado_por_id == user.pk


def _puede_borrar_comunicaciones(user):
    return user.is_superuser and not es_generico(user)


def _puede_administrar_grupos(user):
    destinatario = getattr(user, "destinatario", None)
    return bool(user.is_staff or user.is_superuser or (destinatario and destinatario.administra_portal))


def _guardar_nombre(respuesta, nombre):
    respuesta.set_cookie(COOKIE_NOMBRE, quote(nombre[:120]), max_age=UN_ANIO, samesite="Lax")
    return respuesta


def _descarga(contenido, tipo, nombre):
    resp = HttpResponse(contenido, content_type=tipo)
    resp["Content-Disposition"] = content_disposition_header(True, nombre)  # admite tildes en el nombre
    return resp


def _respuesta_flyer(comunicacion):
    """Entrega un flyer privado desde Django; Waitress no publica MEDIA_ROOT por sí solo."""
    try:
        archivo = comunicacion.flyer.open("rb")
    except (FileNotFoundError, OSError, ValueError) as exc:
        raise Http404("El archivo del flyer no está disponible en el servidor.") from exc
    tipo = mimetypes.guess_type(comunicacion.flyer.name)[0] or "application/octet-stream"
    respuesta = FileResponse(archivo, content_type=tipo)
    respuesta["Content-Disposition"] = content_disposition_header(
        False, Path(comunicacion.flyer.name).name
    )
    respuesta["Cache-Control"] = "private, max-age=3600"
    respuesta["X-Content-Type-Options"] = "nosniff"
    return respuesta


# ------------------------------------------------------------------ Comunicar
def _matriz_para_js():
    datos = {}
    for t in tipos_del_portal().prefetch_related("medios", "plantillas"):
        datos[str(t.pk)] = {
            "tema": t.tema,
            "audiencia": t.audiencia_sugerida,
            "medios": [m.pk for m in t.medios.all()],
            "plantillas": [{"nombre": p.nombre, "texto": p.texto} for p in t.plantillas.all()],
        }
    return datos


@login_required
def comunicar(request):
    if request.method == "POST":
        form = NuevaComunicacionForm(request.POST, request.FILES)
        if nombre_de_cuenta(request):
            datos = request.POST.copy()
            datos["lanzado_por_nombre"] = nombre_de_cuenta(request)
            form = NuevaComunicacionForm(datos, request.FILES)
        if form.is_valid():
            c = form.save(commit=False)
            c.audiencia = Audiencia.GRUPO
            c.lanzado_por = request.user
            c.visitante_autor = request.visitante
            c.save()
            servicios.lanzar(
                c,
                form.cleaned_data["medios"],
                request,
                form.cleaned_data["destinatarios_para"],
                form.cleaned_data["destinatarios_cc"],
            )
            return _guardar_nombre(redirect("comunicaciones:lanzada", pk=c.pk), c.lanzado_por_nombre)
    else:
        inicial = {}
        d = getattr(request.user, "destinatario", None)
        if d:
            inicial["area"] = d.area_id
        inicial["lanzado_por_nombre"] = nombre_de_cuenta(request) or request.nombre_visitante
        inicial["frase_motivadora"] = "Juntos por la excelencia operativa"
        form = NuevaComunicacionForm(initial=inicial)
    if nombre_de_cuenta(request):
        # Reconocida por su cuenta: el nombre no se puede cambiar a mano
        form.fields["lanzado_por_nombre"].widget.attrs["readonly"] = True

    tipos = list(tipos_del_portal())
    grupos = [(etiqueta, [t for t in tipos if t.categoria == cod]) for cod, etiqueta in TipoComunicacion.CATEGORIAS]
    grupos_destinatarios = list(
        GrupoDestinatarios.objects.filter(activo=True).prefetch_related("miembros").annotate(
            total_miembros=Count("miembros", filter=Q(miembros__activo=True), distinct=True)
        )
    )
    destinos_teams = {}
    for grupo in grupos_destinatarios:
        destino = teams.destino_del_grupo(grupo.pk)
        if destino:
            destinos_teams[grupo.pk] = destino.nombre
    return render(request, "comunicaciones/comunicar.html", {
        "seccion": "comunicar",
        "form": form,
        "grupos": [g for g in grupos if g[1]],
        "medios": Medio.objects.all(),
        "matriz": _matriz_para_js(),
        "tipo_elegido": str(form["tipo"].value() or ""),
        "grupo_elegido": str(form["grupo_destinatarios"].value() or ""),
        "grupos_destinatarios": grupos_destinatarios,
        "destinos_teams": destinos_teams,
        "puede_administrar_grupos": _puede_administrar_grupos(request.user),
        "medios_elegidos": [str(v) for v in (form["medios"].value() or [])],
        "paleta": settings.PALETA_DIFUSION,
        "acceso_libre": settings.PORTAL_ACCESO_LIBRE,
        "filas_destinatarios": form.filas_destinatarios,
        "ai_whatsapp_enabled": bool(
            settings.AI_ASSISTANT_ENABLED and settings.POWER_AUTOMATE_URL and puede_usar_ia(request.user)
        ),
        "ai_max_input_length": settings.AI_MAX_INPUT_LENGTH,
    })


@login_required
@require_POST
def crear_grupo_destinatarios(request):
    if not _puede_administrar_grupos(request.user):
        return JsonResponse({"ok": False, "error": "Solo una persona administradora puede crear grupos."}, status=403)
    try:
        datos = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"ok": False, "error": "La solicitud no es válida."}, status=400)
    nombre = " ".join(str(datos.get("nombre", "")).split())
    miembros_solicitados = datos.get("miembros", [])
    if not nombre:
        return JsonResponse({"ok": False, "error": "Escribe un nombre para el grupo."}, status=400)
    if len(nombre) > 80:
        return JsonResponse({"ok": False, "error": "El nombre del grupo no puede superar 80 caracteres."}, status=400)
    if GrupoDestinatarios.objects.filter(nombre__iexact=nombre).exists():
        return JsonResponse({"ok": False, "error": "Ya existe un grupo con ese nombre."}, status=400)
    try:
        ids = {int(valor) for valor in miembros_solicitados}
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "La lista de colaboradores no es válida."}, status=400)
    personas = list(Destinatario.objects.filter(pk__in=ids, activo=True).order_by("nombre"))
    if not personas:
        return JsonResponse({"ok": False, "error": "Selecciona al menos un colaborador."}, status=400)
    if len(personas) != len(ids):
        return JsonResponse({"ok": False, "error": "Uno de los colaboradores ya no está disponible."}, status=400)
    with transaction.atomic():
        grupo = GrupoDestinatarios.objects.create(nombre=nombre, creado_por=request.user)
        grupo.miembros.set(personas)
    return JsonResponse({
        "ok": True,
        "grupo": {"id": grupo.pk, "nombre": grupo.nombre, "total": len(personas), "miembros": sorted(ids)},
    }, status=201)


@login_required
def plantilla_flyer(request):
    """Plantilla del flyer en PowerPoint. Con datos (título, subtítulo, cuerpo, frase) la devuelve prellenada."""
    datos = {
        "titulo": request.GET.get("titulo", "")[:140],
        "subtitulo": request.GET.get("subtitulo", "")[:120],
        "cuerpo": request.GET.get("cuerpo", "")[:2000],
        "frase": request.GET.get("frase", "")[:80],
    }
    if any(datos.values()) or request.GET.get("prellenar"):
        contenido = servicios.flyer_prellenado(**datos)
    else:
        contenido = servicios.RUTA_PLANTILLA_FLYER.read_bytes()
    return _descarga(contenido, PPTX, "Flyer_GFAC_plantilla.pptx")


@login_required
def lanzada(request, pk):
    c = get_object_or_404(_comunicaciones(), pk=pk)
    texto_wa = servicios.texto_whatsapp(c, request)
    return render(request, "comunicaciones/lanzada.html", {
        "seccion": "comunicar", "c": c, "texto_wa": texto_wa,
        "sharepoint_url": settings.SHAREPOINT_CARPETA_URL,
    })


@login_required
def archivo_sharepoint(request, pk):
    """Descarga el flyer con el nombre que debe tener en SharePoint."""
    c = get_object_or_404(_comunicaciones(), pk=pk, flyer__gt="")
    nombre, contenido = servicios.archivo_para_sharepoint(c, request)
    respuesta = HttpResponse(contenido, content_type="application/octet-stream")
    respuesta["Content-Disposition"] = content_disposition_header(True, nombre)
    return respuesta


@login_required
@require_POST
def marcar_landing(request, pk):
    envio = get_object_or_404(Envio, comunicacion_id=pk, medio__codigo=Medio.LANDING,
                             comunicacion__borrada_en__isnull=True)
    if envio.estado != Envio.ENVIADO:
        envio.estado = Envio.ENVIADO
        envio.fecha_envio = timezone.now()
        envio.detalle = f"Subido a SharePoint por {envio.comunicacion.lanzado_por_nombre}"
        envio.save()
        envio.comunicacion.recepciones.filter(recibio_por="Landing").update(recibido=True)
    if request.headers.get("x-requested-with") == "fetch":
        return JsonResponse({"ok": True, "fecha": date_format(timezone.localtime(envio.fecha_envio), "d/m/Y H:i")})
    return redirect("comunicaciones:lanzada", pk=pk)


@login_required
@require_POST
def marcar_whatsapp(request, pk):
    envio = get_object_or_404(Envio, comunicacion_id=pk, medio__codigo=Medio.WHATSAPP,
                             comunicacion__borrada_en__isnull=True)
    if envio.estado != Envio.ENVIADO:
        envio.estado = Envio.ENVIADO
        envio.fecha_envio = timezone.now()
        envio.detalle = f"Enviado por {envio.comunicacion.lanzado_por_nombre}"
        envio.save()
    if request.headers.get("x-requested-with") == "fetch":
        return JsonResponse({"ok": True, "fecha": date_format(timezone.localtime(envio.fecha_envio), "d/m/Y H:i")})
    return redirect("comunicaciones:lanzada", pk=pk)


@login_required
@require_POST
def confirmar_teams(request, pk):
    comunicaciones = Comunicacion.objects.vigentes()
    if not request.user.is_staff:
        comunicaciones = comunicaciones.filter(lanzado_por=request.user)
    comunicacion = get_object_or_404(comunicaciones, pk=pk)
    comunicacion.envios.filter(
        medio__codigo=Medio.TEAMS, estado=Envio.PENDIENTE, fecha_envio__isnull=False,
    ).update(estado=Envio.ENVIADO, detalle="Publicación verificada en Teams")
    return redirect("comunicaciones:lanzada", pk=pk)


# ------------------------------------------------------------------ Histórico
def _filtrar_historico(request):
    qs = _visibles(_comunicaciones(), request.user)
    f = {k: request.GET.get(k, "") for k in ("tipo", "para", "area", "mes")}
    if f["tipo"]:
        qs = qs.filter(tipo_id=f["tipo"])
    if f["para"]:
        if f["para"].startswith("grupo-") and f["para"][6:].isdigit():
            qs = qs.filter(grupo_destinatarios_id=f["para"][6:])
        else:
            qs = qs.filter(audiencia=f["para"], grupo_destinatarios__isnull=True)
    if f["area"]:
        qs = qs.filter(area_id=f["area"])
    if f["mes"]:
        try:
            anio, mes = (int(x) for x in f["mes"].split("-"))
            qs = qs.filter(fecha__year=anio, fecha__month=mes)
        except ValueError:
            f["mes"] = ""
    return qs, f


@login_required
def historico(request):
    qs, f = _filtrar_historico(request)
    vigentes = Comunicacion.objects.vigentes()
    meses = [(f"{d.year}-{d.month:02d}", date_format(d, "F Y").capitalize())
             for d in vigentes.dates("fecha", "month", order="DESC")]
    urgentes = _visibles(vigentes.select_related("area"), request.user).filter(
        urgente=True, fecha__gte=timezone.now() - timedelta(days=15))
    return render(request, "comunicaciones/historico.html", {
        "seccion": "historico",
        "comunicaciones": qs,
        "puede_borrar": _puede_borrar_comunicaciones(request.user),
        "f": f,
        "vista": "tabla" if request.GET.get("vista") == "tabla" else "tarjetas",
        "tipos": TipoComunicacion.objects.all(),
        "areas": Area.objects.all(),
        "grupos_filtro": [(f"grupo-{grupo.pk}", grupo.nombre) for grupo in GrupoDestinatarios.objects.filter(activo=True)],
        "meses": meses,
        "urgentes": urgentes,
        "query_sin_vista": "&".join(f"{k}={v}" for k, v in f.items() if v),
    })


@login_required
@require_http_methods(["GET", "POST"])
def borrar_comunicacion(request, pk):
    if not _puede_borrar_comunicaciones(request.user):
        return render(request, "comunicaciones/sin_permiso.html", status=403)
    vigentes = Comunicacion.objects.vigentes()
    comunicacion = get_object_or_404(vigentes.only("titulo", "fecha"), pk=pk)
    if request.method == "POST":
        vigentes.filter(pk=pk).update(borrada_en=timezone.now(), borrada_por=request.user)
        messages.success(request, f"«{comunicacion.titulo}» se borró del Histórico.")
        return redirect("comunicaciones:historico")
    return render(request, "comunicaciones/borrar_comunicacion.html", {
        "seccion": "historico", "c": comunicacion,
    })


@login_required
def exportar_historico(request):
    qs, _ = _filtrar_historico(request)
    return _descarga(exportar.libro_historico(qs), XLSX, f"historico_comunicaciones_{timezone.localdate():%Y%m%d}.xlsx")


@login_required
def detalle(request, pk):
    c = get_object_or_404(_visibles(_comunicaciones(), request.user), pk=pk)
    servicios.marcar_visto(c, request)
    origen = servicios.ORIGEN_POR_PARAMETRO.get(request.GET.get("o", ""), Visualizacion.PORTAL)
    destinatario = None
    if request.GET.get("r"):
        rec = Recepcion.objects.filter(comunicacion=c, token=request.GET["r"]).select_related("destinatario").first()
        destinatario = rec.destinatario if rec else None
    # El flyer ahora se ve completo dentro de esta misma página, por lo que su
    # carga equivale a abrirlo y no requiere un segundo botón de seguimiento.
    servicios.registrar_vista(c, request, origen=origen, destinatario=destinatario, flyer=bool(c.flyer))

    es_autor = request.visitante == c.visitante_autor
    contexto = {
        "seccion": "historico", "c": c, "ver_seguimiento": _puede_ver_seguimiento(request.user, c),
        "pedir_nombre": not request.nombre_visitante and not nombre_de_cuenta(request) and not es_autor
                        and not destinatario,
        "personas": Destinatario.objects.filter(activo=True).order_by("nombre"),
    }
    if contexto["ver_seguimiento"]:
        vistas = list(c.visualizaciones.select_related("destinatario__area"))
        recepciones = list(c.recepciones.select_related("destinatario__area"))
        vieron = sum(1 for r in recepciones if r.visto_en)
        contexto.update({
            "vistas": vistas,
            "stats_vistas": {"personas": len(vistas), "vistas": sum(v.veces for v in vistas),
                             "flyer": sum(1 for v in vistas if v.abrio_flyer),
                             "sin_nombre": sum(1 for v in vistas if not v.nombre)},
            "recepciones": recepciones,
            "stats": {"destinatarios": len(recepciones), "recibieron": sum(1 for r in recepciones if r.recibido),
                      "vieron": vieron, "pendientes": len(recepciones) - vieron,
                      "pendientes_correo": sum(1 for r in recepciones if not r.visto_en and r.destinatario.correo
                                               and r.recibio_por != "Teams")},
        })
    return render(request, "comunicaciones/detalle.html", contexto)


@login_required
def archivo_flyer(request, pk):
    """Sirve el contenido del flyer a usuarios que pueden ver la comunicación."""
    c = get_object_or_404(_visibles(Comunicacion.objects.vigentes(), request.user), pk=pk, flyer__gt="")
    return _respuesta_flyer(c)


@login_required
def ver_flyer(request, pk):
    """Compatibilidad con enlaces anteriores: registra la apertura y entrega el archivo."""
    c = get_object_or_404(_visibles(Comunicacion.objects.vigentes(), request.user), pk=pk)
    if not c.flyer:
        return redirect(c.get_absolute_url())
    servicios.registrar_vista(c, request, flyer=True, contar_vista=False)
    return _respuesta_flyer(c)


@login_required
@require_POST
def soy(request, pk):
    """
    La persona elige su nombre una vez. Si su laptop aún no tiene IP registrada, se le asigna la IP
    desde la que entra, así las siguientes veces se la reconoce sola (salvo a las administradoras,
    cuya IP solo se registra en la administración).
    """
    c = get_object_or_404(Comunicacion.objects.vigentes(), pk=pk)
    elegido = request.POST.get("persona", "")
    persona = Destinatario.objects.filter(pk=elegido, activo=True).first() if elegido.isdigit() else None
    nombre = persona.nombre if persona else " ".join(request.POST.get("nombre", "").split())[:120]
    if not nombre:
        return redirect(c.get_absolute_url())
    servicios.asignar_nombre(request, nombre, persona)
    if (persona and not persona.ip and not persona.administra_portal and request.ip
            and request.ip not in settings.PORTAL_IPS_LOCALES and not Destinatario.objects.filter(ip=request.ip).exists()):
        persona.ip = request.ip
        persona.save(update_fields=["ip"])
    messages.success(request, f"Gracias, {nombre}. Quedó registrado que viste este comunicado.")
    return _guardar_nombre(redirect(c.get_absolute_url()), nombre)


def abrir(request, token):
    """Enlace personal del correo: marca «Lo vio» y lleva al comunicado indicando quién es."""
    r = get_object_or_404(Recepcion, token=token, comunicacion__borrada_en__isnull=True)
    if not r.visto_en:
        r.visto_en = timezone.now()
        r.save(update_fields=["visto_en"])
    return redirect(f"{r.comunicacion.get_absolute_url()}?o=correo&r={r.token}")


@login_required
@require_POST
def recordar(request, pk):
    c = get_object_or_404(Comunicacion.objects.vigentes(), pk=pk)
    if not _puede_ver_seguimiento(request.user, c):
        return redirect(c.get_absolute_url())
    enviados, fallidos = servicios.recordar_pendientes(c, request)
    if enviados and fallidos:
        messages.warning(
            request,
            f"Sendmail aceptó {enviados} recordatorio{'s' if enviados != 1 else ''}; "
            + (f"{fallidos} no pudieron enviarse." if fallidos != 1 else "1 no se pudo enviar."),
        )
    elif enviados:
        messages.success(
            request,
            f"Sendmail aceptó el recordatorio para {enviados} persona{'s' if enviados != 1 else ''}.",
        )
    elif fallidos:
        messages.error(request, "No se pudo enviar ningún recordatorio. Revisa el estado del correo corporativo.")
    else:
        messages.info(request, "No hay pendientes con correo registrado.")
    return redirect(c.get_absolute_url())


@login_required
def exportar_detalle(request, pk):
    c = get_object_or_404(Comunicacion.objects.vigentes().select_related("tipo", "area"), pk=pk)
    if not _puede_ver_seguimiento(request.user, c):
        return redirect(c.get_absolute_url())
    return _descarga(exportar.libro_detalle(c), XLSX, f"seguimiento_comunicacion_{c.pk}.xlsx")


# ------------------------------------------------------------------ Matriz
def _cabecera_matriz():
    d = DatosMatriz.vigente()
    if d:
        version = f"Versión {d.version}" + (f" · {d.fecha:%d/%m/%Y}" if d.fecha else "")
        return {"codigo": d.codigo, "version": version, "proceso": d.proceso, "nota": d.nota,
                "leyenda": d.medios, "oficial": bool(d.archivo), "importado": d.importado_en}
    return {"codigo": settings.MATRIZ_CODIGO, "version": settings.MATRIZ_VERSION, "proceso": settings.MATRIZ_PROCESO,
            "nota": "", "leyenda": {}, "oficial": False, "importado": None}


@login_required
def matriz(request):
    categoria = request.GET.get("categoria", "")
    tipos = TipoComunicacion.objects.prefetch_related("medios")
    if categoria:
        tipos = tipos.filter(categoria=categoria)
    cab = _cabecera_matriz()
    leyenda = cab.pop("leyenda")
    # Medios de la leyenda que cubre el portal (1 WhatsApp, 4 Correo, 6 SharePoint y 8 Landing)
    en_portal = {"1", "4", "6", "8"}
    return render(request, "comunicaciones/matriz.html", {
        "seccion": "matriz",
        "tipos": tipos,
        "categorias": [(c, TipoComunicacion.ETIQUETA_CORTA[c]) for c, _ in TipoComunicacion.CATEGORIAS],
        "categoria": categoria,
        "leyenda": [(n, nombre, n in en_portal) for n, nombre in leyenda.items()],
        **cab,
    })


@login_required
@require_POST
def subir_matriz(request):
    """El Superusuario sube la nueva versión del Excel oficial (se actualiza una vez al año)."""
    import tempfile

    from .importar import importar_matriz

    if not getattr(request, "es_admin", False):
        return render(request, "comunicaciones/sin_permiso.html", status=403)
    archivo = request.FILES.get("archivo")
    if not archivo or not archivo.name.lower().endswith(".xlsx"):
        messages.error(request, "Elige el Excel de la matriz (.xlsx).")
        return redirect("comunicaciones:matriz")
    if archivo.size > 20 * 1024 * 1024:
        messages.error(request, "El archivo no puede pasar de 20 MB.")
        return redirect("comunicaciones:matriz")
    with tempfile.TemporaryDirectory() as carpeta:
        ruta = Path(carpeta) / Path(archivo.name).name
        with ruta.open("wb") as destino:
            for parte in archivo.chunks():
                destino.write(parte)
        try:
            r = importar_matriz(ruta)
        except Exception as exc:  # archivo que no tiene el formato de la matriz
            messages.error(request, f"No se pudo leer la matriz: {exc}")
            return redirect("comunicaciones:matriz")
    d = r["datos"]
    texto = f"Se cargó {d.codigo} versión {d.version}: {r['actualizados']} temas actualizados"
    if r["nuevos"]:
        texto += f" y {r['nuevos']} nuevos (revisa sus medios y su nombre en «Comunicar»)"
    messages.success(request, texto + ".")
    return redirect("comunicaciones:matriz")


@login_required
def exportar_matriz(request):
    """Descarga el Excel oficial importado. Si no hay, arma uno con lo que tiene el portal."""
    d = DatosMatriz.vigente()
    if d and d.archivo:
        with d.archivo.open("rb") as f:
            return _descarga(f.read(), XLSX, Path(d.archivo.name).name)
    return _descarga(exportar.libro_matriz(TipoComunicacion.objects.prefetch_related("medios")), XLSX,
                     f"{settings.MATRIZ_CODIGO}_matriz_comunicacion.xlsx")
