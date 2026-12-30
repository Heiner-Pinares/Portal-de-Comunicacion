import json
from base64 import b64decode
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import Area, Comunicacion, Destinatario, Envio, GrupoDestinatarios, Medio, TipoComunicacion, Visualizacion
from .teams import MAX_BYTES_SOLICITUD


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
        self.enterContext(override_settings(TEAMS_CONFIG_DIR=carpeta, MEDIA_ROOT=Path(carpeta) / "media"))
        self.config = Path(carpeta) / f"teams_grupo_{self.grupo.pk}.json"

    def configurar(self, modo=None):
        datos = {"destino": "GFAC / Comunicaciones", "url": self.webhook}
        if modo is not None:
            datos["modo"] = modo
        self.config.write_text(
            json.dumps(datos), encoding="utf-8",
        )

    def lanzar(self, **campos):
        return self.client.post(reverse("comunicaciones:comunicar"), {
            "tipo": self.tipo.pk, "grupo_destinatarios": self.grupo.pk, "area": self.area.pk,
            "titulo": "Mantenimiento", "mensaje": "Detalle del anuncio", "medios": [self.teams.pk],
            **campos,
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
        self.assertEqual([bloque["text"] for bloque in tarjeta["body"]], [c.titulo, c.mensaje])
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
    def test_envia_flyer_dentro_de_la_tarjeta_y_conserva_el_original(self, opener):
        self.configurar()
        with BytesIO() as archivo:
            Image.effect_noise((900, 1200), 90).save(archivo, format="PNG")
            original = archivo.getvalue()
        self.assertGreater(len(original), MAX_BYTES_SOLICITUD)
        cliente_http = opener.return_value
        cliente_http.open.return_value.__enter__.return_value.status = 202
        self.lanzar(flyer=SimpleUploadedFile("flyer.png", original, content_type="image/png"))

        envio = Envio.objects.get(medio=self.teams)
        self.assertIsNotNone(envio.fecha_envio)
        with envio.comunicacion.flyer.open("rb") as guardado:
            self.assertEqual(guardado.read(), original)
        payload = cliente_http.open.call_args.args[0].data
        self.assertLessEqual(len(payload), MAX_BYTES_SOLICITUD)
        cuerpo = json.loads(payload)["attachments"][0]["content"]["body"]
        self.assertEqual([bloque["type"] for bloque in cuerpo], ["TextBlock", "TextBlock", "Image"])
        prefijo, datos = cuerpo[2]["url"].split(",", 1)
        self.assertEqual(prefijo, "data:image/jpeg;base64")
        with Image.open(BytesIO(b64decode(datos, validate=True))) as imagen:
            imagen.load()
            self.assertEqual(imagen.format, "JPEG")
            self.assertAlmostEqual(imagen.width / imagen.height, 900 / 1200, delta=0.01)

    @patch("comunicaciones.teams.build_opener")
    def test_flyer_corrupto_reporta_error_sin_enviar_la_tarjeta_incompleta(self, opener):
        self.configurar()
        self.lanzar(flyer=SimpleUploadedFile("flyer.png", b"\x89PNG\r\n\x1a\n", content_type="image/png"))
        envio = Envio.objects.get(medio=self.teams)
        self.assertEqual(envio.estado, Envio.ERROR)
        self.assertIn("No se pudo leer el flyer para Teams", envio.detalle)
        opener.assert_not_called()

    @patch("comunicaciones.teams.build_opener")
    def test_modo_original_envia_los_bytes_del_flyer_intactos(self, opener):
        self.configurar("original")
        with BytesIO() as archivo:
            Image.effect_noise((1050, 1400), 90).save(archivo, format="PNG")
            original = archivo.getvalue()
        self.assertGreater(len(original), MAX_BYTES_SOLICITUD)
        cliente_http = opener.return_value
        cliente_http.open.return_value.__enter__.return_value.status = 202
        self.lanzar(
            titulo="Mantenimiento <GFAC>", mensaje="Información & detalle\nSegunda línea",
            flyer=SimpleUploadedFile("flyer.png", original, content_type="image/png"),
        )

        envio = Envio.objects.get(medio=self.teams)
        self.assertIsNotNone(envio.fecha_envio)
        mensaje = json.loads(cliente_http.open.call_args.args[0].data)
        cuerpo = mensaje["body"]["content"]
        self.assertIn("Mantenimiento &lt;GFAC&gt;", cuerpo)
        self.assertIn("Información &amp; detalle<br>Segunda línea", cuerpo)
        self.assertIn(envio.comunicacion.get_absolute_url() + "?o=teams", cuerpo)
        flyer = mensaje["hostedContents"][0]
        self.assertEqual(flyer["contentType"], "image/png")
        self.assertIn(f'../hostedContents/{flyer["@microsoft.graph.temporaryId"]}/$value', cuerpo)
        self.assertEqual(b64decode(flyer["contentBytes"], validate=True), original)

    @patch("comunicaciones.teams.MAX_BYTES_ORIGINAL", 70)
    @patch("comunicaciones.teams.build_opener")
    def test_flyer_mayor_al_limite_no_se_reduce_en_modo_original(self, opener):
        self.configurar("original")
        with BytesIO() as archivo:
            Image.new("RGB", (64, 64)).save(archivo, format="JPEG")
            original = archivo.getvalue()
        self.lanzar(flyer=SimpleUploadedFile("flyer.jpg", original, content_type="image/jpeg"))
        envio = Envio.objects.get(medio=self.teams)
        self.assertEqual(envio.estado, Envio.ERROR)
        self.assertIn("supera los 4 MB", envio.detalle)
        opener.assert_not_called()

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
