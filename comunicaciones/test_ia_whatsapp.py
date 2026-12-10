import json
from unittest.mock import patch
from urllib.error import URLError

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .ia_whatsapp import (
    ErrorAsistente,
    TiempoAgotadoAsistente,
    control_consumo,
    generar_sugerencia,
)


CONFIG_IA = dict(
    AI_ASSISTANT_ENABLED=True,
    POWER_AUTOMATE_URL="https://example.logic.azure.com/workflows/test?sig=private",
    AI_MAX_INPUT_LENGTH=100,
    AI_MAX_CONTEXT_LENGTH=1000,
    AI_MAX_RESPONSE_LENGTH=1000,
    AI_REQUEST_TIMEOUT=5,
    AI_RATE_LIMIT_REQUESTS=3,
    AI_RATE_LIMIT_WINDOW=300,
    AI_MAX_CONCURRENT_REQUESTS=2,
    AI_DUPLICATE_CACHE_SECONDS=15,
    AI_ASSISTANT_ALLOWED_GROUPS=set(),
)


@override_settings(**CONFIG_IA)
class SugerenciaWhatsappIATests(TestCase):
    def setUp(self):
        control_consumo.reset()
        self.user = get_user_model().objects.create_user("C27826")
        self.url = reverse("comunicaciones:sugerir_whatsapp_ia")

    def tearDown(self):
        control_consumo.reset()

    def contexto(self):
        return {
            "tipo": "Difusión de documentos",
            "audiencia": "Toda la gerencia",
            "titulo": "Nuevo procedimiento",
            "subtitulo": "Desde diciembre",
            "mensaje": "Revisa el documento antes del viernes.",
            "whatsapp": "📢 Equipo Facturación\n*Nuevo procedimiento*",
        }

    def test_endpoint_exige_sesion_csrf_json_y_consulta(self):
        self.assertEqual(self.client.post(self.url, data="{}", content_type="application/json").status_code, 401)
        secure = Client(enforce_csrf_checks=True)
        secure.force_login(self.user)
        self.assertEqual(secure.post(self.url, data="{}", content_type="application/json").status_code, 403)
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.url, data="{", content_type="application/json").status_code, 400)
        respuesta = self.client.post(
            self.url,
            data=json.dumps({"consulta": "", "contexto": self.contexto()}),
            content_type="application/json",
        )
        self.assertEqual(respuesta.status_code, 422)

    def test_endpoint_devuelve_sugerencia_sin_exponer_url(self):
        self.client.force_login(self.user)
        with patch("comunicaciones.vistas_ia.generar_sugerencia", return_value="Mensaje alternativo") as generar:
            respuesta = self.client.post(
                self.url,
                data=json.dumps({"consulta": "Hazlo más breve", "contexto": self.contexto()}),
                content_type="application/json",
            )
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["respuesta"], "Mensaje alternativo")
        self.assertEqual(generar.call_args.args[0], "Hazlo más breve")
        self.assertNotContains(respuesta, "logic.azure.com")

    def test_grupo_puede_restringir_el_acceso(self):
        self.client.force_login(self.user)
        with override_settings(AI_ASSISTANT_ALLOWED_GROUPS={"Editor"}):
            self.assertEqual(
                self.client.post(
                    self.url,
                    data=json.dumps({"consulta": "Más breve", "contexto": self.contexto()}),
                    content_type="application/json",
                ).status_code,
                403,
            )
            grupo = Group.objects.create(name="Editor")
            self.user.groups.add(grupo)
            with patch("comunicaciones.vistas_ia.generar_sugerencia", return_value="Listo"):
                self.assertEqual(
                    self.client.post(
                        self.url,
                        data=json.dumps({"consulta": "Más breve", "contexto": self.contexto()}),
                        content_type="application/json",
                    ).status_code,
                    200,
                )

    def test_interfaz_conserva_plantilla_habitual_y_agrega_barra_ia(self):
        self.client.force_login(self.user)
        pagina = self.client.get(reverse("comunicaciones:comunicar"))
        self.assertContains(pagina, "Plantilla habitual")
        self.assertContains(pagina, "Enviar a la IA")
        self.assertContains(pagina, "Sugerencia de la IA")
        self.assertNotContains(pagina, "sig=private")

    def test_interfaz_oculta_ia_cuando_esta_deshabilitada(self):
        self.client.force_login(self.user)
        with override_settings(AI_ASSISTANT_ENABLED=False):
            pagina = self.client.get(reverse("comunicaciones:comunicar"))
        self.assertContains(pagina, "Plantilla habitual")
        self.assertNotContains(pagina, "wa-ia-enviar")

    def test_servicio_envia_unicamente_pregunta_y_lee_texto_plano(self):
        class Response:
            status = 200

            def __enter__(self): return self
            def __exit__(self, *args): return None
            def read(self, size): return "📢 Equipo Facturación\n*Mensaje sugerido*".encode("utf-8")

        class Opener:
            def open(self, request, timeout):
                payload = json.loads(request.data.decode("utf-8"))
                self_payload = payload
                assert set(self_payload) == {"pregunta"}
                assert "Portal de Comunicaciones" in self_payload["pregunta"]
                assert "Hazlo más cercano" in self_payload["pregunta"]
                return Response()

        with patch("comunicaciones.ia_whatsapp.build_opener", return_value=Opener()):
            respuesta = generar_sugerencia("Hazlo más cercano", self.contexto(), self.user.pk)
        self.assertIn("Mensaje sugerido", respuesta)

    def test_timeout_limite_y_respuesta_invalida_son_controlados(self):
        class TimeoutOpener:
            def open(self, request, timeout):
                raise URLError(TimeoutError())

        with patch("comunicaciones.ia_whatsapp.build_opener", return_value=TimeoutOpener()):
            with self.assertRaises(TiempoAgotadoAsistente):
                generar_sugerencia("Consulta única", self.contexto(), self.user.pk)

        control_consumo.reset()
        with override_settings(AI_RATE_LIMIT_REQUESTS=1), \
                patch("comunicaciones.ia_whatsapp.build_opener", return_value=TimeoutOpener()):
            with self.assertRaises(ErrorAsistente):
                generar_sugerencia("Primera", self.contexto(), self.user.pk)
            with self.assertRaises(ErrorAsistente) as limitada:
                generar_sugerencia("Segunda", self.contexto(), self.user.pk)
        self.assertEqual(limitada.exception.status, 429)

    def test_error_publico_no_incluye_url_firmada(self):
        self.client.force_login(self.user)
        with patch("comunicaciones.vistas_ia.generar_sugerencia", side_effect=ErrorAsistente):
            respuesta = self.client.post(
                self.url,
                data=json.dumps({"consulta": "Consulta", "contexto": self.contexto()}),
                content_type="application/json",
            )
        self.assertEqual(respuesta.status_code, 502)
        self.assertNotIn("logic.azure.com", respuesta.content.decode())
