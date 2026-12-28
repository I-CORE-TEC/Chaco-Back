"""El titular de un caso de Becas que se inscribió sin documento (Cambio 702).

Mientras nadie valida su identidad, el caso guarda lo declarado en ``datos_identificacion``
con la marca ``sin_documento`` y el lugar de nacimiento **por nombre** en ``nacimiento``. El
legajo y su código nacen recién al validarla (B-SEG-04).
"""

from __future__ import annotations

from django.db.models import Q
from django.utils.dateparse import parse_date

from core.models import Localidad, Provincia
from core.provincias import sin_tildes
from legajos.services.sin_documento import crear_sin_documento, legajos_parecidos
from programas.models import Formulario
from programas.services.personas import fecha_iso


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
    provincia = localidad = None
    if lugar.get("provincia"):
        provincia = Provincia.objects.filter(nombre=lugar["provincia"]).order_by("pk").first()
    if provincia and lugar.get("localidad"):
        localidad = (
            Localidad.objects.filter(nombre=lugar["localidad"], municipio__provincia=provincia).order_by("pk").first()
        )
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


def legajos_candidatos(formulario):
    """Los legajos que pueden ser de esta persona: mismo apellido y fecha de nacimiento."""
    datos = datos_sin_documento(formulario)
    fecha = _fecha(datos) if datos else None
    return legajos_parecidos(datos.get("apellido"), fecha) if fecha else []


def _persona(nombre, apellido, fecha):
    return tuple(" ".join(sin_tildes(str(texto or "")).lower().split()) for texto in (nombre, apellido, fecha))


def caso_de_la_misma_persona(convocatoria, datos):
    """El primer caso de la convocatoria con el mismo nombre, apellido y fecha de nacimiento, sin DNI, o ``None``.

    Sin DNI no hay con qué bloquear un duplicado: el caso entra igual y queda marcado para que
    lo resuelva la revisión. Al link no se le dice nada.
    """
    buscada = _persona(datos.get("nombre"), datos.get("apellido"), fecha_iso(datos.get("fecha_nacimiento")))
    casos = (
        Formulario.objects.filter(relevamiento__convocatoria=convocatoria, dni_titular="")
        .exclude(estado=Formulario.Estado.RECHAZADO)
        .filter(Q(ciudadano__isnull=True) | Q(ciudadano__codigo_sin_documento__isnull=False))
        .select_related("ciudadano")
        .only(
            "datos_identificacion",
            "ciudadano__nombre",
            "ciudadano__apellido",
            "ciudadano__fecha_nacimiento",
        )
        .order_by("pk")
    )
    for caso in casos:
        if caso.ciudadano_id:
            legajo = caso.ciudadano
            persona = _persona(legajo.nombre, legajo.apellido, legajo.fecha_nacimiento)
        else:
            declarado = caso.datos_identificacion if isinstance(caso.datos_identificacion, dict) else {}
            persona = _persona(
                declarado.get("nombre"), declarado.get("apellido"), fecha_iso(declarado.get("fecha_nacimiento"))
            )
        if persona == buscada:
            return caso
    return None
