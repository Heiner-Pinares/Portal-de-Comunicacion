import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Area, Comunicacion, Destinatario, Envio, GrupoDestinatarios, Medio, TipoComunicacion, Visualizacion


@override_settings(PORTAL_ACCESO="login", PORTAL_ACCESO_LIBRE=False, PORTAL_PUBLIC_URL="http://portal.test:8007")
class TeamsTests(TestCase):
    webhook = "https://example.environment.api.powerplatform.com/flows/teams?sig=secreto-prueba"

    @classmethod
    def setUpTestData(cls):
        call_command("cargar_matriz", "--demo", "--sin-excel", verbosity=0)
        cls.autor = get_user_model().objects.create_user("autor")
        cls.otro = get_user_model().objects.create_user("lector")
        cls.grupo = GrupoDestinatarios.objects.create(nombre="Control y Mejoras")
        cls.persona = Destinatario.objects.filter(activo=True).first()
        cls.persona.usuario = cls.otro
        cls.persona.save(update_fields=["usuario"])
        cls.grupo.miembros.add(cls.persona)
        cls.teams = Medio.objects.get(codigo=Medio.TEAMS)
        cls.tipo = TipoComunicacion.objects.get(tema="Cortes y mantenimiento de sistemas")
        cls.area = Area.objects.first()

    def setUp(self):
        self.client.force_login(self.autor)
        carpeta = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(TEAMS_CONFIG_DIR=carpeta))
        self.config = Path(carpeta) / f"teams_grupo_{self.grupo.pk}.json"

    def configurar(self):
        self.config.write_text(
            json.dumps({"destino": "GFAC / Comunicaciones", "url": self.webhook}), encoding="utf-8",
        )

    def lanzar(self):
        return self.client.post(reverse("comunicaciones:comunicar"), {
            "tipo": self.tipo.pk, "grupo_destinatarios": self.grupo.pk, "area": self.area.pk,
            "titulo": "Mantenimiento", "mensaje": "Detalle del anuncio", "medios": [self.teams.pk],
        })

    @patch("comunicaciones.teams.build_opener")
    def test_lanzar_tarjeta_y_confirmar_despues_de_verla(self, opener):
        self.configurar()
        pagina = self.client.get(reverse("comunicaciones:comunicar"))
        self.assertContains(pagina, "GFAC / Comunicaciones")
        self.assertNotContains(pagina, self.webhook)
        cliente_http = opener.return_value
        cliente_http.open.return_value.__enter__.return_value.status = 202
        r = self.lanzar()
        envio = Envio.objects.get(medio=self.teams)
        c = envio.comunicacion
        self.assertRedirects(r, reverse("comunicaciones:lanzada", args=[c.pk]))
        self.assertEqual(envio.estado, Envio.PENDIENTE)
        self.assertIsNotNone(envio.fecha_envio)
        self.assertIn("Flujo aceptado", envio.detalle)
        self.assertEqual(c.recepciones.get().recibio_por, "Teams")
        self.assertFalse(c.recepciones.get().recibido)
        cliente_http.open.assert_called_once()
        peticion = cliente_http.open.call_args.args[0]
        self.assertEqual((peticion.get_method(), peticion.full_url), ("POST", self.webhook))
        contenido = json.loads(peticion.data)
        self.assertEqual(contenido["type"], "message")
        tarjeta = contenido["attachments"][0]["content"]
        self.assertEqual(tarjeta["body"][1]["text"], c.titulo)
        enlace = c.get_absolute_url() + "?o=teams"
        self.assertEqual(tarjeta["actions"][0]["url"], "http://portal.test:8007" + enlace)
        confirmar = reverse("comunicaciones:confirmar_teams", args=[c.pk])

        lector = self.client_class()
        lector.force_login(self.otro)
        self.assertEqual(lector.post(confirmar).status_code, 404)
        self.assertEqual(lector.get(enlace).status_code, 200)
        self.assertEqual(c.visualizaciones.get().origen, Visualizacion.TEAMS)
        self.assertEqual(self.client.post(confirmar).status_code, 302)
        envio.refresh_from_db()
        self.assertEqual(envio.estado, Envio.ENVIADO)

    @patch("comunicaciones.teams.build_opener")
    def test_envio_rechazado_sin_mostrar_el_secreto(self, opener):
        self.configurar()
        error = HTTPError(self.webhook, 403, "Rechazado", {}, None)
        opener.return_value.open.side_effect = error
        r = self.lanzar()
        envio = Envio.objects.get(medio=self.teams)
        self.assertEqual(envio.estado, Envio.ERROR)
        self.assertIsNone(envio.fecha_envio)
        self.assertIn("HTTP 403", envio.detalle)
        pagina = self.client.get(r.url)
        self.assertNotContains(pagina, self.webhook)
        self.assertNotContains(pagina, "Ya está publicado en Teams")

    @patch("comunicaciones.teams.build_opener")
    def test_grupo_sin_flujo_no_lanza_comunicado(self, opener):
        self.assertContains(self.lanzar(), "no tiene un canal o chat de Teams configurado")
        self.assertFalse(Comunicacion.objects.filter(titulo="Mantenimiento").exists())
        opener.assert_not_called()
