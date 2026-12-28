"""Apariencias del link público: listado, editor con vista previa y acciones (análisis 011)."""

from copy import copy
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from core.paginacion import POR_PAGINA
from core.rbac import requiere
from portal.services.vista_previa import PANTALLAS, html_de_vista_previa
from programas.forms_apariencia import AparienciaForm, AparienciaRelevamientoForm
from programas.models import AparienciaLinkPublico, Relevamiento
from programas.selectors.apariencia import (
    apariencia_efectiva,
    apariencias_visibles,
    contar_links,
    links_abiertos,
    url_con_sesion,
    valores_efectivos,
)
from programas.services import apariencia as servicio
from programas.services.autorizacion import (
    CAP_APARIENCIA_GESTIONAR,
    assert_alcance_relevamiento,
    convocatorias_visibles,
    programas_siis_visibles,
    puede_gestionar_apariencias,
    sin_relevamientos_publicos_si_no_puede,
)

CAP_RELEVAMIENTO_VER = "becas.relevamiento.ver"
CAP_RELEVAMIENTO_EDITAR = "becas.relevamiento.editar"
#: Cuántos links se nombran en el aviso de impacto; el resto se cuenta.
LINKS_NOMBRADOS = 5


def gestiona_apariencias(vista):
    """Sesión y ``becas.apariencia.gestionar`` **evaluada en Becas**: ``@requiere`` solo no mira el programa."""

    @login_required
    @requiere(CAP_APARIENCIA_GESTIONAR)
    @wraps(vista)
    def envuelta(request, *args, **kwargs):
        if not puede_gestionar_apariencias(request.user):
            raise PermissionDenied("No puede gestionar las apariencias del link público.")
        return vista(request, *args, **kwargs)

    return envuelta


def _apariencia(request, pk):
    """La del ``pk`` si es de un programa que el usuario ve; si no, 404."""
    return get_object_or_404(apariencias_visibles(request.user).select_related("programa"), pk=pk)


def _vista_previa(url, pantalla_inicial):
    """Contexto de ``components/_vista_previa_link.html``: la primera pantalla ya viene dibujada."""
    return {"vista_previa": {"url": url, "pantallas": PANTALLAS, "html": pantalla_inicial}}


@gestiona_apariencias
@require_GET
def apariencia_lista(request):
    estado = request.GET.get("estado", AparienciaLinkPublico.Estado.ACTIVA)
    nombre = request.GET.get("nombre", "").strip()
    programa = request.GET.get("programa", "")
    apariencias = apariencias_visibles(request.user).select_related("programa", "modificado_por")
    if estado in AparienciaLinkPublico.Estado.values:
        apariencias = apariencias.filter(estado=estado)
    if nombre:
        apariencias = apariencias.filter(nombre__icontains=nombre)
    if programa.isdecimal():
        apariencias = apariencias.filter(programa_id=programa)
    # DATAÑACH al final: es el respaldo, no una más.
    apariencias = apariencias.order_by("es_sistema", "programa__nombre", "-es_predeterminada", "nombre", "pk")
    page_obj = Paginator(apariencias, POR_PAGINA).get_page(request.GET.get("page"))
    page_obj.object_list = contar_links(page_obj.object_list)
    return render(
        request,
        "programas/becas/apariencias/lista.html",
        {
            "page_obj": page_obj,
            "apariencias": page_obj.object_list,
            "programas": programas_siis_visibles(request.user),
            "estados": AparienciaLinkPublico.Estado.choices,
            "filtro_nombre": nombre,
            "estado_actual": estado,
            "programa_actual": programa,
        },
    )


def _efectiva_en_pantalla(form, guardada):
    """Lo que se ve con lo que hay en el formulario. Los archivos salen de ``guardada``, salvo los que se quitan."""
    if not form.is_bound:
        return valores_efectivos(guardada, url_archivo=url_con_sesion)
    tentativa = form.apariencia_tentativa()
    if guardada is not None:
        tentativa.clave_publica, tentativa.modificado = guardada.clave_publica, guardada.modificado
        for campo in servicio.CAMPOS_ARCHIVO:
            if f"{campo}-clear" not in form.data:
                setattr(tentativa, campo, getattr(guardada, campo))
    return valores_efectivos(tentativa, url_archivo=url_con_sesion)


