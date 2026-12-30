from django.contrib import admin

from .models import (Area, Comunicacion, DatosMatriz, Destinatario, Envio, GrupoDestinatarios, Medio, PlantillaWhatsApp, Recepcion,
                     TipoComunicacion, Visualizacion)


class SoloLectura:
    """La matriz no se modifica a mano: se actualiza subiendo el Excel oficial en la pestaña Matriz."""

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Medio)
class MedioAdmin(SoloLectura, admin.ModelAdmin):
    list_display = ("nombre", "codigo", "automatico", "orden")


class PlantillaInline(SoloLectura, admin.StackedInline):
    model = PlantillaWhatsApp
    extra = 0


@admin.register(TipoComunicacion)
class TipoAdmin(SoloLectura, admin.ModelAdmin):
    list_display = ("tema", "categoria", "audiencia_sugerida", "lista_medios", "medios_matriz", "con_plantilla", "orden")
    list_filter = ("categoria", "audiencia_sugerida", "medios")
    filter_horizontal = ("medios",)
    search_fields = ("tema", "nombre_corto", "tema_oficial")
    inlines = [PlantillaInline]

    @admin.display(description="Medios en el portal")
    def lista_medios(self, obj):
        return ", ".join(m.nombre_corto for m in obj.medios.all()) or "No va por el portal"

    @admin.display(boolean=True, description="Plantilla WhatsApp")
    def con_plantilla(self, obj):
        return obj.plantillas.exists()


@admin.register(PlantillaWhatsApp)
class PlantillaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "tipo", "orden")
    list_filter = ("tipo__categoria",)


@admin.register(Area)
class AreaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "nombre_corto")


@admin.register(Destinatario)
class DestinatarioAdmin(admin.ModelAdmin):
    list_display = ("nombre", "codigo", "cargo", "area", "ip", "es_jefatura", "administra_portal", "activo")
    list_filter = ("area", "es_jefatura", "administra_portal", "activo")
    list_editable = ("ip", "es_jefatura", "activo")
    search_fields = ("nombre", "codigo", "correo", "cargo", "ip")


@admin.register(GrupoDestinatarios)
class GrupoDestinatariosAdmin(admin.ModelAdmin):
    list_display = ("nombre", "total_miembros", "activo", "creado_por", "actualizado_en")
    list_filter = ("activo",)
    search_fields = ("nombre", "miembros__nombre", "miembros__correo")
    filter_horizontal = ("miembros",)
    readonly_fields = ("creado_por", "creado_en", "actualizado_en")

    @admin.display(description="Integrantes")
    def total_miembros(self, obj):
        return obj.miembros.count()


class EnvioInline(admin.TabularInline):
    model = Envio
    extra = 0
    readonly_fields = ("medio", "estado", "fecha_envio", "detalle")
    can_delete = False


class RecepcionInline(admin.TabularInline):
    model = Recepcion
    extra = 0
    readonly_fields = ("destinatario", "recibio_por", "recibido", "visto_en", "recordatorios")
    exclude = ("token", "ultimo_recordatorio")
    can_delete = False


class VisualizacionInline(admin.TabularInline):
    model = Visualizacion
    extra = 0
    fields = ("nombre", "ip", "origen", "veces", "abrio_flyer", "primera", "ultima")
    readonly_fields = ("ip", "origen", "veces", "abrio_flyer", "primera", "ultima")


@admin.register(Comunicacion)
class ComunicacionAdmin(admin.ModelAdmin):
    list_display = ("titulo", "tipo", "grupo_destinatarios", "area", "lanzado_por_nombre", "fecha", "urgente", "borrada_en")
    list_filter = ("tipo__categoria", "grupo_destinatarios", "area", "urgente", ("borrada_en", admin.EmptyFieldListFilter))
    search_fields = ("titulo", "mensaje")
    date_hierarchy = "fecha"
    inlines = [EnvioInline, VisualizacionInline, RecepcionInline]
    readonly_fields = ("fecha", "lanzado_por", "lanzado_por_nombre", "borrada_en", "borrada_por")
    actions = ("restaurar_comunicaciones",)

    @admin.action(permissions=["change"], description="Restaurar en el Histórico")
    def restaurar_comunicaciones(self, request, queryset):
        total = queryset.filter(borrada_en__isnull=False).update(borrada_en=None, borrada_por=None)
        if total == 1:
            self.message_user(request, "Se restauró una comunicación en el Histórico.")
        elif total:
            self.message_user(request, f"Se restauraron {total} comunicaciones en el Histórico.")


@admin.register(DatosMatriz)
class DatosMatrizAdmin(SoloLectura, admin.ModelAdmin):
    list_display = ("codigo", "version", "fecha", "importado_en")
    readonly_fields = ("importado_en",)
