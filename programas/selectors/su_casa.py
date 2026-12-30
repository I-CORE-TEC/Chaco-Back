"""Lo que el revisor de Becas ve de la casa del titular del caso (Cambio 716)."""

from core.edad import edad_en_anios
from core.rbac import puede
from legajos.services.viviendas import ocupacion
from programas.models import Formulario
from programas.services.autorizacion import (
    convocatorias_visibles,
    programa_becas,
    sin_formularios_publicos_si_no_puede,
)
from programas.services.estadias import CAP_VER_CIUDADANO

#: Cuántos casos de convivientes se nombran en el aviso.
CASOS_EN_EL_AVISO = 5


def _casos_de(user, personas):
    """Los casos de ``personas`` que el revisor puede abrir: el alcance va en la consulta, antes del tope."""
    programa = programa_becas(user)
    visibles = Formulario.objects.filter(
        ciudadano__in=personas,
        relevamiento__convocatoria__in=convocatorias_visibles(user, programa=programa),
    )
    return (
        sin_formularios_publicos_si_no_puede(visibles, user, programa=programa)
        .select_related("ciudadano", "relevamiento__convocatoria")
        .order_by("-pk")[:CASOS_EN_EL_AVISO]
    )


def su_casa(user, formulario):
    """``None`` sin ``ciudadano.ver``, sin titular o sin vivienda."""
    titular = formulario.ciudadano
    if titular is None or titular.vivienda_id is None or not puede(user, CAP_VER_CIUDADANO):
        return None
    casa = titular.vivienda
    habitantes = list(casa.habitantes.order_by("apellido", "nombre", "pk"))
    otros = [persona for persona in habitantes if persona.pk != titular.pk]
    return {
        "casa": casa,
        "titular": titular,
        "total": len(habitantes),
        "ocupacion": ocupacion(len(habitantes), casa.cuartos),
        "personas": [{"persona": p, "edad": edad_en_anios(p.fecha_nacimiento)} for p in otros],
        "casos": list(_casos_de(user, otros)),
    }