def _editor(request, form, apariencia=None):
    efectiva = _efectiva_en_pantalla(form, apariencia)
    contexto = {"form": form, "apariencia": apariencia, "links_nombrados": [], "links_restantes": 0}
    if apariencia is not None:
        links = links_abiertos(apariencia)
        # Se cuentan todos, porque todos cambian; se nombran solo los que quien edita puede abrir.
        propios = links.filter(convocatoria__in=convocatorias_visibles(request.user))
        nombrados = list(sin_relevamientos_publicos_si_no_puede(propios, request.user)[:LINKS_NOMBRADOS])
        total = links.count()
        contexto.update(links_total=total, links_nombrados=nombrados, links_restantes=total - len(nombrados))
        url = reverse("becas:apariencia_vista_previa_edicion", args=[apariencia.pk])
    else:
        url = reverse("becas:apariencia_vista_previa_nueva")
    contexto.update(_vista_previa(url, html_de_vista_previa(efectiva, "paso1")))
    return render(request, "programas/becas/apariencias/form.html", contexto)


def _guardar(request, form, mensaje):
    """Guarda y vuelve a la lista. ``None`` si otro guardado tomó el nombre en el medio."""
    try:
        apariencia = servicio.guardar(form, usuario=request.user)
    except IntegrityError:
        form.add_error("nombre", "Ya hay una apariencia con ese nombre en el programa.")
        return None
    messages.success(request, mensaje.format(nombre=apariencia.nombre))
    return redirect("becas:apariencias")


@gestiona_apariencias
def apariencia_crear(request):
    form = AparienciaForm(request.POST or None, request.FILES or None, programas=programas_siis_visibles(request.user))
    if request.method == "POST" and form.is_valid():
        respuesta = _guardar(request, form, "Apariencia «{nombre}» creada.")
        if respuesta:
            return respuesta
    return _editor(request, form)


@gestiona_apariencias
def apariencia_editar(request, pk):
    apariencia = _apariencia(request, pk)
    if apariencia.es_sistema:
        messages.error(request, servicio.MENSAJE_SISTEMA)
        return redirect("becas:apariencia_detalle", pk=pk)
    # Validar el formulario escribe sobre su instancia: el título, el aviso y la vista previa salen de lo guardado.
    guardada = copy(apariencia)
    form = AparienciaForm(request.POST or None, request.FILES or None, instance=apariencia)
    if request.method == "POST" and form.is_valid():
        respuesta = _guardar(request, form, "Apariencia «{nombre}» guardada.")
        if respuesta:
            return respuesta
    return _editor(request, form, guardada)


@gestiona_apariencias
@require_GET
def apariencia_detalle(request, pk):
    apariencia = _apariencia(request, pk)
    contar_links([apariencia])
    url = reverse("becas:apariencia_vista_previa", args=[pk])
    efectiva = valores_efectivos(apariencia, url_archivo=url_con_sesion)
    contexto = _vista_previa(url, html_de_vista_previa(efectiva, "paso1"))
    return render(request, "programas/becas/apariencias/detalle.html", {"apariencia": apariencia, **contexto})


@gestiona_apariencias
@require_GET
def apariencia_vista_previa(request, pk):
    efectiva = valores_efectivos(_apariencia(request, pk), url_archivo=url_con_sesion)
    return JsonResponse({"html": html_de_vista_previa(efectiva, request.GET.get("pantalla"))})


@gestiona_apariencias
@require_POST
def apariencia_vista_previa_edicion(request, pk=None):
    """La vista previa de lo que hay en el editor. No guarda ni recibe imágenes: las nuevas las pinta el navegador."""
    guardada = _apariencia(request, pk) if pk else None
    form = AparienciaForm(request.POST, instance=copy(guardada), programas=programas_siis_visibles(request.user))
    efectiva = _efectiva_en_pantalla(form, guardada)
    return JsonResponse({"html": html_de_vista_previa(efectiva, request.POST.get("pantalla"))})


