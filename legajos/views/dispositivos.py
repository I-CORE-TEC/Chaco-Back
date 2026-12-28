from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.urls import reverse

from core.rbac import requiere


@login_required
@requiere("ciudadano.ver")
def dispositivos_ciudadano(request, ciudadano_id):
    """La pantalla que tenía la trayectoria: es la solapa «Dispositivos» del legajo. Queda por los enlaces guardados.

    No decide nada sobre Dispositivos: quien no es del programa llega al legajo y no ve la solapa.
    """
    parametros = request.GET.copy()
    parametros.pop("tab", None)
    resto = f"&{parametros.urlencode()}" if parametros else ""
    return redirect(f"{reverse('legajos:ciudadano_detalle', args=[ciudadano_id])}?tab=dispositivos{resto}")
