from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm

from .models import Area, Audiencia, Comunicacion, Medio, TipoComunicacion


def tipos_del_portal():
    """Tipos de la matriz que tienen al menos un medio del portal."""
    return (TipoComunicacion.objects.exclude(audiencia_sugerida=Audiencia.INDIVIDUAL)
            .filter(medios__isnull=False).distinct())


FORMATOS_FLYER = ("png", "jpg", "jpeg")


class NuevaComunicacionForm(forms.ModelForm):
    medios = forms.ModelMultipleChoiceField(
        queryset=Medio.objects.all(), widget=forms.CheckboxSelectMultiple,
        error_messages={"required": "Elige al menos un medio."},
    )

    class Meta:
        model = Comunicacion
        fields = ["tipo", "audiencia", "area", "lanzado_por_nombre", "titulo", "subtitulo", "mensaje",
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
        self.fields["audiencia"].choices = [(Audiencia.JEFATURAS, "Solo jefaturas"), (Audiencia.GERENCIA, "Toda la gerencia")]
        self.fields["area"].queryset = Area.objects.all()
        self.fields["area"].empty_label = "Elige el área"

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
            fuera = [m.nombre for m in medios if m.pk not in permitidos]
            if fuera:
                self.add_error("medios", f"La matriz no permite {', '.join(fuera)} para «{tipo.tema}».")
            if not any(m.codigo == Medio.WHATSAPP for m in medios):
                datos["mensaje_whatsapp"] = ""
            if any(m.codigo == Medio.LANDING for m in medios) and not datos.get("flyer") and "flyer" not in self.errors:
                self.add_error("flyer", "Para publicar en la Landing (SharePoint) sube el flyer en PNG o JPG.")
        return datos


class IngresoForm(AuthenticationForm):
    """Usuario nombre.apellido (sin importar mayúsculas) y contraseña."""

    recordar = forms.BooleanField(required=False, label="Recordarme")
    error_messages = {
        "invalid_login": "Usuario o contraseña incorrectos. Recuerda que tu usuario es nombre.apellido.",
        "inactive": "Tu cuenta está inactiva. Pide al superusuario del portal que la active.",
    }

    def clean_username(self):
        return (self.cleaned_data.get("username") or "").strip().lower()

    def clean(self):
        try:
            return super().clean()
        except forms.ValidationError:
            # Django no distingue «inactiva» de «contraseña incorrecta»; aquí sí, si la clave es la correcta
            from django.contrib.auth import get_user_model
            user = get_user_model().objects.filter(username__iexact=self.cleaned_data.get("username", "")).first()
            if user and not user.is_active and user.check_password(self.cleaned_data.get("password") or ""):
                raise forms.ValidationError(self.error_messages["inactive"], code="inactive")
            raise
