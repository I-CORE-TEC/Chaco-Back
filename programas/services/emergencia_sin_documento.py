"""Quien no tiene documento, en Emergencia: su alta desde el Formulario 1 y desde la ficha.

La persona entra al legajo con su código (``legajos.services.sin_documento``). Reemplaza la D-10
del Cambio 469: sin DNI también se asigna cama. Acá solo se traduce lo que mandan los formularios
—nombres de lugar, sexo— y se frena un posible legajo repetido.
"""

from django.core.exceptions import ValidationError

from core.rbac import puede
from legajos.services.sin_documento import (
    LOCALIDAD_DE_OTRA_PROVINCIA,
    crear_sin_documento,
    legajos_parecidos,
    lugar_por_nombre,
    validar_datos,
)

#: El nombre del dato en los formularios de Emergencia, por cada campo del servicio de legajos.
CAMPOS = {
    "genero": "sexo",
    "provincia": "provincia_nacimiento",
    "localidad": "localidad_nacimiento",
    "pais": "pais_nacimiento",
}
DNI_Y_SIN_DOCUMENTO = "Borrá el DNI o desmarcá «No tiene documento»."
YA_PUEDE_TENER_LEGAJO = "Puede que ya tenga legajo (mismo apellido y fecha de nacimiento){detalle}. "
QUE_HACER = "Si es esa persona, cargá su código o su DNI; si es otra, marcá «Es otra persona»."
MAXIMO_PARECIDOS = 3


def _datos_de_alta(datos):
    """``(datos para crear_sin_documento, errores por campo del formulario)``."""

    nombre_localidad = datos.get("localidad_nacimiento") or ""
    pais = (datos.get("pais_nacimiento") or "").strip()
    provincia, localidad = lugar_por_nombre(datos.get("provincia_nacimiento"), nombre_localidad)
    alta = {
        "nombre": datos.get("nombre"),
        "apellido": datos.get("apellido"),
        "genero": datos.get("sexo"),
        "fecha_nacimiento": datos.get("fecha_nacimiento"),
        "provincia": provincia,
        "localidad": localidad,
        "pais": pais,
    }
    errores = {CAMPOS.get(campo, campo): mensaje for campo, mensaje in validar_datos(alta).items()}
    if nombre_localidad and provincia and localidad is None:
        errores["localidad_nacimiento"] = LOCALIDAD_DE_OTRA_PROVINCIA
    return alta, errores


def alta_sin_documento(datos, usuario):
    """El legajo nuevo de quien no tiene documento, o `ValidationError` por campo.

    ``datos``: ``nombre``, ``apellido``, ``sexo``, ``fecha_nacimiento`` (`date`),
    ``provincia_nacimiento`` y ``localidad_nacimiento`` por nombre, o ``pais_nacimiento``, y
    ``otra_persona``. Los legajos parecidos solo se nombran a quien tiene ``ciudadano.ver``.
    """

    alta, errores = _datos_de_alta(datos)
    if errores:
        raise ValidationError(errores)
    if not datos.get("otra_persona"):
        parecidos = legajos_parecidos(alta["apellido"], alta["fecha_nacimiento"])
        if parecidos:
            detalle = ""
            if puede(usuario, "ciudadano.ver"):
                detalle = ": " + ", ".join(
                    f"{persona.nombre_completo} ({persona.documento_rotulado})"
                    for persona in parecidos[:MAXIMO_PARECIDOS]
                )
            raise ValidationError({"otra_persona": YA_PUEDE_TENER_LEGAJO.format(detalle=detalle) + QUE_HACER})
    return crear_sin_documento(alta)
