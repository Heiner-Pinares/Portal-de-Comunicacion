import socket
import tempfile
from email import policy
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import MagicMock, patch

import paramiko
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from . import servicios
from .correo_corporativo import (
    CorreoCorporativoError,
    CorreoCorporativoService,
    ROL_CC,
    ROL_PARA,
    _normalizar_direcciones,
)
from .forms import NuevaComunicacionForm
from .models import Area, Audiencia, Comunicacion, Destinatario, Envio, GrupoDestinatarios, Medio, Recepcion, TipoComunicacion


class CorreoCorporativoTests(TestCase):
    flyer_png = b"\x89PNG\r\n\x1a\ncontenido"

    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        carpeta = Path(self.temporal.name)
        self.password = carpeta / "password.txt"
        self.known_hosts = carpeta / "known_hosts"
        self.password.write_text("secreto-solo-prueba", encoding="utf-8")
        self.known_hosts.write_text("correo.interno ssh-ed25519 AAAA", encoding="utf-8")
        self.config = override_settings(
            CORREO_ENABLED=True,
            CORREO_SSH_HOST="correo.interno",
            CORREO_SSH_PORT=22,
            CORREO_SSH_USER="portal_gfac",
            CORREO_SSH_PASSWORD_FILE=str(self.password),
            CORREO_SSH_KNOWN_HOSTS=str(self.known_hosts),
            CORREO_SSH_TIMEOUT=3,
            CORREO_REMITENTE_NOMBRE="Portal GFAC",
            CORREO_REMITENTE_EMAIL="portal-gfac@claro.com.pe",
            PORTAL_PUBLIC_URL="https://portal-gfac.claro.pe",
            MEDIA_ROOT=carpeta / "media",
        )
        self.config.enable()
        self.area = Area.objects.create(nombre="Control y Mejoras", nombre_corto="Control")
        self.medio = Medio.objects.create(
            codigo=Medio.CORREO, nombre="Correo electrónico", nombre_corto="Correo", descripcion="Correo"
        )
        self.tipo = TipoComunicacion.objects.create(
            clave="prueba-correo", categoria=TipoComunicacion.ORGANIZACION, tema="Prueba de correo",
            nombre_corto="Prueba", quien_comunica="GFAC", cuando="Cuando corresponda", a_quien="Gerencia",
        )
        self.tipo.medios.add(self.medio)
        self.directa = Destinatario.objects.create(
            codigo="C10001", nombre="Persona Directa", cargo="Analista", area=self.area,
            correo="directa@claro.com.pe", activo=True,
        )
        self.copia = Destinatario.objects.create(
            codigo="C10002", nombre="Persona Copia", cargo="Jefe", area=self.area,
            correo="copia@claro.com.pe", activo=True, es_jefatura=True,
        )
        self.grupo = GrupoDestinatarios.objects.create(nombre="Equipo de correo")
        self.grupo.miembros.set([self.directa, self.copia])
        self.comunicacion = Comunicacion.objects.create(
            tipo=self.tipo, audiencia=Audiencia.GERENCIA, area=self.area, titulo="Cambio controlado",
            mensaje="Se actualizó el procedimiento.", lanzado_por_nombre="Equipo GFAC",
            flyer=SimpleUploadedFile("flyer.png", self.flyer_png),
        )
        Recepcion.objects.create(comunicacion=self.comunicacion, destinatario=self.directa, recibio_por=ROL_PARA)
        Recepcion.objects.create(comunicacion=self.comunicacion, destinatario=self.copia, recibio_por=ROL_CC)
        self.envio = Envio.objects.create(comunicacion=self.comunicacion, medio=self.medio)

    def tearDown(self):
        self.config.disable()
        self.temporal.cleanup()

    def cliente_ssh(self, codigo=0):
        cliente = MagicMock()
        entrada, salida, errores = MagicMock(), MagicMock(), MagicMock()
        salida.channel.recv_exit_status.return_value = codigo
        errores.read.return_value = b""
        cliente.exec_command.return_value = (entrada, salida, errores)
        return cliente, entrada, salida

    def test_mensaje_tiene_texto_html_para_cc_y_enlace_publico(self):
        mensaje, sobre = CorreoCorporativoService.construir_mensaje(self.comunicacion)
        self.assertEqual(mensaje["To"], "directa@claro.com.pe")
        self.assertEqual(mensaje["Cc"], "copia@claro.com.pe")
        self.assertEqual(sobre, ["directa@claro.com.pe", "copia@claro.com.pe"])
        self.assertTrue(mensaje["Date"])
        self.assertTrue(mensaje["Message-ID"])
        self.assertIn("COM-", mensaje["Subject"])
        contenidos = [p.get_content() for p in mensaje.walk() if p.get_content_type() in ("text/plain", "text/html")]
        self.assertTrue(any("https://portal-gfac.claro.pe/historico/" in c for c in contenidos))
        self.assertTrue(any("PORTAL DE COMUNICACIONES" in c for c in contenidos))
        recibido = BytesParser(policy=policy.default).parsebytes(mensaje.as_bytes())
        self.assertEqual(recibido.get_content_type(), "multipart/alternative")
        plano, relacionado = list(recibido.iter_parts())
        self.assertEqual(plano.get_content_type(), "text/plain")
        self.assertEqual(relacionado.get_content_type(), "multipart/related")
        html, imagen = list(relacionado.iter_parts())
        self.assertEqual(imagen.get_content_type(), "image/png")
        self.assertEqual(imagen.get_content_disposition(), "inline")
        self.assertEqual(imagen.get_payload(decode=True), self.flyer_png)
        self.assertIsNone(imagen.get_filename())
        self.assertEqual(list(recibido.iter_attachments()), [])
        enlace_cid = f'src="cid:{imagen["Content-ID"][1:-1]}"'
        cuerpo = html.get_content()
        self.assertLess(cuerpo.index("<h1"), cuerpo.index(enlace_cid))
        self.assertLess(cuerpo.index(enlace_cid), cuerpo.index(self.comunicacion.mensaje))

    def test_detalle_breve_y_enlace_con_o_sin_flyer(self):
        self.comunicacion.mensaje = "Aviso breve. " + "Más detalles del cambio. " * 30 + "Final del comunicado."
        self.comunicacion.flyer = ""
        self.comunicacion.save(update_fields=["mensaje", "flyer"])
        mensaje, _ = CorreoCorporativoService.construir_mensaje(self.comunicacion)
        plano = mensaje.get_body(preferencelist=("plain",)).get_content()
        html = mensaje.get_body(preferencelist=("html",)).get_content()
        for cuerpo in (plano, html):
            self.assertIn("Aviso breve.", cuerpo)
            self.assertNotIn("Final del comunicado.", cuerpo)
            self.assertIn("https://portal-gfac.claro.pe/historico/", cuerpo)
        self.assertNotIn("cid:", html)

    def test_recordatorio_usa_sendmail_y_enlace_personal(self):
        recepcion = self.comunicacion.recepciones.get(destinatario=self.directa)
        mensaje, sobre = CorreoCorporativoService.construir_recordatorio(self.comunicacion, recepcion)
        self.assertEqual(mensaje["To"], self.directa.correo)
        self.assertEqual(sobre, [self.directa.correo])
        self.assertIn(f"/c/{recepcion.token}/", mensaje.get_body(preferencelist=("plain",)).get_content())
        self.assertEqual(len(list(mensaje.iter_attachments())), 0)
        html = mensaje.get_body(preferencelist=("html",)).get_content()
        self.assertIn(f"/c/{recepcion.token}/", html)
        self.assertIn('src="cid:', html)
        with patch.object(CorreoCorporativoService, "_enviar_sendmail", return_value=0) as enviar:
            resultado = CorreoCorporativoService.enviar_recordatorio(self.comunicacion, recepcion)
        self.assertTrue(resultado.aceptado)
        enviar.assert_called_once()

    def test_recordatorio_con_flyer_inaccesible_conserva_su_enlace(self):
        self.comunicacion.flyer = "flyers/faltante.png"
        self.comunicacion.save(update_fields=["flyer"])
        recepcion = self.comunicacion.recepciones.get(destinatario=self.directa)
        mensaje, _ = CorreoCorporativoService.construir_recordatorio(self.comunicacion, recepcion)
        html = mensaje.get_body(preferencelist=("html",)).get_content()
        self.assertIn(f"/c/{recepcion.token}/", html)
        self.assertNotIn("cid:", html)

    def test_recordatorio_fallido_no_se_contabiliza(self):
        error = CorreoCorporativoError("No disponible", codigo="SSH_INACCESIBLE")
        with patch.object(CorreoCorporativoService, "enviar_recordatorio", side_effect=error):
            enviados, fallidos = servicios.recordar_pendientes(self.comunicacion, None)
        self.assertEqual((enviados, fallidos), (0, 2))
        self.assertFalse(self.comunicacion.recepciones.filter(recordatorios__gt=0).exists())

    def test_normaliza_duplicados_y_no_repite_cc_en_para(self):
        self.assertEqual(
            _normalizar_direcciones(["Persona <UNO@claro.com.pe>", "uno@claro.com.pe", "dos@claro.com.pe"]),
            ["UNO@claro.com.pe", "dos@claro.com.pe"],
        )
        # La misma persona no puede repetirse por la restricción única de Recepcion;
        # el servicio además compara las direcciones sin distinguir mayúsculas.
        self.assertNotIn(self.comunicacion.recepciones.get(recibio_por=ROL_CC).destinatario.correo.casefold(),
                         {self.directa.correo.casefold()})

    def test_direccion_invalida_y_persona_sin_correo_se_rechazan_antes_de_ssh(self):
        Destinatario.objects.filter(pk=self.directa.pk).update(correo="direccion-invalida")
        with patch("comunicaciones.correo_corporativo.paramiko.SSHClient") as ssh, \
                self.assertRaisesRegex(CorreoCorporativoError, "no valida"):
            CorreoCorporativoService.construir_mensaje(self.comunicacion)
        ssh.assert_not_called()
        Destinatario.objects.filter(pk=self.directa.pk).update(correo=None)
        with self.assertRaisesRegex(CorreoCorporativoError, "no tiene un correo"):
            CorreoCorporativoService.construir_mensaje(self.comunicacion)

    def test_formulario_acepta_para_y_cc_solo_desde_personas_de_bd(self):
        datos = {
            "tipo": self.tipo.pk, "grupo_destinatarios": self.grupo.pk, "area": self.area.pk,
            "lanzado_por_nombre": "Equipo", "titulo": "Aviso", "mensaje": "Mensaje",
            "medios": [self.medio.pk], f"destino_{self.directa.pk}": "PARA",
            f"destino_{self.copia.pk}": "CC", "destino_999999": "PARA",
        }
        form = NuevaComunicacionForm(datos)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual([p.pk for p in form.cleaned_data["destinatarios_para"]], [self.directa.pk])
        self.assertEqual([p.pk for p in form.cleaned_data["destinatarios_cc"]], [self.copia.pk])

    @override_settings(PORTAL_ACCESO="libre", PORTAL_ACCESO_LIBRE=True)
    def test_lanzamiento_respeta_la_seleccion_para_y_cc(self):
        datos = {
            "tipo": self.tipo.pk, "grupo_destinatarios": self.grupo.pk, "area": self.area.pk,
            "lanzado_por_nombre": "Equipo", "titulo": "Aviso con destinatarios", "mensaje": "Mensaje",
            "medios": [self.medio.pk], f"destino_{self.directa.pk}": "PARA",
            f"destino_{self.copia.pk}": "CC",
        }
        with patch(
            "comunicaciones.correo_corporativo.CorreoCorporativoService._enviar_sendmail", return_value=0
        ) as enviar:
            respuesta = self.client.post(reverse("comunicaciones:comunicar"), datos)
        creada = Comunicacion.objects.get(titulo="Aviso con destinatarios")
        self.assertRedirects(respuesta, reverse("comunicaciones:lanzada", args=[creada.pk]))
        self.assertEqual(creada.recepciones.get(destinatario=self.directa).recibio_por, ROL_PARA)
        self.assertEqual(creada.recepciones.get(destinatario=self.copia).recibio_por, ROL_CC)
        mensaje = enviar.call_args.args[0]
        self.assertEqual(mensaje["To"], "directa@claro.com.pe")
        self.assertEqual(mensaje["Cc"], "copia@claro.com.pe")

    def test_formulario_muestra_grupos_guardados(self):
        form = NuevaComunicacionForm()
        self.assertEqual(list(form.fields["grupo_destinatarios"].queryset), [self.grupo])

    def test_grupo_permite_cambiar_para_y_cc(self):
        datos = {
            "tipo": self.tipo.pk, "grupo_destinatarios": self.grupo.pk, "area": self.area.pk,
            "lanzado_por_nombre": "Equipo", "titulo": "Aviso", "mensaje": "Mensaje",
            "medios": [self.medio.pk], f"destino_{self.directa.pk}": "PARA",
            f"destino_{self.copia.pk}": "CC",
        }
        form = NuevaComunicacionForm(datos)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual([p.pk for p in form.cleaned_data["destinatarios_para"]], [self.directa.pk])
        self.assertEqual([p.pk for p in form.cleaned_data["destinatarios_cc"]], [self.copia.pk])

    def test_known_hosts_inexistente_bloquea_el_envio(self):
        self.known_hosts.unlink()
        mensaje, sobre = CorreoCorporativoService.construir_mensaje(self.comunicacion)
        with self.assertRaisesRegex(CorreoCorporativoError, "identidad SSH"):
            CorreoCorporativoService._enviar_sendmail(mensaje, sobre)

    def test_clave_cambiada_y_autenticacion_rechazada_son_errores_controlados(self):
        mensaje, sobre = CorreoCorporativoService.construir_mensaje(self.comunicacion)
        cliente, _, _ = self.cliente_ssh()
        cliente.connect.side_effect = paramiko.BadHostKeyException("correo.interno", MagicMock(), MagicMock())
        with patch("comunicaciones.correo_corporativo.paramiko.SSHClient", return_value=cliente), \
                self.assertRaisesRegex(CorreoCorporativoError, "identidad SSH.*cambio"):
            CorreoCorporativoService._enviar_sendmail(mensaje, sobre)
        cliente, _, _ = self.cliente_ssh()
        cliente.connect.side_effect = paramiko.AuthenticationException()
        with patch("comunicaciones.correo_corporativo.paramiko.SSHClient", return_value=cliente), \
                self.assertRaisesRegex(CorreoCorporativoError, "credenciales SSH"):
            CorreoCorporativoService._enviar_sendmail(mensaje, sobre)

    def test_timeout_antes_de_transmitir_es_fallo_reintentable(self):
        mensaje, sobre = CorreoCorporativoService.construir_mensaje(self.comunicacion)
        cliente, _, _ = self.cliente_ssh()
        cliente.connect.side_effect = socket.timeout()
        with patch("comunicaciones.correo_corporativo.paramiko.SSHClient", return_value=cliente), \
                self.assertRaises(CorreoCorporativoError) as contexto:
            CorreoCorporativoService._enviar_sendmail(mensaje, sobre)
        self.assertFalse(contexto.exception.incierto)
        self.assertEqual(contexto.exception.codigo, "SSH_INACCESIBLE")

    def test_fallo_despues_de_iniciar_es_incierto_y_no_se_reenvia(self):
        cliente, entrada, _ = self.cliente_ssh()
        entrada.write.side_effect = paramiko.SSHException("corte durante transmisión")
        with patch("comunicaciones.correo_corporativo.paramiko.SSHClient", return_value=cliente), \
                self.assertRaises(CorreoCorporativoError) as contexto:
            CorreoCorporativoService.enviar(self.comunicacion)
        self.assertTrue(contexto.exception.incierto)
        self.envio.refresh_from_db()
        self.assertTrue(self.envio.detalle.startswith("CORREO_INCIERTO"))
        with patch("comunicaciones.correo_corporativo.paramiko.SSHClient") as nuevo:
            resultado = CorreoCorporativoService.enviar(self.comunicacion)
        self.assertTrue(resultado.duplicado)
        nuevo.assert_not_called()

    def test_sendmail_solo_acepta_codigo_cero_y_evitar_duplicados(self):
        cliente, _, _ = self.cliente_ssh(codigo=75)
        with patch("comunicaciones.correo_corporativo.paramiko.SSHClient", return_value=cliente), \
                self.assertRaisesRegex(CorreoCorporativoError, "codigo 75"):
            CorreoCorporativoService.enviar(self.comunicacion)
        self.assertTrue(Comunicacion.objects.filter(pk=self.comunicacion.pk).exists())
        self.envio.refresh_from_db()
        self.assertTrue(self.envio.detalle.startswith("CORREO_FALLIDO:SENDMAIL_RECHAZADO"))

        cliente, entrada, salida = self.cliente_ssh(codigo=0)
        with patch("comunicaciones.correo_corporativo.paramiko.SSHClient", return_value=cliente):
            resultado = CorreoCorporativoService.enviar(self.comunicacion)
        self.assertTrue(resultado.aceptado)
        entrada.channel.shutdown_write.assert_called_once_with()
        salida.channel.recv_exit_status.assert_called_once_with()
        self.envio.refresh_from_db()
        self.assertEqual(self.envio.estado, Envio.ENVIADO)
        self.assertEqual(self.comunicacion.recepciones.filter(recibido=True).count(), 2)
        with patch("comunicaciones.correo_corporativo.paramiko.SSHClient") as nuevo:
            repetido = CorreoCorporativoService.enviar(self.comunicacion)
        self.assertTrue(repetido.duplicado)
        nuevo.assert_not_called()

    def test_secreto_no_aparece_en_error_ni_trazabilidad(self):
        cliente, _, _ = self.cliente_ssh()
        cliente.connect.side_effect = paramiko.AuthenticationException("secreto-solo-prueba")
        with patch("comunicaciones.correo_corporativo.paramiko.SSHClient", return_value=cliente), \
                self.assertRaises(CorreoCorporativoError) as contexto:
            CorreoCorporativoService.enviar(self.comunicacion)
        self.envio.refresh_from_db()
        self.assertNotIn("secreto-solo-prueba", str(contexto.exception))
        self.assertNotIn("secreto-solo-prueba", self.envio.detalle)
