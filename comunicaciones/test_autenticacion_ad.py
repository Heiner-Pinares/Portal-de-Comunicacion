import ssl
from unittest.mock import Mock, call, patch

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from .autenticacion import (
    ActiveDirectoryBackend,
    CredencialesADInvalidas,
    ServicioADNoDisponible,
    _consultar_ad,
)
from .models import Area, Destinatario


AJUSTES_AD = {
    "AD_ENABLED": True,
    "AD_HOST": "claro.pe",
    "AD_NETBIOS_DOMAIN": "CLARO",
    "AD_BASE_DN": "dc=claro,dc=pe",
    "AD_MODE": "ldaps",
    "AD_PORT": 636,
    "AD_CA_CERT_FILE": "",
    "AD_CONNECT_TIMEOUT": 5,
    "AD_RECEIVE_TIMEOUT": 10,
    "AD_USERNAME_REGEX": r"^[CE][0-9]{5}$",
    "AD_ALLOWED_EMAIL_DOMAINS": {"claro.com.pe"},
    "AD_DEFAULT_ROLE": "Consulta",
    "AD_SYNC_PROFILE": True,
    "AD_RATE_LIMIT_ATTEMPTS": 5,
    "AD_RATE_LIMIT_WINDOW_SECONDS": 300,
    "PORTAL_ACCESO": "login",
    "PORTAL_ACCESO_LIBRE": False,
    "PORTAL_ADMIN_CODIGOS": [],
    "AUTHENTICATION_BACKENDS": [
        "comunicaciones.autenticacion.ActiveDirectoryBackend",
        "comunicaciones.autenticacion.SuperuserModelBackend",
    ],
}


