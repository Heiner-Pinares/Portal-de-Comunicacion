from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm

from . import teams
from .models import Area, Audiencia, Comunicacion, Destinatario, GrupoDestinatarios, Medio, TipoComunicacion


def tipos_del_portal():
    """Tipos de la matriz que tienen al menos un medio del portal."""
    return (TipoComunicacion.objects.exclude(audiencia_sugerida=Audiencia.INDIVIDUAL)
            .filter(medios__isnull=False).distinct())


FORMATOS_FLYER = ("png", "jpg", "jpeg")
DESTINO_PARA = "PARA"
DESTINO_CC = "CC"
DESTINO_OMITIR = "OMITIR"


class NuevaComunicacionForm(forms.ModelForm):
    grupo_destinatarios = forms.ModelChoiceField(
        label="Grupo de destinatarios",
        queryset=GrupoDestinatarios.objects.none(),
        empty_label=None,
        error_messages={"required": "Elige un grupo de destinatarios."},
    )
    medios = forms.ModelMultipleChoiceField(
        queryset=Medio.objects.all(), widget=forms.CheckboxSelectMultiple,
        error_messages={"required": "Elige al menos un medio."},
    )

    class Meta:
        model = Comunicacion
        fields = ["tipo", "grupo_destinatarios", "area", "lanzado_por_nombre", "titulo", "subtitulo", "mensaje",
                  "frase_motivadora", "mensaje_whatsapp", "flyer", "urgente"]
        widgets = {
            "titulo": forms.TextInput(attrs={"placeholder": "Ej.: Cambio en la validación previa al ciclo de facturación"}),
            "subtitulo": forms.TextInput(attrs={"placeholder": "Ej.: Aplica desde el ciclo de enero"}),
            "frase_motivadora": forms.TextInput(attrs={"placeholder": "Ej.: Juntos por la excelencia operativa"}),
            "mensaje": forms.Textarea(attrs={"placeholder": "Qué pasa, desde cuándo, a quién afecta y a quién consultar", "rows": 5}),
            "mensaje_whatsapp": forms.Textarea(attrs={"rows": 14, "class": "wa-texto", "aria-label": "Mensaje para WhatsApp"}),
            "flyer": forms.ClearableFileInput(attrs={"accept": ".png,.jpg,.jpeg,image/png,image/jpeg"}),
            "lanzado_por_nombre": forms.TextInput(attrs={"placeholder": "Nombre y apellido", "autocomplete": "name"}),
        }
        error_messages = {
            "tipo": {"required": "Elige el tipo de comunicación."},
            "titulo": {"required": "Escribe un título."},
            "mensaje": {"required": "Escribe el mensaje."},
            "area": {"required": "Indica qué área comunica."},
            "lanzado_por_nombre": {"required": "Escribe tu nombre: queda como evidencia de quién lo lanzó."},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tipo"].queryset = tipos_del_portal()
        self.fields["grupo_destinatarios"].queryset = GrupoDestinatarios.objects.filter(activo=True).prefetch_related("miembros")
        self.fields["area"].queryset = Area.objects.all()
        self.fields["area"].empty_label = "Elige el área"
        grupo_id = self.data.get("grupo_destinatarios") if self.is_bound else (
            self.initial.get("grupo_destinatarios") or getattr(self.instance, "grupo_destinatarios_id", None)
        )
        miembros_grupo = set()
        if str(grupo_id or "").isdigit():
            grupo = GrupoDestinatarios.objects.filter(pk=grupo_id, activo=True).first()
            if grupo:
                miembros_grupo = set(grupo.miembros.filter(activo=True).values_list("pk", flat=True))
        self.personas_destino = list(
            Destinatario.objects.filter(activo=True).select_related("area").prefetch_related("grupos_destinatarios").order_by("nombre")
        )
        self.filas_destinatarios = []
        for persona in self.personas_destino:
            nombre = f"destino_{persona.pk}"
            inicial = DESTINO_PARA if persona.pk in miembros_grupo and persona.correo else DESTINO_OMITIR
            self.fields[nombre] = forms.ChoiceField(
                label=persona.nombre,
                required=False,
                initial=inicial,
                disabled=not bool(persona.correo),
                choices=[
                    (DESTINO_PARA, "Para"),
                    (DESTINO_CC, "CC"),
                    (DESTINO_OMITIR, "No enviar"),
                ],
                widget=forms.RadioSelect(attrs={"class": "rol-correo"}),
            )
            self.filas_destinatarios.append({
                "persona": persona,
                "campo": self[nombre],
                "grupos": ",".join(str(g.pk) for g in persona.grupos_destinatarios.all() if g.activo),
            })

    def clean_flyer(self):
        flyer = self.cleaned_data.get("flyer")
        if not flyer:
            return flyer
        if flyer.size > settings.FLYER_MAX_MB * 1024 * 1024:
            raise forms.ValidationError(f"El flyer no puede pasar de {settings.FLYER_MAX_MB} MB.")
        # Solo PNG o JPG: se revisa la extensión y también el contenido real del archivo
        extension = flyer.name.rsplit(".", 1)[-1].lower() if "." in flyer.name else ""
        inicio = flyer.read(8)
        flyer.seek(0)
        es_png = inicio.startswith(b"\x89PNG\r\n\x1a\n")
        es_jpg = inicio.startswith(b"\xff\xd8\xff")
        if extension not in FORMATOS_FLYER or not (es_png or es_jpg):
            raise forms.ValidationError("El flyer debe ser una imagen PNG o JPG. Si usaste la plantilla, en PowerPoint "
                                        "ve a Archivo › Exportar y elige PNG o JPG.")
        return flyer

    def clean(self):
        datos = super().clean()
        tipo, medios = datos.get("tipo"), datos.get("medios")
        if tipo and medios:
            permitidos = set(tipo.medios.values_list("pk", flat=True))
            fuera = [m.nombre for m in medios if m.codigo != Medio.TEAMS and m.pk not in permitidos]
            if fuera:
                self.add_error("medios", f"La matriz no permite {', '.join(fuera)} para «{tipo.tema}».")
            if not any(m.codigo == Medio.WHATSAPP for m in medios):
                datos["mensaje_whatsapp"] = ""
            if any(m.codigo == Medio.LANDING for m in medios) and not datos.get("flyer") and "flyer" not in self.errors:
                self.add_error("flyer", "Para publicar en la Landing (SharePoint) sube el flyer en PNG o JPG.")
        usa_correo = bool(medios and any(m.codigo == Medio.CORREO for m in medios))
        grupo = datos.get("grupo_destinatarios")
        if grupo and medios and any(m.codigo == Medio.TEAMS for m in medios):
            if not teams.destino_del_grupo(grupo.pk):
                self.add_error("medios", "El grupo elegido no tiene un canal o chat de Teams configurado.")
        seleccion_explicita = any(str(k).startswith("destino_") for k in self.data) if self.is_bound else False
        para, copia = [], []
        if usa_correo:
            miembros_grupo = set(grupo.miembros.values_list("pk", flat=True)) if grupo else set()
            for persona in self.personas_destino:
                campo = f"destino_{persona.pk}"
                rol = datos.get(campo, DESTINO_OMITIR)
                if not seleccion_explicita:
                    rol = DESTINO_PARA if persona.pk in miembros_grupo and persona.correo else DESTINO_OMITIR
                if rol in (DESTINO_PARA, DESTINO_CC) and not persona.correo:
                    self.add_error(campo, "Esta persona no tiene correo registrado.")
                    continue
                if rol == DESTINO_PARA:
                    para.append(persona)
                elif rol == DESTINO_CC:
                    copia.append(persona)
            if not para:
                self.add_error(None, "Selecciona al menos una persona en «Para» para enviar el correo.")
        datos["destinatarios_para"] = para
        datos["destinatarios_cc"] = copia
        return datos


class IngresoForm(AuthenticationForm):
    """Ingreso local en desarrollo o con codigo corporativo cuando AD esta activo."""

    recordar = forms.BooleanField(required=False, label="Recordarme")
    error_messages = {
        "invalid_login": "Usuario o contraseña incorrectos. Recuerda que tu usuario es nombre.apellido.",
        "inactive": "Tu cuenta está inactiva. Pide al superusuario del portal que la active.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.error_messages = self.error_messages.copy()
        if settings.AD_ENABLED:
            self.fields["username"].label = "Código corporativo"
            self.fields["username"].widget.attrs.update({
                "placeholder": "C27826 o E12345",
                "autocapitalize": "characters",
                "autocomplete": "username",
                "spellcheck": "false",
            })
            self.fields["password"].label = "Contraseña de Windows"
            self.fields["password"].widget.attrs["placeholder"] = "Ingresa tu contraseña de Windows"
            self.error_messages["invalid_login"] = (
                "Código o contraseña incorrectos. Verifica tus credenciales de Windows."
            )
            self.error_messages["inactive"] = self.error_messages["invalid_login"]

    def clean_username(self):
        username = (self.cleaned_data.get("username") or "").strip()
        return username.upper() if settings.AD_ENABLED else username.lower()

    def clean(self):
        try:
            return super().clean()
        except forms.ValidationError:
            # Django no distingue «inactiva» de «contraseña incorrecta»; aquí sí, si la clave es la correcta
            if not settings.AD_ENABLED:
                from django.contrib.auth import get_user_model
                user = get_user_model().objects.filter(username__iexact=self.cleaned_data.get("username", "")).first()
                if user and not user.is_active and user.check_password(self.cleaned_data.get("password") or ""):
                    raise forms.ValidationError(self.error_messages["inactive"], code="inactive")
            raise
