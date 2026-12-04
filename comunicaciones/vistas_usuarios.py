"""Pestaña «Usuarios»: cuentas de acceso y datos de cada persona. Solo para Superusuarios."""
import re
from functools import wraps

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render

from .middleware import USUARIO_PORTAL
from .models import Area, Destinatario
from .usuarios import partes_del_nombre, usuario_sugerido

User = get_user_model()
ROLES = [("usuario", "Usuario"), ("superusuario", "Superusuario")]


def solo_superusuario(vista):
    @wraps(vista)
    @login_required
    def envoltura(request, *args, **kwargs):
        if not getattr(request, "es_admin", False):
            return render(request, "comunicaciones/sin_permiso.html", status=403)
        return vista(request, *args, **kwargs)
    return envoltura


class UsuarioForm(forms.Form):
    nombre = forms.CharField(label="Nombre completo", max_length=120,
                             widget=forms.TextInput(attrs={"placeholder": "Nombres y apellidos"}))
    codigo = forms.CharField(label="Código (CC)", max_length=20,
                             widget=forms.TextInput(attrs={"placeholder": "C28134", "style": "text-transform: uppercase"}))
    usuario = forms.CharField(label="Usuario de acceso", max_length=150, required=False,
                              widget=forms.TextInput(attrs={"placeholder": "Vacío: se arma como nombre.apellido",
                                                            "autocapitalize": "none", "spellcheck": "false"}))
    correo = forms.EmailField(label="Correo", required=False,
                              widget=forms.EmailInput(attrs={"placeholder": "Vacío: código@claro.com.pe"}))
    cargo = forms.CharField(label="Posición", max_length=120, required=False)
    area = forms.ModelChoiceField(label="Área", queryset=Area.objects.all(), empty_label="Elige el área")
    gerencia = forms.CharField(label="Gerencia", max_length=120, initial="Facturación a Clientes")
    direccion = forms.CharField(label="Dirección", max_length=120, initial="Operaciones Comerciales")
    jefe = forms.ModelChoiceField(label="Jefatura", required=False, empty_label="Sin jefatura",
                                  queryset=Destinatario.objects.filter(activo=True).order_by("nombre"))
    es_jefatura = forms.BooleanField(label="Recibe lo marcado «Solo jefaturas»", required=False)
    activo = forms.BooleanField(label="Activo", required=False, initial=True)
    restablecer = forms.BooleanField(label="Restablecer la contraseña a su código C", required=False)

    def __init__(self, *args, persona=None, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.persona, self.user = persona, user
        if persona:
            self.fields["jefe"].queryset = self.fields["jefe"].queryset.exclude(pk=persona.pk)
        if settings.AD_ENABLED:
            del self.fields["usuario"]
            del self.fields["restablecer"]
        elif not user:
            del self.fields["restablecer"]  # una cuenta nueva siempre empieza con su código C

    def clean_codigo(self):
        codigo = self.cleaned_data["codigo"].strip().upper()
        patron = settings.AD_USERNAME_REGEX if settings.AD_ENABLED else r"[A-Z0-9]+"
        if not re.fullmatch(patron, codigo):
            raise forms.ValidationError("Usa un código corporativo válido, por ejemplo C28134 o E12345.")
        otros = Destinatario.objects.filter(codigo=codigo)
        if self.persona:
            otros = otros.exclude(pk=self.persona.pk)
        if otros.exists():
            raise forms.ValidationError(f"El código {codigo} ya es de {otros.first().nombre}.")
        cuentas = User.objects.filter(username__iexact=codigo)
        if self.user:
            cuentas = cuentas.exclude(pk=self.user.pk)
        if settings.AD_ENABLED and cuentas.exists():
            raise forms.ValidationError("Ya existe una cuenta asociada a ese código corporativo.")
        return codigo

    def clean_usuario(self):
        usuario = self.cleaned_data["usuario"].strip().lower()
        if not usuario:
            return ""
        if not re.fullmatch(r"[a-z0-9._-]+", usuario):
            raise forms.ValidationError("Usa minúsculas, números, punto o guion, por ejemplo alessandra.lopez.")
        otros = User.objects.filter(username__iexact=usuario)
        if self.user:
            otros = otros.exclude(pk=self.user.pk)
        if otros.exists() or usuario == USUARIO_PORTAL:
            raise forms.ValidationError("Ese usuario ya existe.")
        return usuario

    def clean_correo(self):
        correo = self.cleaned_data["correo"].strip()
        if correo:
            otros = Destinatario.objects.filter(correo__iexact=correo)
            if self.persona:
                otros = otros.exclude(pk=self.persona.pk)
            if otros.exists():
                raise forms.ValidationError(f"Ese correo ya es de {otros.first().nombre}.")
        return correo


def _inicial(persona, user):
    if persona:
        return {
            "nombre": persona.nombre, "codigo": persona.codigo, "usuario": user.username if user else "",
            "correo": persona.correo, "cargo": persona.cargo, "area": persona.area_id, "gerencia": persona.gerencia,
            "direccion": persona.direccion, "jefe": persona.jefe_id, "es_jefatura": persona.es_jefatura,
            "activo": persona.activo,
        }
    return {"nombre": user.get_full_name() or user.username, "usuario": user.username, "correo": user.email,
            "activo": user.is_active}


@transaction.atomic
def _guardar(form, persona, user):
    d = form.cleaned_data
    persona = persona or Destinatario()
    persona.nombre = " ".join(d["nombre"].split())
    persona.codigo = d["codigo"]
    persona.correo = d["correo"] or f"{d['codigo']}@{settings.PORTAL_DOMINIO_CORREO}"
    persona.cargo = d["cargo"]
    persona.area = d["area"]
    persona.gerencia = d["gerencia"]
    persona.direccion = d["direccion"]
    persona.jefe = d["jefe"]
    persona.es_jefatura = d["es_jefatura"]
    persona.activo = d["activo"]
    persona.save()

    nueva = user is None
    if nueva:
        user = User(username=d["codigo"] if settings.AD_ENABLED else (d.get("usuario") or usuario_sugerido(persona.nombre)))
    elif settings.AD_ENABLED:
        user.username = d["codigo"]
    elif d.get("usuario"):
        user.username = d["usuario"]
    nombre, ap1, ap2 = partes_del_nombre(persona.nombre)
    user.first_name, user.last_name = nombre[:150], " ".join(p for p in (ap1, ap2) if p)[:150]
    user.email = persona.correo
    user.is_active = persona.activo
    es_admin_ad = bool(
        settings.AD_ENABLED and d["codigo"] in settings.PORTAL_ADMIN_CODIGOS
    )
    user.is_superuser = user.is_staff = es_admin_ad
    if settings.AD_ENABLED:
        if user.has_usable_password():
            user.set_unusable_password()
    elif nueva or d.get("restablecer"):
        user.set_password(persona.codigo)
    user.save()
    if persona.usuario_id != user.pk:
        persona.usuario = user
        persona.save(update_fields=["usuario"])
    return persona, user, nueva


@solo_superusuario
def usuarios(request):
    q = request.GET.get("q", "").strip()
    rol = request.GET.get("rol", "")
    qs = (User.objects.exclude(username=USUARIO_PORTAL)
          .select_related("destinatario__area", "destinatario__jefe")
          .order_by("first_name", "last_name", "username"))
    if q:
        for palabra in q.split():
            qs = qs.filter(Q(first_name__icontains=palabra) | Q(last_name__icontains=palabra)
                           | Q(username__icontains=palabra) | Q(email__icontains=palabra)
                           | Q(destinatario__nombre__icontains=palabra) | Q(destinatario__codigo__icontains=palabra)
                           | Q(destinatario__cargo__icontains=palabra) | Q(destinatario__area__nombre__icontains=palabra)
                           | Q(destinatario__jefe__nombre__icontains=palabra))
    if rol == "superusuario":
        qs = qs.filter(is_superuser=True)
    elif rol == "usuario":
        qs = qs.filter(is_superuser=False)
    pagina = Paginator(qs.distinct(), 50).get_page(request.GET.get("pagina"))
    return render(request, "comunicaciones/usuarios.html", {
        "seccion": "usuarios", "pagina": pagina, "total": pagina.paginator.count, "q": q, "rol": rol, "roles": ROLES,
    })


@solo_superusuario
def usuario_nuevo(request):
    form = UsuarioForm(request.POST or None, initial={"activo": True})
    if request.method == "POST" and form.is_valid():
        persona, user, _ = _guardar(form, None, None)
        if settings.AD_ENABLED:
            texto = f"Se creó el usuario {user.username}. Ingresará con su contraseña de Windows."
        else:
            texto = f"Se creó el usuario {user.username}. Su contraseña inicial es su código {persona.codigo}."
        messages.success(request, texto)
        return redirect("comunicaciones:usuarios")
    return render(request, "comunicaciones/usuario_form.html", {"seccion": "usuarios", "form": form, "nuevo": True})


@solo_superusuario
def usuario_editar(request, pk):
    # El perfil de Superusuario no se edita desde aquí (se crea con «crear_superusuario»)
    user = get_object_or_404(User.objects.exclude(username=USUARIO_PORTAL).filter(is_superuser=False), pk=pk)
    persona = getattr(user, "destinatario", None)
    form = UsuarioForm(request.POST or None, initial=_inicial(persona, user), persona=persona, user=user)
    if request.method == "POST" and form.is_valid():
        persona, user, _ = _guardar(form, persona, user)
        texto = f"Se guardaron los cambios de {persona.nombre}."
        if form.cleaned_data.get("restablecer"):
            texto += f" Su contraseña volvió a ser su código {persona.codigo}."
        messages.success(request, texto)
        return redirect("comunicaciones:usuarios")
    return render(request, "comunicaciones/usuario_form.html",
                  {"seccion": "usuarios", "form": form, "nuevo": False, "cuenta": user, "persona": persona})


@solo_superusuario
def usuario_eliminar(request, pk):
    user = get_object_or_404(User.objects.exclude(username=USUARIO_PORTAL).filter(is_superuser=False), pk=pk)
    persona = getattr(user, "destinatario", None)
    nombre = persona.nombre if persona else (user.get_full_name() or user.username)
    if user == request.user:
        messages.error(request, "No puedes eliminar tu propio usuario.")
        return redirect("comunicaciones:usuarios")
    if request.method == "POST":
        try:
            with transaction.atomic():
                if persona:
                    persona.delete()
                user.delete()
            messages.success(request, f"Se eliminó el usuario de {nombre}.")
        except ProtectedError:
            # Tiene comunicaciones recibidas: se conserva como evidencia y solo se desactiva
            if persona:
                persona.activo = False
                persona.save(update_fields=["activo"])
            user.is_active = False
            user.save(update_fields=["is_active"])
            messages.success(request, f"{nombre} tiene comunicaciones registradas, así que se desactivó en lugar de "
                                      "borrarse para conservar la evidencia.")
        return redirect("comunicaciones:usuarios")
    return render(request, "comunicaciones/usuario_eliminar.html",
                  {"seccion": "usuarios", "cuenta": user, "persona": persona, "nombre": nombre})