def _accion(request, pk, operacion, mensaje):
    apariencia = _apariencia(request, pk)
    try:
        resultado = operacion(apariencia)
    except servicio.AparienciaError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, mensaje.format(nombre=resultado.nombre))
    return redirect("becas:apariencias")


@gestiona_apariencias
@require_POST
def apariencia_duplicar(request, pk):
    apariencia = _apariencia(request, pk)
    if apariencia.es_sistema:
        # La copia necesita un programa: el alta ya arranca con los valores de DATAÑACH.
        return redirect("becas:apariencia_crear")
    copia = servicio.duplicar(apariencia, programa=apariencia.programa, usuario=request.user)
    messages.success(request, f"Se creó «{copia.nombre}». Cambiá lo que necesites.")
    return redirect("becas:apariencia_editar", pk=copia.pk)


@gestiona_apariencias
@require_POST
def apariencia_archivar(request, pk):
    return _accion(
        request, pk, lambda a: servicio.archivar(a, usuario=request.user), "Apariencia «{nombre}» archivada."
    )


@gestiona_apariencias
@require_POST
def apariencia_reactivar(request, pk):
    return _accion(
        request, pk, lambda a: servicio.reactivar(a, usuario=request.user), "Apariencia «{nombre}» activa de nuevo."
    )


@gestiona_apariencias
@require_POST
def apariencia_predeterminada(request, pk):
    return _accion(
        request,
        pk,
        lambda a: servicio.marcar_predeterminada(a, usuario=request.user),
        "«{nombre}» es la predeterminada: la usan los links que no eligieron otra.",
    )


# --- Desde el relevamiento -------------------------------------------------------------------------------


def _relevamiento_publico(request, pk):
    relevamiento = get_object_or_404(
        Relevamiento.objects.select_related("convocatoria__segmento__programa", "convocatoria__diseno", "apariencia"),
        pk=pk,
        tipo=Relevamiento.Tipo.PUBLICO,
    )
    assert_alcance_relevamiento(request.user, relevamiento)
    return relevamiento


@login_required
@requiere(CAP_RELEVAMIENTO_VER)
@require_GET
def relevamiento_ver_link(request, pk):
    """«Ver cómo se ve»: las pantallas del link sin inscribir a nadie."""
    relevamiento = _relevamiento_publico(request, pk)
    efectiva = apariencia_efectiva(relevamiento)
    contexto = _vista_previa(
        reverse("becas:relevamiento_vista_previa", args=[pk]), html_de_vista_previa(efectiva, "paso1", relevamiento)
    )
    return render(
        request,
        "programas/becas/apariencias/ver_link.html",
        {"relevamiento": relevamiento, "efectiva": efectiva, **contexto},
    )


@login_required
@requiere(CAP_RELEVAMIENTO_VER)
@require_GET
def relevamiento_vista_previa(request, pk):
    relevamiento = _relevamiento_publico(request, pk)
    html = html_de_vista_previa(apariencia_efectiva(relevamiento), request.GET.get("pantalla"), relevamiento)
    return JsonResponse({"html": html})


@login_required
@requiere(CAP_RELEVAMIENTO_EDITAR)
@require_POST
def relevamiento_cambiar_apariencia(request, pk):
    relevamiento = _relevamiento_publico(request, pk)
    form = AparienciaRelevamientoForm(request.POST, relevamiento=relevamiento)
    if form.is_valid():
        try:
            servicio.asignar(relevamiento, form.cleaned_data["apariencia"])
        except servicio.AparienciaError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "Apariencia del link actualizada. Ya se ve en el link.")
    else:
        messages.error(request, next(iter(form.errors.values()))[0])
    return redirect("becas:relevamiento_detalle", pk=pk)
