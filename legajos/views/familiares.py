from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.rbac import requiere
from legajos.forms.familiar import FamiliarForm
from legajos.models import Ciudadano
from legajos.services.familiares import agregar_familiar, quitar_familiar


def _al_grupo_familiar(persona):
    return redirect(f"{reverse('legajos:ciudadano_detalle', args=[persona.pk])}?tab=familia")


@login_required
@requiere("ciudadano.editar")
@require_POST
def agregar(request, ciudadano_id):
    persona = get_object_or_404(Ciudadano, pk=ciudadano_id)
    form = FamiliarForm(request.POST)
    try:
        if not form.is_valid():
            raise ValidationError(" ".join(error for lista in form.errors.values() for error in lista))
        otra = agregar_familiar(persona, **form.cleaned_data)
    except ValidationError as error:
        messages.error(request, f"No se agregó el familiar. {' '.join(error.messages)}")
    else:
        messages.success(request, f"{otra.nombre_completo} quedó en el grupo familiar.")
    return _al_grupo_familiar(persona)


@login_required
@requiere("ciudadano.editar")
@require_POST
def quitar(request, ciudadano_id, familiar_id):
    persona = get_object_or_404(Ciudadano, pk=ciudadano_id)
    quitar_familiar(persona, get_object_or_404(Ciudadano, pk=familiar_id))
    messages.success(request, "Vínculo quitado.")
    return _al_grupo_familiar(persona)
