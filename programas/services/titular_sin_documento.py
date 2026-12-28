"""El titular de un caso de Becas que se inscribió sin documento (Cambio 702).

Mientras nadie valida su identidad, el caso guarda lo declarado en ``datos_identificacion``
con la marca ``sin_documento`` y el lugar de nacimiento **por nombre** en ``nacimiento``. El
legajo y su código nacen recién al validarla (B-SEG-04).
"""

from __future__ import annotations

from django.db.models import Q
from django.utils.dateparse import parse_date

from core.provincias import sin_tildes
from legajos.services.sin_documento import (
    LOCALIDAD_DE_OTRA_PROVINCIA,
    crear_sin_documento,
    legajos_parecidos,
    lugar_por_nombre,
    validar_datos,
)
from programas.models import Formulario
from programas.services.personas import fecha_iso

#: ``origen`` de la identificación del paso 1 de quien no tiene documento.
ORIGEN_SIN_DOCUMENTO = "sin_documento"


def datos_sin_documento(formulario):
    """Lo declarado por quien no tiene documento, o ``None`` si el caso no es de esos o ya tiene legajo."""
    datos = formulario.datos_identificacion
    if formulario.ciudadano_id or not isinstance(datos, dict) or not datos.get("sin_documento"):
        return None
    return datos


def _fecha(datos):
    return parse_date(fecha_iso(datos.get("fecha_nacimiento")) or "")


def crear_legajo_declarado(datos):
    """El legajo con código, con lo que declaró la persona. Lanza `ValidationError` si algo no sirve."""
    lugar = datos.get("nacimiento") or {}
    provincia, localidad = lugar_por_nombre(lugar.get("provincia"), lugar.get("localidad"))
    return crear_sin_documento(
        {
            "nombre": datos.get("nombre"),
            "apellido": datos.get("apellido"),
            "genero": datos.get("sexo"),
            "fecha_nacimiento": _fecha(datos),
            "provincia": provincia,
            "localidad": localidad,
            "pais": lugar.get("pais"),
        }
    )


def errores_declarados(datos):
    """``{campo: mensaje}`` de lo que impediría crear el legajo con lo declarado (la app de campo)."""
    lugar = datos.get("nacimiento")
    lugar = lugar if isinstance(lugar, dict) else {}
    provincia, localidad = lugar_por_nombre(lugar.get("provincia"), lugar.get("localidad"))
    errores = validar_datos(
        {
            "nombre": datos.get("nombre"),
            "apellido": datos.get("apellido"),
            "genero": datos.get("sexo"),
            "fecha_nacimiento": _fecha(datos),
            "provincia": provincia,
            "localidad": localidad,
            "pais": lugar.get("pais"),
        }
    )
    if "genero" in errores or datos.get("sexo") not in (None, "", "F", "M", "X"):
        errores["sexo"] = errores.pop("genero", "El sexo es F, M o X.")
    if lugar.get("localidad") and provincia and localidad is None:
        errores["localidad"] = LOCALIDAD_DE_OTRA_PROVINCIA
    return errores


def legajos_candidatos(formulario):
    """Los legajos que pueden ser de esta persona: mismo apellido y fecha de nacimiento."""
    datos = datos_sin_documento(formulario)
    fecha = _fecha(datos) if datos else None
    return legajos_parecidos(datos.get("apellido"), fecha) if fecha else []


def _persona(nombre, apellido):
    return tuple(" ".join(sin_tildes(str(texto or "")).lower().split()) for texto in (nombre, apellido))


def _declarado(caso):
    return caso.datos_identificacion if isinstance(caso.datos_identificacion, dict) else {}


def _caso_de_la_misma_persona(formulario, datos):
    """El primer caso sin DNI de la convocatoria, anterior a este, con el mismo nombre, apellido y fecha."""
    fecha = fecha_iso(datos.get("fecha_nacimiento"))
    buscada = _persona(datos.get("nombre"), datos.get("apellido"))
    casos = (
        Formulario.objects.filter(
            Q(ciudadano__isnull=True, datos_identificacion__fecha_nacimiento=fecha)
            | Q(ciudadano__codigo_sin_documento__isnull=False, ciudadano__fecha_nacimiento=_fecha(datos)),
            relevamiento__convocatoria=formulario.relevamiento.convocatoria_id,
            dni_titular="",
            pk__lt=formulario.pk,
        )
        .exclude(estado=Formulario.Estado.RECHAZADO)
        .select_related("ciudadano")
        .only("datos_identificacion", "ciudadano__nombre", "ciudadano__apellido")
        .order_by("pk")
    )
    for caso in casos:
        legajo = caso.ciudadano
        declarado = _declarado(caso)
        nombre, apellido = (
            (legajo.nombre, legajo.apellido) if legajo else (declarado.get("nombre"), declarado.get("apellido"))
        )
        if _persona(nombre, apellido) == buscada:
            return caso
    return None


def marcar_si_se_repite(formulario):
    """Marca el caso recién inscripto si la persona ya tenía otro sin DNI en la convocatoria.

    Sin DNI no hay con qué bloquear un duplicado: el caso entra igual y lo resuelve la revisión.
    Al link no se le dice nada. Va después del insert y sin su lock: recorre los casos sin
    documento de la convocatoria. Repetirla no cambia un caso ya marcado o ya resuelto.
    """
    datos = datos_sin_documento(formulario)
    if not datos or not _fecha(datos) or formulario.duplicado_de_id or formulario.conflicto_resuelto:
        return
    previo = _caso_de_la_misma_persona(formulario, datos)
    if previo:
        marcar_duplicado(formulario, previo)


def marcar_duplicado(formulario, previo):
    formulario.conflicto_duplicado = True
    formulario.duplicado_de = previo
    formulario.save(update_fields=["conflicto_duplicado", "duplicado_de", "modificado"])
