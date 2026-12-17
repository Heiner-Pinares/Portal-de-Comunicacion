import unittest
import tempfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Area, Comunicacion, DatosMatriz, Destinatario, Envio, GrupoDestinatarios, Medio, TipoComunicacion

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7V\xbd\xfa\x00\x00\x00\x00IEND\xaeB`\x82")


@override_settings(PORTAL_ACCESO="libre", PORTAL_ACCESO_LIBRE=True)
@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class FlujoPortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("cargar_matriz", "--demo", "--sin-excel", verbosity=0)

    def setUp(self):
        self.cambio_sgc = TipoComunicacion.objects.get(tema="Cambios en el SGC y en los procesos")
        self.grupo = GrupoDestinatarios.objects.create(nombre="Equipo de prueba")
        self.grupo.miembros.set(Destinatario.objects.filter(activo=True))

    def _lanzar(self, tipo, medios, grupo=None, **extra):
        datos = {"tipo": tipo.pk, "grupo_destinatarios": (grupo or self.grupo).pk,
                 "area": Area.objects.first().pk, "titulo": "Prueba",
                 "lanzado_por_nombre": "Persona de prueba",
                 "mensaje": "Mensaje de prueba", "medios": [m.pk for m in medios]}
        datos.update(extra)
        return self.client.post(reverse("comunicaciones:comunicar"), datos)

    def test_acceso_libre_sin_login(self):
        r = self.client.get(reverse("comunicaciones:comunicar"))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Salir")

    @override_settings(PORTAL_ACCESO_LIBRE=False)
    def test_con_login_activado_pide_ingreso(self):
        r = self.client.get(reverse("comunicaciones:comunicar"))
        self.assertEqual(r.status_code, 302)

    def test_nombre_obligatorio(self):
        r = self._lanzar(self.cambio_sgc, list(self.cambio_sgc.medios.all()), lanzado_por_nombre="")
        self.assertContains(r, "Escribe tu nombre")

    def test_paginas_cargan(self):
        for nombre in ("comunicar", "historico", "matriz"):
            self.assertEqual(self.client.get(reverse(f"comunicaciones:{nombre}")).status_code, 200, nombre)
        self.assertContains(self.client.get(reverse("comunicaciones:historico") + "?vista=tabla"), "Lo vieron")

    def test_lanzar_completo(self):
        medios = list(self.cambio_sgc.medios.all())
        flyer = SimpleUploadedFile("flyer.png", PNG, content_type="image/png")
        texto_wa = "📢 Equipo Facturación\n*Cambio*\n🔗 [enlace al comunicado en la Landing Page]"
        carpeta = Path(tempfile.mkdtemp())
        password, known_hosts = carpeta / "password.txt", carpeta / "known_hosts"
        password.write_text("secreto-prueba", encoding="utf-8")
        known_hosts.write_text("host ssh-ed25519 AAAA", encoding="utf-8")
        with override_settings(
            CORREO_ENABLED=True, CORREO_SSH_HOST="correo.interno", CORREO_SSH_USER="portal",
            CORREO_SSH_PASSWORD_FILE=str(password), CORREO_SSH_KNOWN_HOSTS=str(known_hosts),
            CORREO_REMITENTE_EMAIL="portal@claro.com.pe", PORTAL_PUBLIC_URL="https://portal.test",
        ), patch("comunicaciones.correo_corporativo.CorreoCorporativoService._enviar_sendmail", return_value=0) as enviar:
            r = self._lanzar(self.cambio_sgc, medios, flyer=flyer, mensaje_whatsapp=texto_wa)
        c = Comunicacion.objects.latest("fecha")
        self.assertRedirects(r, reverse("comunicaciones:lanzada", args=[c.pk]))
        personas = Destinatario.objects.filter(activo=True).count()
        self.assertEqual(c.recepciones.count(), personas)
        enviar.assert_called_once()
        mensaje = enviar.call_args.args[0]
        self.assertEqual(len(list(mensaje.iter_attachments())), 1)
        self.assertTrue(any(p.get_content_type() == "text/html" for p in mensaje.walk()))
        self.assertEqual(len(enviar.call_args.args[1]), personas)
        self.assertEqual(c.envios.get(medio__codigo=Medio.CORREO).estado, Envio.ENVIADO)
        self.assertEqual(c.envios.get(medio__codigo=Medio.WHATSAPP).estado, Envio.PENDIENTE)

        pagina = self.client.get(reverse("comunicaciones:lanzada", args=[c.pk]))
        self.assertContains(pagina, "Copiar mensaje")
        self.assertNotContains(pagina, "wa.me")
        self.assertNotContains(pagina, "[enlace al comunicado")  # el enlace real reemplaza la marca

        self.client.post(reverse("comunicaciones:marcar_whatsapp", args=[c.pk]))
        if c.envios.filter(medio__codigo=Medio.LANDING).exists():
            self.assertFalse(Comunicacion.objects.get(pk=c.pk).completa)  # falta subirlo a SharePoint
            self.client.post(reverse("comunicaciones:marcar_landing", args=[c.pk]))
        self.assertTrue(Comunicacion.objects.get(pk=c.pk).completa)

    def test_grupo_restringe_destinatarios_y_visibilidad(self):
        tipo = TipoComunicacion.objects.get(tema="Cambios en regulaciones legales")
        grupo = GrupoDestinatarios.objects.create(nombre="Jefaturas elegidas")
        grupo.miembros.set(Destinatario.objects.filter(es_jefatura=True))
        self._lanzar(tipo, list(tipo.medios.all()), grupo=grupo)
        c = Comunicacion.objects.latest("fecha")
        self.assertEqual(c.recepciones.count(), Destinatario.objects.filter(es_jefatura=True).count())
        # Un colaborador que no es jefatura no la ve
        u = get_user_model().objects.create_user("analista", password="x12345678!")
        analista = Destinatario.objects.filter(es_jefatura=False).first()
        analista.usuario = u
        analista.save()
        self.client.logout()
        self.client.login(username="analista", password="x12345678!")
        self.assertEqual(self.client.get(c.get_absolute_url()).status_code, 404)

    def test_medio_fuera_de_matriz(self):
        tipo = TipoComunicacion.objects.get(tema="Cortes y mantenimiento de sistemas")  # solo correo
        r = self._lanzar(tipo, list(Medio.objects.all()))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "La matriz no permite")

    def test_lo_vio_y_recordatorio(self):
        self._lanzar(self.cambio_sgc, [Medio.objects.get(codigo=Medio.CORREO)])
        c = Comunicacion.objects.latest("fecha")
        rec = c.recepciones.first()
        self.client.get(reverse("comunicaciones:abrir", args=[rec.token]))
        rec.refresh_from_db()
        self.assertIsNotNone(rec.visto_en)
        self.assertEqual(c.recepciones.filter(visto_en__isnull=False).count(), 1)
        with patch("comunicaciones.servicios.CorreoCorporativoService.enviar_recordatorio") as enviar:
            self.client.post(reverse("comunicaciones:recordar", args=[c.pk]))
        self.assertEqual(enviar.call_count, c.recepciones.count() - 1)
        self.assertEqual(c.recepciones.filter(recordatorios=1).count(), c.recepciones.count() - 1)

    def test_vistas_sin_login(self):
        flyer = SimpleUploadedFile("flyer.png", PNG, content_type="image/png")
        self._lanzar(self.cambio_sgc, [Medio.objects.get(codigo=Medio.LANDING)], flyer=flyer)
        c = Comunicacion.objects.latest("fecha")
        # Quien la lanzó no suma vistas
        self.client.get(c.get_absolute_url())
        self.assertEqual(c.visualizaciones.count(), 0)
        # Otra persona llega desde WhatsApp, deja su nombre y abre el flyer
        otra = self.client_class()
        r = otra.get(c.get_absolute_url() + "?o=wa")
        self.assertContains(r, "¿Quién eres?")
        self.assertContains(r, reverse("comunicaciones:archivo_flyer", args=[c.pk]))
        self.assertNotContains(r, "Ver flyer completo")
        otra.get(c.get_absolute_url())
        otra.post(reverse("comunicaciones:soy", args=[c.pk]), {"nombre": "Ana Pérez"})
        archivo = otra.get(reverse("comunicaciones:archivo_flyer", args=[c.pk]))
        self.assertEqual(archivo.status_code, 200)
        self.assertEqual(archivo["Content-Type"], "image/png")
        self.assertEqual(b"".join(archivo.streaming_content), PNG)
        v = c.visualizaciones.get()
        self.assertEqual((v.nombre, v.origen, v.veces, v.abrio_flyer), ("Ana Pérez", "WHATSAPP", 2, True))
        self.assertNotContains(otra.get(c.get_absolute_url()), "¿Quién eres?")
        self.assertContains(self.client.get(reverse("comunicaciones:historico")), "1 abrió el flyer")

    def test_landing_manual_descargar_y_confirmar(self):
        flyer = SimpleUploadedFile("mi flyer.png", PNG, content_type="image/png")
        r = self._lanzar(self.cambio_sgc, [Medio.objects.get(codigo=Medio.LANDING)], flyer=flyer, titulo="Aviso: nuevo")
        c = Comunicacion.objects.latest("fecha")
        envio = c.envios.get()
        self.assertEqual(envio.estado, Envio.PENDIENTE)
        pagina = self.client.get(reverse("comunicaciones:lanzada", args=[c.pk]))
        self.assertContains(pagina, "Abrir carpeta de SharePoint")
        self.assertContains(pagina, "7%2E4%20Comunicaci")
        archivo = self.client.get(reverse("comunicaciones:archivo_sharepoint", args=[c.pk]))
        self.assertEqual(b"".join(archivo), PNG)
        self.assertIn("Aviso nuevo.png", archivo["Content-Disposition"])
        self.client.post(reverse("comunicaciones:marcar_landing", args=[c.pk]))
        envio.refresh_from_db()
        self.assertEqual(envio.estado, Envio.ENVIADO)
        self.assertNotContains(self.client.get(reverse("comunicaciones:lanzada", args=[c.pk])), "Ya lo subí")

    def test_flyer_solo_png_o_jpg(self):
        landing = [Medio.objects.get(codigo=Medio.LANDING)]
        antes = Comunicacion.objects.count()
        r = self._lanzar(self.cambio_sgc, landing, titulo="Sin flyer")
        self.assertContains(r, "sube el flyer en PNG o JPG")
        for nombre, contenido in [("flyer.pdf", b"%PDF-1.4"), ("flyer.png", b"GIF89a....."), ("flyer.gif", PNG)]:
            r = self._lanzar(self.cambio_sgc, landing, flyer=SimpleUploadedFile(nombre, contenido))
            self.assertContains(r, "debe ser una imagen PNG o JPG")
        self.assertEqual(Comunicacion.objects.count(), antes)
        jpg = b"\xff\xd8\xff\xe0" + b"0" * 20
        self._lanzar(self.cambio_sgc, landing, flyer=SimpleUploadedFile("flyer.JPEG", jpg))
        self.assertEqual(Comunicacion.objects.count(), antes + 1)

    def test_landing_en_biblioteca_sincronizada(self):
        import tempfile
        landing = [Medio.objects.get(codigo=Medio.LANDING)]
        with tempfile.TemporaryDirectory() as carpeta, \
                override_settings(SHAREPOINT_MODO="carpeta", SHAREPOINT_CARPETA=carpeta):
            flyer = SimpleUploadedFile("flyer.png", PNG, content_type="image/png")
            self._lanzar(self.cambio_sgc, landing, flyer=flyer, titulo="Nuevo: procedimiento? v2/2026")
            envio = Comunicacion.objects.latest("fecha").envios.get()
            self.assertEqual(envio.estado, Envio.ENVIADO)
            png = list(Path(carpeta).glob("*.png"))
            self.assertEqual(len(png), 1)
            self.assertNotRegex(png[0].name, r'[?/:]')
            self.assertEqual(png[0].read_bytes(), PNG)
        with override_settings(SHAREPOINT_MODO="carpeta", SHAREPOINT_CARPETA="/no/existe"):
            self._lanzar(self.cambio_sgc, landing, titulo="Carpeta mal puesta",
                         flyer=SimpleUploadedFile("flyer.png", PNG, content_type="image/png"))
            self.assertEqual(Comunicacion.objects.latest("fecha").envios.get().estado, Envio.ERROR)

    @override_settings(PORTAL_ACCESO="windows", PORTAL_ADMINS=["ctapia"])
    def test_cuenta_windows_sin_escribir_nombre(self):
        self._lanzar(self.cambio_sgc, [Medio.objects.get(codigo=Medio.LANDING)],
                     flyer=SimpleUploadedFile("flyer.png", PNG, content_type="image/png"))
        c = Comunicacion.objects.latest("fecha")
        persona = Destinatario.objects.get(correo="persona05@ejemplo.com")
        otra = self.client_class(REMOTE_USER="CLARO\\persona05")
        r = otra.get(c.get_absolute_url())
        self.assertNotContains(r, "¿Quién eres?")
        v = c.visualizaciones.get()
        self.assertEqual((v.nombre, v.destinatario), (persona.nombre, persona))
        # Al comunicar, el nombre sale de la cuenta y no se puede cambiar
        r = otra.get(reverse("comunicaciones:comunicar"))
        self.assertContains(r, f'value="{persona.nombre}"')
        self.assertContains(r, "readonly")
        # Una cuenta en PORTAL_ADMINS entra como administradora
        admin = self.client_class(REMOTE_USER="CLARO\\ctapia")
        self.assertEqual(admin.get("/admin/").status_code, 200)

    def test_exportaciones(self):
        c = Comunicacion.objects.first()
        for url in (reverse("comunicaciones:exportar_historico"), reverse("comunicaciones:exportar_matriz"),
                    reverse("comunicaciones:exportar_detalle", args=[c.pk])):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertTrue(r.content.startswith(b"PK"))

    def test_plantilla_flyer_prellenada(self):
        from pptx import Presentation
        r = self.client.get(reverse("comunicaciones:plantilla_flyer")
                            + "?titulo=Auditoría interna&cuerpo=Del 18 al 20&subtitulo=Planificación&frase=Juntos")
        self.assertEqual(r.status_code, 200)
        textos = []
        def recorrer(formas):
            for f in formas:
                if f.shape_type == 6:
                    recorrer(f.shapes)
                elif f.has_text_frame:
                    textos.append(f.text_frame.text)
        recorrer(Presentation(BytesIO(r.content)).slides[0].shapes)
        self.assertIn("Auditoría interna", textos)
        self.assertIn("Del 18 al 20", textos)
        self.assertIn("Planificación", textos)
        self.assertIn("JUNTOS", textos)
        for guia in ("TITULO", "SUBTITULO", "FRASE MOTIVADORA"):
            self.assertNotIn(guia, textos)


EXCEL_OFICIAL = sorted(Path(__file__).resolve().parents[1].glob("GFAC-MAT-*.xlsx"))


@override_settings(PORTAL_ACCESO="libre", PORTAL_ACCESO_LIBRE=True)
@unittest.skipUnless(EXCEL_OFICIAL, "No está el Excel oficial de la matriz en la carpeta del proyecto")
class ImportarMatrizTests(TestCase):
    def test_importa_excel_oficial(self):
        call_command("cargar_matriz", "--sin-excel", verbosity=0)
        call_command("importar_matriz", str(EXCEL_OFICIAL[-1]), verbosity=0)
        d = DatosMatriz.vigente()
        self.assertEqual(d.codigo, "GFAC-MAT-003")
        self.assertEqual(len(d.medios), 9)
        self.assertEqual(TipoComunicacion.objects.count(), 22)  # todas las filas calzan con las existentes
        org = TipoComunicacion.objects.get(clave="organizacion")
        self.assertEqual(org.tema_oficial, "Otras comunicaciones")
        self.assertEqual(sorted(m.codigo for m in org.medios.all()), ["CORREO", "WHATSAPP"])
        self.assertEqual(TipoComunicacion.objects.get(clave="oferta").audiencia_sugerida, "JEFATURAS")
        self.assertEqual(TipoComunicacion.objects.get(clave="desempeno").medios.count(), 0)
        self.assertTrue(self.client.get(reverse("comunicaciones:exportar_matriz")).content.startswith(b"PK"))
        pagina = self.client.get(reverse("comunicaciones:matriz"))
        self.assertContains(pagina, "Otras comunicaciones")
        self.assertContains(pagina, "Medios de comunicación de la matriz")
        self.assertContains(pagina, "Versión 2.0 · 19/08/2026")


@override_settings(PORTAL_ACCESO="libre", PORTAL_ACCESO_LIBRE=True)
class ImportarPersonasTests(TestCase):
    def _excel(self, filas):
        import tempfile
        from openpyxl import Workbook
        wb = Workbook()
        wb.active.append(["CC", "Nombre", "Unidad Organizativa", "Posición"])
        for f in filas:
            wb.active.append(f)
        ruta = Path(tempfile.mkdtemp()) / "Puestos prueba.xlsx"
        wb.save(ruta)
        return ruta

    def test_importa_y_reconoce_jefaturas(self):
        call_command("cargar_matriz", "--sin-excel", verbosity=0)
        ruta = self._excel([
            ["C10281", "CARLOS VICENTE FARFAN ACHAMISO", "Facturación a Clientes", "Gerente de Facturación a Clientes"],
            ["C15961", "CHRISTHIAN DE PAUL EXEQUIAS TAPIA AUQUI", "Control y Mejoras de Facturación", "Especialista Calidad Facturac. Clientes"],
            ["C28009", "Ariel Juan de dios Atao Vila", "Soporte Operativo Post Facturación", "Practicante Soporte Oper. Post Facturación"],
        ])
        call_command("importar_personas", str(ruta), verbosity=0)
        self.assertEqual(Destinatario.objects.count(), 3)
        gerente = Destinatario.objects.get(codigo="C10281")
        self.assertEqual(gerente.nombre, "Carlos Vicente Farfan Achamiso")
        self.assertTrue(gerente.es_jefatura)
        self.assertEqual(Destinatario.objects.get(codigo="C15961").nombre, "Christhian de Paul Exequias Tapia Auqui")
        self.assertFalse(Destinatario.objects.get(codigo="C15961").es_jefatura)
        self.assertEqual(Destinatario.objects.get(codigo="C28009").area.nombre_corto, "Soporte Post Facturación")
        # Una nueva versión sin una persona la deja inactiva
        call_command("importar_personas", str(self._excel([
            ["C10281", "CARLOS VICENTE FARFAN ACHAMISO", "Facturación a Clientes", "Gerente de Facturación a Clientes"]])),
            verbosity=0)
        self.assertEqual(Destinatario.objects.filter(activo=True).count(), 1)

    @override_settings(PORTAL_ACCESO="windows", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_cuenta_por_codigo_y_correo_personal(self):
        call_command("cargar_matriz", "--sin-excel", verbosity=0)
        call_command("importar_personas", str(self._excel([
            ["C28134", "Alessandra Michelle Lopez Hernandez", "Control y Mejoras de Facturación", "Practicante"],
            ["C12160", "DANIEL ALEJANDRO HIGA KAWANISHI", "Control y Mejoras de Facturación", "Jefe de Control y Mejoras de Facturación"]])),
            verbosity=0)
        grupo = GrupoDestinatarios.objects.create(nombre="Personas importadas")
        grupo.miembros.set(Destinatario.objects.filter(activo=True))
        cliente = self.client_class(REMOTE_USER="CLARO\\c28134")
        tipo = TipoComunicacion.objects.get(clave="cortes")  # solo correo
        cliente.post(reverse("comunicaciones:comunicar"), {
            "tipo": tipo.pk, "grupo_destinatarios": grupo.pk, "area": Area.objects.first().pk, "titulo": "Corte",
            "mensaje": "Sábado", "medios": [m.pk for m in tipo.medios.all()]})
        c = Comunicacion.objects.latest("fecha")
        self.assertEqual(c.lanzado_por_nombre, "Alessandra Michelle Lopez Hernandez")
        self.assertEqual(c.recepciones.count(), 2)
        self.assertTrue(all(r.destinatario.correo.endswith("@claro.com.pe") for r in c.recepciones.all()))
        self.assertEqual(c.envios.get(medio__codigo=Medio.CORREO).estado, Envio.ERROR)


@override_settings(PORTAL_ACCESO="libre", PORTAL_ACCESO_LIBRE=True)
@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", PORTAL_ADMIN_CODIGOS=["C28134"])
class IdentificacionPorIPTests(TestCase):
    def setUp(self):
        import tempfile
        from openpyxl import Workbook
        call_command("cargar_matriz", "--sin-excel", verbosity=0)
        wb = Workbook()
        wb.active.append(["CC", "Nombre", "Unidad Organizativa", "Posición", "IP"])
        wb.active.append(["C28134", "Alessandra Michelle Lopez Hernandez", "Control y Mejoras de Facturación", "Practicante", "10.20.0.11"])
        wb.active.append(["C14406", "ANTOINETTE CALMETT CASTILLO", "Soporte Operativo Post Facturación", "Analista", "10.20.0.12"])
        wb.active.append(["C13182", "BIANCA ESTEFANIA GONZALES EFFIO", "Soporte Operativo Post Facturación", "Analista", None])
        ruta = Path(tempfile.mkdtemp()) / "Puestos.xlsx"
        wb.save(ruta)
        call_command("importar_personas", str(ruta), verbosity=0)
        self.grupo = GrupoDestinatarios.objects.create(nombre="Equipo identificado")
        self.grupo.miembros.set(Destinatario.objects.filter(activo=True))
        tipo = TipoComunicacion.objects.get(clave="difusion")
        self.client.post(reverse("comunicaciones:comunicar"), {
            "tipo": tipo.pk, "grupo_destinatarios": self.grupo.pk, "area": Area.objects.first().pk, "titulo": "Nueva versión",
            "mensaje": "Texto", "lanzado_por_nombre": "Equipo", "medios": [Medio.objects.get(codigo=Medio.CORREO).pk]})
        self.c = Comunicacion.objects.latest("fecha")

    def test_correo_armado_con_el_codigo(self):
        self.assertEqual(Destinatario.objects.get(codigo="C13182").correo, "C13182@claro.com.pe")
        self.assertEqual(self.c.recepciones.count(), 3)
        self.assertEqual(self.c.recepciones.filter(recibio_por="Correo (Para)").count(), 3)

    def test_reconoce_por_ip_sin_preguntar(self):
        antoinette = self.client_class(REMOTE_ADDR="10.20.0.12")
        r = antoinette.get(self.c.get_absolute_url())
        self.assertNotContains(r, "¿Quién eres?")
        self.assertContains(r, "Antoinette Calmett Castillo")  # pie con el equipo reconocido
        v = self.c.visualizaciones.get()
        self.assertEqual((v.nombre, v.ip), ("Antoinette Calmett Castillo", "10.20.0.12"))
        self.assertIsNotNone(self.c.recepciones.get(destinatario__codigo="C14406").visto_en)

    def test_ip_nueva_se_aprende_al_elegir_el_nombre(self):
        bianca = Destinatario.objects.get(codigo="C13182")
        otra = self.client_class(REMOTE_ADDR="10.20.0.30")
        self.assertContains(otra.get(self.c.get_absolute_url()), "¿Quién eres?")
        otra.post(reverse("comunicaciones:soy", args=[self.c.pk]), {"persona": bianca.pk})
        bianca.refresh_from_db()
        self.assertEqual(bianca.ip, "10.20.0.30")
        self.assertEqual(self.c.visualizaciones.get().destinatario, bianca)
        # Desde otro navegador de la misma laptop ya no pregunta
        self.assertNotContains(self.client_class(REMOTE_ADDR="10.20.0.30").get(self.c.get_absolute_url()), "¿Quién eres?")

    def test_administracion_solo_desde_ip_de_administradora(self):
        self.assertEqual(self.client_class(REMOTE_ADDR="10.20.0.12").get("/admin/").status_code, 403)
        self.assertNotContains(self.client_class(REMOTE_ADDR="10.20.0.12").get("/"), "Usuarios</a>")
        admin = self.client_class(REMOTE_ADDR="10.20.0.11")
        self.assertContains(admin.get("/"), "Usuarios</a>")
        self.assertEqual(admin.get("/admin/").status_code, 200)
        # Elegir el nombre de una administradora desde otra IP no le da acceso
        intruso = self.client_class(REMOTE_ADDR="10.20.0.99")
        ale = Destinatario.objects.get(codigo="C28134")
        ale.ip = None
        ale.save()
        intruso.post(reverse("comunicaciones:soy", args=[self.c.pk]), {"persona": ale.pk})
        ale.refresh_from_db()
        self.assertIsNone(ale.ip)
        self.assertEqual(intruso.get("/admin/").status_code, 403)


@override_settings(PORTAL_ACCESO="login", PORTAL_ACCESO_LIBRE=False,
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class InicioSesionYUsuariosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        import tempfile
        from openpyxl import Workbook
        call_command("cargar_matriz", "--sin-excel", verbosity=0)
        wb = Workbook()
        wb.active.append(["CC", "Nombre", "Unidad Organizativa", "Posición"])
        for fila in [
            ["C10281", "CARLOS VICENTE FARFAN ACHAMISO", "Facturación a Clientes", "Gerente de Facturación a Clientes"],
            ["C26977", "CARLOS EDUARDO FARFAN CASTRO", "Facturación a Clientes", "Jefe de Facturación a Clientes"],
            ["C12160", "DANIEL ALEJANDRO HIGA KAWANISHI", "Control y Mejoras de Facturación", "Jefe de Control y Mejoras de Facturación"],
            ["C28134", "Alessandra Michelle Lopez Hernandez", "Control y Mejoras de Facturación", "Practicante Control y Mejoras de Facturac."],
            ["C14406", "ANTOINETTE CALMETT CASTILLO", "Facturación a Clientes", "Analista Facturación"],
        ]:
            wb.active.append(fila)
        ruta = Path(tempfile.mkdtemp()) / "Puestos.xlsx"
        wb.save(ruta)
        call_command("importar_personas", str(ruta), verbosity=0)
        call_command("crear_superusuario", "--password", "Clave-Super-2026", verbosity=0)
        cls.grupo = GrupoDestinatarios.objects.create(nombre="Equipo de inicio de sesión")
        cls.grupo.miembros.set(Destinatario.objects.filter(activo=True))

    def _entrar(self, usuario, clave):
        return self.client.post(reverse("login"), {"username": usuario, "password": clave}, follow=True)

    def test_sesion_del_modo_libre_se_cierra(self):
        from .middleware import usuario_portal
        self.client.force_login(usuario_portal())  # quedó abierta cuando el portal estaba en modo libre
        r = self.client.get(reverse("comunicaciones:comunicar"))
        self.assertRedirects(r, reverse("login") + "?next=/")
        r = self.client.get(reverse("comunicaciones:usuarios"))
        self.assertEqual(r.status_code, 302)

    def test_superusuario_ve_su_perfil_y_salir(self):
        r = self._entrar("superusuario", "Clave-Super-2026")
        self.assertContains(r, "Administración del portal")
        self.assertContains(r, "Salir")
        self.client.post(reverse("logout"))
        self.assertRedirects(self.client.get(reverse("comunicaciones:comunicar")), reverse("login") + "?next=/")

    def test_pide_iniciar_sesion(self):
        r = self.client.get(reverse("comunicaciones:comunicar"))
        self.assertRedirects(r, reverse("login") + "?next=/")
        self.assertContains(self.client.get(reverse("login")), "Inicia sesión")

    def test_usuario_nombre_apellido_y_clave_codigo(self):
        User = get_user_model()
        self.assertTrue(User.objects.filter(username="alessandra.lopez").exists())
        self.assertTrue(User.objects.filter(username="antoinette.calmett").exists())
        # Dos personas con el mismo nombre y apellido: la segunda lleva la inicial del segundo apellido
        self.assertEqual(sorted(User.objects.filter(username__startswith="carlos.").values_list("username", flat=True)),
                         ["carlos.farfan", "carlos.farfanc"])
        r = self._entrar("antoinette.calmett", "c14406")  # la contraseña distingue mayúsculas
        self.assertContains(r, "incorrectos")
        self.assertNotContains(r, "código C")  # el mensaje de error no revela cómo es la contraseña  # clave en minúscula no
        r = self._entrar("Antoinette.Calmett", "C14406")  # el usuario no distingue mayúsculas
        self.assertContains(r, "Antoinette Calmett")
        self.assertContains(r, "Analista")
        self.assertNotContains(r, "Usuarios</a>")
        self.assertNotContains(r, "Cambiar contraseña")
        self.assertNotContains(r, "SharePoint</span>")

    def test_jefatura_asignada(self):
        ale = Destinatario.objects.get(codigo="C28134")
        self.assertEqual(ale.jefe.codigo, "C12160")
        self.assertEqual(Destinatario.objects.get(codigo="C12160").jefe.codigo, "C10281")
        self.assertIsNone(Destinatario.objects.get(codigo="C10281").jefe)

    def test_solo_superusuario_ve_usuarios(self):
        # Las personas de la lista son Usuario, también Alessandra
        for usuario, clave in (("antoinette.calmett", "C14406"), ("alessandra.lopez", "C28134")):
            self._entrar(usuario, clave)
            self.assertEqual(self.client.get(reverse("comunicaciones:usuarios")).status_code, 403)
            self.assertEqual(self.client.get("/admin/").status_code, 403)
            self.client.logout()
        self.assertFalse(get_user_model().objects.get(username="alessandra.lopez").is_superuser)
        r = self._entrar("superusuario", "Clave-Super-2026")
        self.assertContains(r, "Superusuario")
        r = self.client.get(reverse("comunicaciones:usuarios"))
        self.assertContains(r, "6 usuarios en total")  # 5 personas + el perfil de Superusuario
        self.assertContains(r, "Perfil aparte")
        self.assertContains(r, "Daniel Alejandro Higa Kawanishi")  # jefatura de Alessandra
        self.assertContains(self.client.get(reverse("comunicaciones:usuarios") + "?q=soporte"), "0 usuarios")
        self.assertContains(self.client.get(reverse("comunicaciones:usuarios") + "?rol=superusuario"), "1 usuario en total")
        # El perfil de Superusuario no se edita ni se borra desde la pantalla
        sup = get_user_model().objects.get(username="superusuario")
        self.assertEqual(self.client.get(reverse("comunicaciones:usuario_editar", args=[sup.pk])).status_code, 404)

    def test_matriz_solo_se_sube(self):
        tipo = TipoComunicacion.objects.first()
        self._entrar("superusuario", "Clave-Super-2026")
        # En la administración la matriz es solo lectura
        r = self.client.post(f"/admin/comunicaciones/tipocomunicacion/{tipo.pk}/change/", {"tema": "Otro"})
        self.assertEqual(r.status_code, 403)
        self.assertContains(self.client.get(reverse("comunicaciones:matriz")), "Subir nueva versión")
        r = self.client.post(reverse("comunicaciones:subir_matriz"),
                             {"archivo": SimpleUploadedFile("notas.txt", b"hola")}, follow=True)
        self.assertContains(r, "Elige el Excel")
        if EXCEL_OFICIAL:
            with open(EXCEL_OFICIAL[-1], "rb") as f:
                r = self.client.post(reverse("comunicaciones:subir_matriz"),
                                     {"archivo": SimpleUploadedFile(EXCEL_OFICIAL[-1].name, f.read())}, follow=True)
            self.assertContains(r, "versión 2.0")
            self.assertEqual(DatosMatriz.vigente().version, "2.0")
        # Un usuario normal no ve ni puede usar la carga
        self.client.logout()
        self._entrar("antoinette.calmett", "C14406")
        self.assertNotContains(self.client.get(reverse("comunicaciones:matriz")), "Subir nueva versión")
        self.assertEqual(self.client.post(reverse("comunicaciones:subir_matriz")).status_code, 403)

    def test_crear_editar_y_eliminar(self):
        User = get_user_model()
        self._entrar("superusuario", "Clave-Super-2026")
        area = Area.objects.get(nombre="Control y Mejoras de Facturación")
        datos = {"nombre": "Karina Cecilia Perez Cordova", "codigo": "c28171", "usuario": "", "correo": "",
                 "cargo": "Practicante", "area": area.pk, "gerencia": "Facturación a Clientes",
                 "direccion": "Operaciones Comerciales", "jefe": "", "activo": "on"}
        self.client.post(reverse("comunicaciones:usuario_nuevo"), datos)
        karina = User.objects.get(username="karina.perez")
        self.assertFalse(karina.is_superuser)
        self.assertTrue(karina.check_password("C28171"))
        self.assertEqual(karina.destinatario.correo, "C28171@claro.com.pe")
        # Editar: cambia la posición y restablece la contraseña
        karina.set_password("otra-clave-123")
        karina.save()
        datos.update({"cargo": "Analista de Calidad", "usuario": "karina.perez", "restablecer": "on"})
        self.client.post(reverse("comunicaciones:usuario_editar", args=[karina.pk]), datos)
        karina.refresh_from_db()
        self.assertEqual(karina.destinatario.cargo, "Analista de Calidad")
        self.assertTrue(karina.check_password("C28171"))
        # Eliminar: sin comunicaciones se borra
        self.client.post(reverse("comunicaciones:usuario_eliminar", args=[karina.pk]))
        self.assertFalse(User.objects.filter(username="karina.perez").exists())
        # Con comunicaciones recibidas se desactiva para conservar la evidencia
        tipo = TipoComunicacion.objects.get(clave="cortes")
        self.client.post(reverse("comunicaciones:comunicar"), {
            "tipo": tipo.pk, "grupo_destinatarios": self.grupo.pk, "area": area.pk, "titulo": "Corte", "mensaje": "Sábado",
            "medios": [m.pk for m in tipo.medios.all()]})
        antoinette = User.objects.get(username="antoinette.calmett")
        self.client.post(reverse("comunicaciones:usuario_eliminar", args=[antoinette.pk]))
        antoinette.refresh_from_db()
        self.assertFalse(antoinette.is_active)
        self.assertContains(self._entrar_otra("antoinette.calmett", "C14406"), "inactiva", status_code=200)

    def _entrar_otra(self, usuario, clave):
        otro = self.client_class()
        return otro.post(reverse("login"), {"username": usuario, "password": clave})

    def test_lanzar_con_sesion_usa_su_nombre(self):
        self._entrar("antoinette.calmett", "C14406")
        tipo = TipoComunicacion.objects.get(clave="cortes")
        self.client.post(reverse("comunicaciones:comunicar"), {
            "tipo": tipo.pk, "grupo_destinatarios": self.grupo.pk, "area": Area.objects.first().pk, "titulo": "Corte",
            "mensaje": "Sábado", "medios": [m.pk for m in tipo.medios.all()]})
        c = Comunicacion.objects.latest("fecha")
        self.assertEqual(c.lanzado_por_nombre, "Antoinette Calmett Castillo")
        self.assertEqual(c.recepciones.filter(recibio_por="Correo (Para)").count(), 5)
        self.assertEqual(c.envios.get(medio__codigo=Medio.CORREO).estado, Envio.ERROR)
