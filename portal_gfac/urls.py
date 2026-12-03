from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from comunicaciones.forms import IngresoForm


class IngresoView(auth_views.LoginView):
    template_name = "registration/login.html"
    authentication_form = IngresoForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        if not form.cleaned_data.get("recordar"):
            self.request.session.set_expiry(0)  # se cierra al cerrar el navegador
        return respuesta

admin.site.site_header = "Portal de Comunicaciones GFAC"
admin.site.site_title = "Portal GFAC"
admin.site.index_title = "Administración de la matriz y comunicaciones"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("ingresar/", IngresoView.as_view(), name="login"),

    path("salir/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("comunicaciones.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
