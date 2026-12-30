from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook

from .models import Area, Comunicacion, Destinatario, Envio, Medio, TipoComunicacion, Visualizacion


@override_settings(PORTAL_ACCESO="login", PORTAL_ACCESO_LIBRE=False)
class BorrarComunicacionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("cargar_matriz", "--demo", "--sin-excel", verbosity=0)
        User = get_user_model()
        cls.admin = User.objects.create_user("admin_borrado", is_staff=True, is_superuser=True)
        cls.autor = User.objects.create_user("autor_borrado")
        cls.comunicacion = Comunicacion.objects.create(
            titulo="Comunicado para la prueba de borrado", mensaje="Detalle", urgente=True,
            tipo=TipoComunicacion.objects.first(), area=Area.objects.first(), lanzado_por=cls.autor,
            lanzado_por_nombre="Autor",
        )
        cls.recepcion = cls.comunicacion.recepciones.create(
            destinatario=Destinatario.objects.first(), recibio_por="PARA",
        )
        for codigo in (Medio.LANDING, Medio.WHATSAPP, Medio.TEAMS):
            cls.comunicacion.envios.create(medio=Medio.objects.get(codigo=codigo))
        cls.comunicacion.visualizaciones.create(visitante="lector")

    def setUp(self):
        self.historico = reverse("comunicaciones:historico")
        self.borrar = reverse("comunicaciones:borrar_comunicacion", args=[self.comunicacion.pk])

    def test_confirmacion_borra_del_portal_y_se_puede_restaurar(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.admin)
        self.assertContains(cliente.get(self.historico), self.borrar)
        self.assertContains(cliente.get(self.historico + "?vista=tabla"), self.borrar)
        self.assertContains(cliente.get(self.borrar), self.comunicacion.titulo)
        self.comunicacion.refresh_from_db()
        self.assertIsNone(self.comunicacion.borrada_en)
        self.assertEqual(cliente.post(self.borrar).status_code, 403)

        token = cliente.cookies["csrftoken"].value
        self.assertRedirects(cliente.post(self.borrar, {"csrfmiddlewaretoken": token}), self.historico)
        self.comunicacion.refresh_from_db()
        self.assertEqual(self.comunicacion.borrada_por, self.admin)
        self.assertIsNotNone(self.comunicacion.borrada_en)
        self.assertEqual(self.comunicacion.envios.count(), 3)
        self.assertEqual(self.comunicacion.visualizaciones.count(), 1)
        for modo in ("", "?vista=tabla"):
            r = cliente.get(self.historico + modo)
            self.assertNotContains(r, self.comunicacion.titulo)
        for ruta in ("detalle", "lanzada", "archivo_flyer", "exportar_detalle"):
            self.assertEqual(cliente.get(reverse(f"comunicaciones:{ruta}", args=[self.comunicacion.pk])).status_code,
                             404, ruta)
        self.assertEqual(cliente.get(self.recepcion.get_enlace_seguimiento()).status_code, 404)
        for ruta in ("recordar", "marcar_landing", "marcar_whatsapp", "confirmar_teams"):
            respuesta = cliente.post(reverse(f"comunicaciones:{ruta}", args=[self.comunicacion.pk]),
                                     {"csrfmiddlewaretoken": token})
            self.assertEqual(respuesta.status_code, 404, ruta)
        self.assertEqual(self.comunicacion.envios.filter(estado=Envio.PENDIENTE).count(), 3)

        reporte = cliente.get(reverse("comunicaciones:exportar_historico"))
        hoja = load_workbook(BytesIO(reporte.content)).active
        self.assertNotIn(self.comunicacion.titulo, [fila[5] for fila in hoja.values])

        pagina_admin = reverse("admin:comunicaciones_comunicacion_changelist")
        self.assertRedirects(cliente.post(pagina_admin, {
            "action": "restaurar_comunicaciones", "_selected_action": self.comunicacion.pk,
            "index": 0, "csrfmiddlewaretoken": token,
        }), pagina_admin)
        self.assertContains(cliente.get(self.historico), self.comunicacion.titulo)
        self.assertEqual(cliente.get(self.comunicacion.get_absolute_url()).status_code, 200)

    def test_autor_y_visitante_libre_no_pueden_borrar(self):
        self.client.force_login(self.autor)
        self.assertNotContains(self.client.get(self.historico), self.borrar)
        self.assertEqual(self.client.get(self.borrar).status_code, 403)
        self.assertEqual(self.client.post(self.borrar).status_code, 403)
        with override_settings(PORTAL_ACCESO="libre", PORTAL_ACCESO_LIBRE=True):
            visitante = self.client_class()
            self.assertNotContains(visitante.get(self.historico), self.borrar)
            self.assertEqual(visitante.post(self.borrar).status_code, 403)
        self.comunicacion.refresh_from_db()
        self.assertIsNone(self.comunicacion.borrada_en)