@override_settings(**AJUSTES_AD)
class AutenticacionADTests(TestCase):
    def setUp(self):
        cache.clear()
        self.area = Area.objects.create(nombre="Control y Mejoras", nombre_corto="Control")

    @staticmethod
    def perfil(codigo="C27826", correo="c27826@claro.com.pe"):
        return {
            "codigo": codigo,
            "nombre": "Claudia Maria Perez Soto",
            "nombres": "Claudia Maria",
            "apellidos": "Perez Soto",
            "correo": correo,
            "area": "Control y Mejoras",
            "cargo": "Analista",
        }

    def test_login_ad_sin_guardar_password_y_sin_devolverlo(self):
        User = get_user_model()
        user = User.objects.create_user("claudia.perez", password="C27826")
        persona = Destinatario.objects.create(
            codigo="C27826", nombre="Claudia Perez", correo="c27826@claro.com.pe",
            cargo="Practicante", area=self.area, usuario=user,
        )
        password_ad = "Clave-Windows-Solo-Prueba-987!"
        with patch("comunicaciones.autenticacion._consultar_ad", return_value=self.perfil()) as consultar:
            respuesta = self.client.post(
                reverse("login"), {"username": "c27826", "password": password_ad}, follow=True,
            )
        self.assertEqual(respuesta.status_code, 200)
        consultar.assert_called_once_with("C27826", password_ad)
        user.refresh_from_db()
        persona.refresh_from_db()
        self.assertEqual(user.username, "C27826")
        self.assertFalse(user.has_usable_password())
        self.assertEqual((user.first_name, user.last_name), ("Claudia", "Perez Soto"))
        self.assertEqual(persona.cargo, "Analista")
        self.assertTrue(Group.objects.get(name="Consulta").user_set.filter(pk=user.pk).exists())
        self.assertNotContains(respuesta, password_ad)
        self.assertNotIn(password_ad, repr(dict(self.client.session.items())))

    def test_perfil_nuevo_se_sincroniza_desde_ad(self):
        with patch("comunicaciones.autenticacion._consultar_ad", return_value=self.perfil("E12345", "e12345@claro.com.pe")):
            user = authenticate(username="e12345", password="no-se-guarda")
        self.assertIsNotNone(user)
        persona = Destinatario.objects.get(codigo="E12345")
        self.assertEqual(persona.usuario, user)
        self.assertEqual(persona.area.nombre, "Control y Mejoras")
        self.assertFalse(user.has_usable_password())

    @override_settings(PORTAL_ADMIN_CODIGOS=["C27826"])
    def test_codigo_administrador_recibe_permisos_sin_password_local(self):
        with patch("comunicaciones.autenticacion._consultar_ad", return_value=self.perfil()):
            user = authenticate(username="C27826", password="clave-de-windows")
        self.assertIsNotNone(user)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertFalse(user.has_usable_password())

        with patch("comunicaciones.autenticacion._consultar_ad", return_value=self.perfil()):
            segundo_login = authenticate(username="C27826", password="otra-validacion-ad")
        self.assertEqual(segundo_login.pk, user.pk)

    @override_settings(PORTAL_ADMIN_CODIGOS=["C27826"])
    def test_sesion_ad_revoca_admin_al_quitar_codigo(self):
        with patch("comunicaciones.autenticacion._consultar_ad", return_value=self.perfil()):
            user = authenticate(username="C27826", password="clave-de-windows")
        with override_settings(PORTAL_ADMIN_CODIGOS=[]):
            recuperado = ActiveDirectoryBackend().get_user(user.pk)
        self.assertFalse(recuperado.is_staff)
        self.assertFalse(recuperado.is_superuser)

    def test_codigo_invalido_no_contacta_el_directorio(self):
        request = RequestFactory().post("/ingresar/", REMOTE_ADDR="10.0.0.8")
        with patch("comunicaciones.autenticacion._consultar_ad") as consultar:
            user = ActiveDirectoryBackend().authenticate(request, username="administrador", password="secreto")
        self.assertIsNone(user)
        consultar.assert_not_called()

    def test_credenciales_invalidas_muestran_error_generico(self):
        password_ad = "No-Aparece-En-Respuesta-123!"
        with patch("comunicaciones.autenticacion._consultar_ad", side_effect=CredencialesADInvalidas()):
            respuesta = self.client.post(reverse("login"), {"username": "C27826", "password": password_ad})
        self.assertContains(respuesta, "Código o contraseña incorrectos")
        self.assertNotContains(respuesta, password_ad)
        self.assertFalse(get_user_model().objects.filter(username="C27826").exists())

    def test_formulario_explica_codigo_y_password_de_windows(self):
        respuesta = self.client.get(reverse("login"))
        self.assertContains(respuesta, "Código corporativo")
        self.assertContains(respuesta, "C27826 o E12345")
        self.assertContains(respuesta, "el portal no guarda ni puede cambiar esa contraseña")

    def test_limite_de_cinco_intentos_evita_nuevos_binds(self):
        with patch("comunicaciones.autenticacion._consultar_ad", side_effect=CredencialesADInvalidas()) as consultar:
            for _ in range(6):
                self.client.post(reverse("login"), {"username": "C27826", "password": "incorrecta"})
        self.assertEqual(consultar.call_count, 5)

    @override_settings(AD_SYNC_PROFILE=False)
    def test_sin_sincronizacion_solo_entran_personas_precargadas(self):
        with patch("comunicaciones.autenticacion._consultar_ad", return_value=self.perfil()):
            self.assertIsNone(authenticate(username="C27826", password="correcta"))

    @override_settings(AD_SYNC_PROFILE=False)
    def test_persona_local_inactiva_no_se_reactiva(self):
        user = get_user_model().objects.create_user("C27826", password="local")
        persona = Destinatario.objects.create(
            codigo="C27826", nombre="Claudia Perez", correo="c27826@claro.com.pe",
            area=self.area, usuario=user, activo=False,
        )
        with patch("comunicaciones.autenticacion._consultar_ad", return_value=self.perfil()):
            self.assertIsNone(authenticate(username="C27826", password="correcta"))
        persona.refresh_from_db()
        self.assertFalse(persona.activo)

    def test_dominio_de_correo_no_autorizado_se_rechaza(self):
        with patch("comunicaciones.autenticacion._consultar_ad",
                   return_value=self.perfil(correo="c27826@externo.example")):
            self.assertIsNone(authenticate(username="C27826", password="correcta"))
        self.assertFalse(Destinatario.objects.filter(codigo="C27826").exists())

    def test_correo_ad_malformado_se_rechaza(self):
        with patch("comunicaciones.autenticacion._consultar_ad",
                   return_value=self.perfil(correo="no-es-un-correo")):
            self.assertIsNone(authenticate(username="C27826", password="correcta"))

    def test_ad_no_disponible_no_registra_password_en_logs(self):
        password_ad = "Ultra-Secreta-987!"
        with patch("comunicaciones.autenticacion._consultar_ad",
                   side_effect=ServicioADNoDisponible("timeout")), \
                self.assertLogs("comunicaciones.autenticacion", level="ERROR") as capturados:
            self.assertIsNone(authenticate(username="C27826", password=password_ad))
        self.assertNotIn(password_ad, " ".join(capturados.output))

    def test_error_inesperado_de_sincronizacion_no_expone_password(self):
        password_ad = "Otra-Clave-Ultra-Secreta-456!"
        with patch("comunicaciones.autenticacion._consultar_ad", return_value=self.perfil()), \
                patch("comunicaciones.autenticacion._sincronizar_usuario", side_effect=RuntimeError("fallo")), \
                self.assertLogs("comunicaciones.autenticacion", level="ERROR") as capturados:
            self.assertIsNone(authenticate(username="C27826", password=password_ad))
        self.assertNotIn(password_ad, " ".join(capturados.output))

    def test_con_ad_solo_superusuario_conserva_acceso_local(self):
        User = get_user_model()
        User.objects.create_user("normal", password="Clave-local-123")
        User.objects.create_superuser("superusuario", email="", password="Clave-admin-123")
        self.assertFalse(self.client.login(username="normal", password="Clave-local-123"))
        self.assertTrue(self.client.login(username="superusuario", password="Clave-admin-123"))

    def test_preparacion_invalida_claves_locales_y_conserva_superusuario(self):
        User = get_user_model()
        normal = User.objects.create_user("claudia.perez", password="C27826")
        Destinatario.objects.create(
            codigo="C27826", nombre="Claudia Perez", correo="c27826@claro.com.pe",
            area=self.area, usuario=normal,
        )
        admin = User.objects.create_superuser("superusuario", email="", password="Clave-admin-123")
        call_command("preparar_autenticacion_ad", verbosity=0)
        normal.refresh_from_db()
        admin.refresh_from_db()
        self.assertEqual(normal.username, "C27826")
        self.assertFalse(normal.has_usable_password())
        self.assertTrue(admin.check_password("Clave-admin-123"))

    def test_cliente_ldap_usa_ntlm_ldaps_y_timeouts(self):
        entrada = Mock()
        entrada.entry_attributes_as_dict = {
            "sAMAccountName": ["C27826"], "displayName": ["Claudia Perez"],
            "givenName": ["Claudia"], "sn": ["Perez"], "mail": ["c27826@claro.com.pe"],
            "department": ["Control"], "title": ["Analista"], "userAccountControl": ["512"],
        }
        conexion = Mock()
        conexion.open.return_value = True
        conexion.bind.return_value = True
        conexion.search.return_value = True
        conexion.entries = [entrada]
        with patch("comunicaciones.autenticacion.Tls") as tls, \
                patch("comunicaciones.autenticacion.Server") as servidor, \
                patch("comunicaciones.autenticacion.Connection", return_value=conexion) as crear_conexion:
            perfil = _consultar_ad("C27826", "clave-solo-memoria")
        self.assertEqual(perfil["correo"], "c27826@claro.com.pe")
        self.assertEqual(servidor.call_args.kwargs["port"], 636)
        self.assertTrue(servidor.call_args.kwargs["use_ssl"])
        self.assertEqual(servidor.call_args.kwargs["connect_timeout"], 5)
        self.assertEqual(crear_conexion.call_args.kwargs["user"], r"CLARO\C27826")
        self.assertEqual(crear_conexion.call_args.kwargs["receive_timeout"], 10)
        self.assertFalse(crear_conexion.call_args.kwargs["auto_referrals"])
        self.assertEqual(tls.call_args.kwargs["validate"], ssl.CERT_REQUIRED)

    @override_settings(DEBUG=False, AD_MODE="plano", AD_PORT=389)
    def test_ldap_plano_funciona_en_produccion_como_4dx(self):
        entrada = Mock()
        entrada.entry_attributes_as_dict = {
            "sAMAccountName": ["C27826"], "userAccountControl": ["512"],
        }
        conexion = Mock()
        conexion.open.return_value = conexion.bind.return_value = True
        conexion.search.return_value = True
        conexion.entries = [entrada]
        with patch("comunicaciones.autenticacion.Tls") as tls, \
                patch("comunicaciones.autenticacion.Server") as servidor, \
                patch("comunicaciones.autenticacion.Connection", return_value=conexion):
            _consultar_ad("C27826", "clave")
        self.assertEqual(servidor.call_args.kwargs["port"], 389)
        self.assertFalse(servidor.call_args.kwargs["use_ssl"])
        tls.assert_not_called()
        conexion.start_tls.assert_not_called()
        conexion.bind.assert_called_once_with()

    @override_settings(DEBUG=False, AD_MODE="ldap", AD_PORT=389)
    def test_alias_ldap_conserva_compatibilidad(self):
        entrada = Mock()
        entrada.entry_attributes_as_dict = {
            "sAMAccountName": ["C27826"], "userAccountControl": ["512"],
        }
        conexion = Mock()
        conexion.open.return_value = conexion.bind.return_value = True
        conexion.search.return_value = True
        conexion.entries = [entrada]
        with patch("comunicaciones.autenticacion.Connection", return_value=conexion), \
                patch("comunicaciones.autenticacion.Server"):
            _consultar_ad("C27826", "clave")
        conexion.bind.assert_called_once_with()

    @override_settings(AD_MODE="starttls", AD_PORT=389)
    def test_starttls_ocurre_antes_del_bind(self):
        entrada = Mock()
        entrada.entry_attributes_as_dict = {
            "sAMAccountName": ["C27826"], "userAccountControl": ["512"],
        }
        conexion = Mock()
        conexion.open.return_value = conexion.start_tls.return_value = conexion.bind.return_value = True
        conexion.search.return_value = True
        conexion.entries = [entrada]
        with patch("comunicaciones.autenticacion.Connection", return_value=conexion), \
                patch("comunicaciones.autenticacion.Server"):
            _consultar_ad("C27826", "clave")
        self.assertLess(
            conexion.method_calls.index(call.start_tls()),
            conexion.method_calls.index(call.bind()),
        )
