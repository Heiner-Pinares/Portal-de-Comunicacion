from django.urls import path

from . import views, vistas_ia, vistas_usuarios

app_name = "comunicaciones"

urlpatterns = [
    # Pestaña 1 · Comunicar
    path("", views.comunicar, name="comunicar"),
    path("flyer/plantilla/", views.plantilla_flyer, name="plantilla_flyer"),
    path("api/grupos-destinatarios/", views.crear_grupo_destinatarios, name="crear_grupo_destinatarios"),
    path("api/ia/whatsapp/", vistas_ia.sugerir_whatsapp, name="sugerir_whatsapp_ia"),
    path("lanzada/<int:pk>/", views.lanzada, name="lanzada"),
    path("lanzada/<int:pk>/whatsapp/", views.marcar_whatsapp, name="marcar_whatsapp"),
    path("lanzada/<int:pk>/teams/", views.confirmar_teams, name="confirmar_teams"),
    path("lanzada/<int:pk>/sharepoint/", views.marcar_landing, name="marcar_landing"),
    path("lanzada/<int:pk>/sharepoint/archivo/", views.archivo_sharepoint, name="archivo_sharepoint"),
    # Pestaña 2 · Histórico
    path("historico/", views.historico, name="historico"),
    path("historico/exportar/", views.exportar_historico, name="exportar_historico"),
    path("historico/<int:pk>/", views.detalle, name="detalle"),
    path("historico/<int:pk>/borrar/", views.borrar_comunicacion, name="borrar_comunicacion"),
    path("historico/<int:pk>/recordar/", views.recordar, name="recordar"),
    path("historico/<int:pk>/flyer/archivo/", views.archivo_flyer, name="archivo_flyer"),
    path("historico/<int:pk>/flyer/", views.ver_flyer, name="ver_flyer"),
    path("historico/<int:pk>/soy/", views.soy, name="soy"),
    path("historico/<int:pk>/exportar/", views.exportar_detalle, name="exportar_detalle"),
    path("c/<uuid:token>/", views.abrir, name="abrir"),
    # Pestaña 3 · Matriz de comunicación
    path("matriz/", views.matriz, name="matriz"),
    path("matriz/exportar/", views.exportar_matriz, name="exportar_matriz"),
    path("matriz/subir/", views.subir_matriz, name="subir_matriz"),
    # Usuarios (solo Superusuarios)
    path("usuarios/", vistas_usuarios.usuarios, name="usuarios"),
    path("usuarios/nuevo/", vistas_usuarios.usuario_nuevo, name="usuario_nuevo"),
    path("usuarios/<int:pk>/editar/", vistas_usuarios.usuario_editar, name="usuario_editar"),
    path("usuarios/<int:pk>/eliminar/", vistas_usuarios.usuario_eliminar, name="usuario_eliminar"),
]
