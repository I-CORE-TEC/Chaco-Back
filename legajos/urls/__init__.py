from django.urls import path

from ..views import alertas as views_alertas
from ..views import ciudadanos as views_ciudadanos
from ..views import ciudadanos_api as views_ciudadanos_api
from ..views import contactos_api as views_contactos_api
from ..views import dashboard_simple as views_simple
from ..views import derivacion as views_derivacion
from ..views import derivacion_programa as views_derivacion_programa
from ..views import dispositivos as views_dispositivos
from ..views import familiares as views_familiares
from ..views import viviendas as views_viviendas

app_name = "legajos"

urlpatterns = [
    path("", views_ciudadanos.CiudadanoListView.as_view(), name="lista"),
    path("nuevo/", views_ciudadanos.CiudadanoCreateView.as_view(), name="nuevo"),
    path("ciudadanos/", views_ciudadanos.CiudadanoListView.as_view(), name="ciudadanos"),
    path("ciudadanos/exportar-csv/", views_ciudadanos.ciudadanos_exportar_csv, name="ciudadanos_exportar_csv"),
    path("ciudadanos/buscar/", views_ciudadanos_api.ciudadano_buscar_api, name="ciudadano_buscar_api"),
    path("ciudadanos/nuevo/", views_ciudadanos.CiudadanoCreateView.as_view(), name="ciudadano_nuevo"),
    path("ciudadanos/confirmar/", views_ciudadanos.CiudadanoConfirmarView.as_view(), name="ciudadano_confirmar"),
    path("ciudadanos/manual/", views_ciudadanos.CiudadanoManualView.as_view(), name="ciudadano_manual"),
    path(
        "ciudadanos/sin-documento/",
        views_ciudadanos.CiudadanoSinDocumentoView.as_view(),
        name="ciudadano_sin_documento",
    ),
    path("ciudadanos/<int:pk>/", views_ciudadanos.CiudadanoDetailView.as_view(), name="ciudadano_detalle"),
    path(
        "ciudadanos/<int:ciudadano_id>/familiares/",
        views_familiares.agregar,
        name="ciudadano_familiar_agregar",
    ),
    path(
        "ciudadanos/<int:ciudadano_id>/familiares/<int:familiar_id>/quitar/",
        views_familiares.quitar,
        name="ciudadano_familiar_quitar",
    ),
    path(
        "ciudadanos/<int:ciudadano_id>/vivienda/",
        views_viviendas.vivienda_ciudadano,
        name="ciudadano_vivienda",
    ),
    path("ciudadanos/<int:pk>/editar/", views_ciudadanos.CiudadanoUpdateView.as_view(), name="ciudadano_editar"),
    path(
        "ciudadanos/<int:ciudadano_id>/dispositivos/",
        views_dispositivos.dispositivos_ciudadano,
        name="dispositivos_ciudadano",
    ),
    path(
        "ciudadanos/<int:ciudadano_id>/derivar-programa/",
        views_derivacion.derivar_programa_view,
        name="derivar_programa",
    ),
    path("reportes/", views_simple.reportes_view, name="reportes"),
    path("reportes/exportar-csv/", views_simple.exportar_reportes_csv, name="exportar_csv"),
    path(
        "derivaciones-ciudadano/<int:derivacion_id>/aceptar/",
        views_derivacion_programa.aceptar_derivacion_programa,
        name="derivacion_ciudadano_aceptar",
    ),
    path(
        "derivaciones-ciudadano/<int:derivacion_id>/rechazar/",
        views_derivacion_programa.rechazar_derivacion_programa,
        name="derivacion_ciudadano_rechazar",
    ),
    # `test-contactos/` y `test-api/` quedaron
    # desmontadas junto con `alertas/debug/` y `alertas/test/`: eran rutas de prueba
    # publicadas en el backoffice (SEC-19, auditoría oct-2026).
    path("<uuid:legajo_id>/subir-archivos/", views_contactos_api.subir_archivos_legajo, name="subir_archivos"),
    path("<uuid:legajo_id>/archivos/", views_contactos_api.archivos_legajo_api, name="archivos_legajo"),
    path(
        "ciudadanos/<int:ciudadano_id>/archivos/",
        views_contactos_api.archivos_ciudadano_api,
        name="archivos_ciudadano",
    ),
    path(
        "ciudadanos/<int:ciudadano_id>/subir-archivos/",
        views_contactos_api.subir_archivos_ciudadano,
        name="subir_archivos_ciudadano",
    ),
    # El dueño va en la URL: `archivos/<id>/eliminar/` borraba cualquier adjunto
    # del sistema por id, sin mirar de quién era (SEC-10, auditoría oct-2026).
    path(
        "ciudadanos/<int:ciudadano_id>/archivos/<int:archivo_id>/eliminar/",
        views_contactos_api.eliminar_archivo_ciudadano,
        name="eliminar_archivo_ciudadano",
    ),
    path(
        "<uuid:legajo_id>/archivos/<int:archivo_id>/eliminar/",
        views_contactos_api.eliminar_archivo_legajo,
        name="eliminar_archivo_legajo",
    ),
    path(
        "ciudadanos/<int:ciudadano_id>/alertas/",
        views_contactos_api.alertas_ciudadano_api,
        name="alertas_ciudadano",
    ),
    path("alertas/<int:alerta_id>/cerrar/", views_contactos_api.cerrar_alerta_api, name="cerrar_alerta_ciudadano"),
    path("alertas/", views_alertas.alertas_dashboard, name="alertas_dashboard"),
    path("alertas/<int:alerta_id>/cerrar-ajax/", views_alertas.cerrar_alerta_ajax, name="cerrar_alerta_ajax"),
    path("alertas/count/", views_alertas.alertas_count_ajax, name="alertas_count_ajax"),
    path("alertas/preview/", views_alertas.alertas_preview_ajax, name="alertas_preview_ajax"),
]
