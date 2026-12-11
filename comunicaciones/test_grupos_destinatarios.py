import json

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Area, Destinatario, GrupoDestinatarios


@override_settings(PORTAL_ACCESO="login", PORTAL_ACCESO_LIBRE=False)
class GruposDestinatariosTests(TestCase):
    def setUp(self):
        self.area = Area.objects.create(nombre="Facturación", nombre_corto="Facturación")
        self.personas = [
            Destinatario.objects.create(
                codigo=f"C1000{i}", nombre=f"Persona {i}", cargo="Analista", area=self.area,
                correo=f"persona{i}@claro.com.pe",
            )
            for i in range(1, 4)
        ]
        User = get_user_model()
        self.admin = User.objects.create_user("C27826", password="prueba", is_staff=True)
        self.normal = User.objects.create_user("C10001", password="prueba")
        self.personas[0].usuario = self.normal
        self.personas[0].save(update_fields=["usuario"])
        self.url = reverse("comunicaciones:crear_grupo_destinatarios")

    def test_administradora_elige_personas_y_crea_grupo(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(
            self.url,
            data=json.dumps({"nombre": "Equipo Mayorista", "miembros": [self.personas[0].pk, self.personas[2].pk]}),
            content_type="application/json",
        )
        self.assertEqual(respuesta.status_code, 201)
        grupo = GrupoDestinatarios.objects.get(nombre="Equipo Mayorista")
        self.assertEqual(set(grupo.miembros.values_list("pk", flat=True)), {self.personas[0].pk, self.personas[2].pk})
        self.assertEqual(grupo.creado_por, self.admin)

    def test_usuario_normal_no_puede_crear_grupos(self):
        self.client.force_login(self.normal)
        respuesta = self.client.post(
            self.url,
            data=json.dumps({"nombre": "No permitido", "miembros": [self.personas[0].pk]}),
            content_type="application/json",
        )
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(GrupoDestinatarios.objects.exists())

    def test_nombre_repetido_y_grupo_vacio_se_rechazan(self):
        GrupoDestinatarios.objects.create(nombre="Equipo Mayorista", creado_por=self.admin)
        self.client.force_login(self.admin)
        repetido = self.client.post(
            self.url,
            data=json.dumps({"nombre": "equipo mayorista", "miembros": [self.personas[0].pk]}),
            content_type="application/json",
        )
        vacio = self.client.post(
            self.url, data=json.dumps({"nombre": "Vacío", "miembros": []}), content_type="application/json"
        )
        self.assertEqual(repetido.status_code, 400)
        self.assertEqual(vacio.status_code, 400)

    def test_boton_agregar_solo_aparece_a_administracion(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("comunicaciones:comunicar")), "Agregar grupo")
        self.client.force_login(self.normal)
        self.assertNotContains(self.client.get(reverse("comunicaciones:comunicar")), "Agregar grupo")

