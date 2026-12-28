"""La pantalla suelta de Becas de un ciudadano (issue #80): hoy es la solapa «Becas» del legajo."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.urls import reverse

from core.rbac import requiere


@login_required
@requiere("ciudadano.ver")
def becas_ciudadano_detalle(request, pk):
    return redirect(f"{reverse('legajos:ciudadano_detalle', args=[pk])}?tab=becas")
