"""Endpoint interno y autenticado para generar sugerencias de WhatsApp."""

import json

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .ia_whatsapp import ErrorAsistente, generar_sugerencia


CAMPOS_CONTEXTO = {"tipo", "audiencia", "titulo", "subtitulo", "mensaje", "whatsapp"}


def _error(message, status):
    return JsonResponse({"success": False, "error": message}, status=status)


def _puede_usar(user):
    if not user.is_authenticated or not user.is_active:
        return False
    permitidos = settings.AI_ASSISTANT_ALLOWED_GROUPS
    return not permitidos or user.is_superuser or user.groups.filter(name__in=permitidos).exists()


@require_POST
def sugerir_whatsapp(request):
    if not request.user.is_authenticated:
        return _error("Debes iniciar sesión para utilizar la IA.", 401)
    if not _puede_usar(request.user):
        return _error("Tu cuenta no tiene permiso para utilizar la IA.", 403)
    if not settings.AI_ASSISTANT_ENABLED or not settings.POWER_AUTOMATE_URL:
        return _error("La sugerencia de IA no está disponible temporalmente.", 503)
    if request.content_type != "application/json":
        return _error("La solicitud debe enviarse como JSON.", 400)
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _error("La solicitud JSON no es válida.", 400)
    if not isinstance(payload, dict):
        return _error("La solicitud debe ser un objeto JSON.", 400)
    consulta = payload.get("consulta")
    if not isinstance(consulta, str) or not consulta.strip():
        return _error("Escribe una indicación para la IA antes de enviarla.", 422)
    consulta = consulta.strip()
    if len(consulta) > settings.AI_MAX_INPUT_LENGTH:
        return _error(f"La consulta supera el máximo de {settings.AI_MAX_INPUT_LENGTH} caracteres.", 422)
    contexto_recibido = payload.get("contexto")
    if not isinstance(contexto_recibido, dict):
        return _error("Falta el contexto del comunicado.", 422)
    contexto = {}
    for campo in CAMPOS_CONTEXTO:
        valor = contexto_recibido.get(campo, "")
        if not isinstance(valor, str):
            return _error("El contexto del comunicado no es válido.", 422)
        contexto[campo] = valor.strip()
    if sum(len(valor) for valor in contexto.values()) > settings.AI_MAX_CONTEXT_LENGTH:
        return _error("El contenido del comunicado es demasiado extenso para generar una sugerencia.", 422)
    try:
        respuesta = generar_sugerencia(consulta, contexto, request.user.pk)
    except ErrorAsistente as error:
        return _error(error.public_message, error.status)
    return JsonResponse({"success": True, "respuesta": respuesta})
