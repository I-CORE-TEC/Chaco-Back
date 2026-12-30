from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.rbac import requiere
from legajos.forms.vivienda import ViviendaForm
from legajos.models import Ciudadano
from legajos.services.viviendas import cargar_vivienda
from programas.services.legajo import opciones_de_vivienda


@login_required
@requiere("ciudadano.editar")
@require_POST
def vivienda_ciudadano(request, ciudadano_id):
    """Guarda dónde vive la persona, y con ella sus familiares marcados."""
    persona = get_object_or_404(Ciudadano, pk=ciudadano_id)
    casas, familiares = opciones_de_vivienda(persona, request.user)
    form = ViviendaForm(request.POST, casas=casas, familiares=[f["persona"] for f in familiares])
    url = reverse("legajos:ciudadano_detalle", args=[persona.pk])
    if not form.is_valid():
        errores = " ".join(error for lista in form.errors.values() for error in lista)
        messages.error(request, f"No se guardó la vivienda. {errores}")
        return redirect(url)
    datos = {campo: form.cleaned_data[campo] for campo in form.Meta.fields}
    cargar_vivienda(
        persona, form.convivientes_elegidos, datos, vivienda=form.casa_elegida, familiares=form.familiares.values()
    )
    messages.success(request, "Vivienda guardada.")
    return redirect(f"{url}?tab=familia")
