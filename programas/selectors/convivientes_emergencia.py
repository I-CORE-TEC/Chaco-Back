"""Quiénes viven en la casa del responsable de un caso, para tildar quiénes se evacúan (Cambio 714)."""

from core.edad import edad_en_anios
from legajos.models import Ciudadano
from programas.services.ingreso import buscar_ciudadano_por_documento
from programas.services.situacion_emergencia import EDAD_MAYOR, EDAD_MENOR


def _casillero(edad, genero):
    """El campo de cantidad del Formulario 1 donde se cuenta, o ``""`` si al legajo le falta edad o sexo."""
    if edad is None or genero not in ("F", "M"):
        return ""
    tramo = "menores" if edad < EDAD_MENOR else "adultos" if edad < EDAD_MAYOR else "mayores"
    return f"{tramo}_{genero.lower()}"


def convivientes_del_responsable(documento):
    responsable = buscar_ciudadano_por_documento(documento) if documento else None
    if responsable is None or responsable.vivienda_id is None:
        return []
    otros = (
        Ciudadano.objects.filter(vivienda_id=responsable.vivienda_id, activo=True)
        .exclude(pk=responsable.pk)
        .order_by("apellido", "nombre")
    )
    personas = []
    for persona in otros:
        edad = edad_en_anios(persona.fecha_nacimiento)
        personas.append(
            {
                "nombre": f"{persona.nombre} {persona.apellido}",
                "edad": edad,
                "casillero": _casillero(edad, persona.genero),
            }
        )
    return personas
