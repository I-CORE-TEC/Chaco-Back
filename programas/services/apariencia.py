"""Escrituras de las apariencias del link público (análisis 011).

Cada operación que cambia lo que se ve borra la clave cacheada de la predeterminada del programa, después del
commit: una lectura en el medio volvería a guardar lo viejo.
"""

import uuid
from pathlib import Path

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import transaction

from core.archivos import anotar_archivo_escrito, archivos_atomicos
from programas.models import AparienciaLinkPublico, ProgramaSiis
from programas.selectors.apariencia import (
    ARCHIVOS_PUBLICOS,
    apariencias_elegibles,
    clave_predeterminada,
    programa_id_de,
)

CAMPOS_ARCHIVO = tuple(ARCHIVOS_PUBLICOS.values())
MENSAJE_SISTEMA = "DATAÑACH es la apariencia del sistema: no se edita ni se archiva. Podés duplicarla."
SUFIJO_COPIA = " (copia)"


class AparienciaError(ValueError):
    """La operación no corresponde; el mensaje es para mostrar."""


def _refrescar_links(programa_id):
    transaction.on_commit(lambda: cache.delete(clave_predeterminada(programa_id)), robust=True)


def _bloquear(apariencia):
    """Relee la fila con candado. El programa se bloquea **primero**: es el candado de la predeterminada."""
    if apariencia.programa_id:
        ProgramaSiis.todos.select_for_update().get(pk=apariencia.programa_id)
    fila = AparienciaLinkPublico.objects.select_for_update().get(pk=apariencia.pk)
    if fila.es_sistema:
        raise AparienciaError(MENSAJE_SISTEMA)
    return fila


def _borrar_tras_commit(storage, nombre):
    transaction.on_commit(lambda: storage.delete(nombre), robust=True)


@archivos_atomicos
@transaction.atomic
def guardar(form, *, usuario):
    """Alta o edición desde un formulario ya validado. Los archivos reemplazados se borran al confirmar."""
    apariencia = form.instance
    anteriores = {}
    if apariencia.pk:
        fila = _bloquear(apariencia)
        anteriores = {campo: getattr(fila, campo) for campo in CAMPOS_ARCHIVO if getattr(fila, campo)}
        # Lo que decide otra acción se toma de la fila bloqueada, no de la que se leyó al abrir el formulario.
        apariencia.es_predeterminada, apariencia.estado = fila.es_predeterminada, fila.estado
    apariencia.modificado_por = usuario
    asignados = {campo: form.cleaned_data.get(campo) for campo in CAMPOS_ARCHIVO}
    apariencia = form.save()
    for campo, asignado in asignados.items():
        if asignado:
            anotar_archivo_escrito(getattr(apariencia, campo), asignado=asignado)
        anterior = anteriores.get(campo)
        if anterior and anterior.name != getattr(apariencia, campo).name:
            _borrar_tras_commit(anterior.storage, anterior.name)
    _refrescar_links(apariencia.programa_id)
    return apariencia


def _nombre_de_copia(programa_id, nombre):
    """«X (copia)», «X (copia 2)»… el primero libre en el programa, sin pasarse del largo de la columna."""
    largo = AparienciaLinkPublico._meta.get_field("nombre").max_length
    usados = {
        n.casefold()
        for n in AparienciaLinkPublico.objects.filter(programa_id=programa_id).values_list("nombre", flat=True)
    }
    numero = 1
    while True:
        sufijo = SUFIJO_COPIA if numero == 1 else f" (copia {numero})"
        candidato = f"{nombre[: largo - len(sufijo)].rstrip()}{sufijo}"
        if candidato.casefold() not in usados:
            return candidato
        numero += 1


@archivos_atomicos
@transaction.atomic
def duplicar(apariencia, *, programa, usuario):
    """Una copia activa en ``programa``, con sus **propios** archivos: borrar los de una no rompe la otra."""
    ProgramaSiis.objects.select_for_update().get(pk=programa.pk)
    copia = AparienciaLinkPublico.objects.get(pk=apariencia.pk)
    originales = {campo: getattr(copia, campo) for campo in CAMPOS_ARCHIVO if getattr(copia, campo)}
    copia.pk = None
    copia._state.adding = True
    copia.programa = programa
    copia.nombre = _nombre_de_copia(programa.pk, apariencia.nombre)
    copia.es_sistema = copia.es_predeterminada = False
    copia.estado = AparienciaLinkPublico.Estado.ACTIVA
    copia.clave_publica = uuid.uuid4()
    copia.modificado_por = usuario
    nuevos = {}
    for campo, original in originales.items():
        try:
            with original.open("rb") as contenido:
                nuevos[campo] = ContentFile(contenido.read(), name=f"copia{Path(original.name).suffix}")
        except FileNotFoundError:
            nuevos[campo] = ""  # el archivo ya no está en el disco: la copia hereda el logo de siempre
        setattr(copia, campo, nuevos[campo])
    copia.save()
    for campo, nuevo in nuevos.items():
        if nuevo:
            anotar_archivo_escrito(getattr(copia, campo), asignado=nuevo)
    return copia


@transaction.atomic
def marcar_predeterminada(apariencia, *, usuario):
    """La que usan los links del programa que no eligieron ninguna. Es una sola: la anterior deja de serlo."""
    fila = _bloquear(apariencia)
    if fila.archivada:
        raise AparienciaError("Una apariencia archivada no puede ser la predeterminada.")
    AparienciaLinkPublico.objects.filter(programa_id=fila.programa_id, es_predeterminada=True).exclude(
        pk=fila.pk
    ).update(es_predeterminada=False)
    fila.es_predeterminada = True
    fila.modificado_por = usuario
    fila.save(update_fields=["es_predeterminada", "modificado_por", "modificado"])
    _refrescar_links(fila.programa_id)
    return fila


@transaction.atomic
def archivar(apariencia, *, usuario):
    """Deja de ofrecerse. Los links que la eligieron la conservan; si era la predeterminada, el programa queda sin
    una y los que la heredaban pasan a DATAÑACH."""
    fila = _bloquear(apariencia)
    fila.estado = AparienciaLinkPublico.Estado.ARCHIVADA
    fila.es_predeterminada = False
    fila.modificado_por = usuario
    fila.save(update_fields=["estado", "es_predeterminada", "modificado_por", "modificado"])
    _refrescar_links(fila.programa_id)
    return fila


@transaction.atomic
def reactivar(apariencia, *, usuario):
    fila = _bloquear(apariencia)
    fila.estado = AparienciaLinkPublico.Estado.ACTIVA
    fila.modificado_por = usuario
    fila.save(update_fields=["estado", "modificado_por", "modificado"])
    return fila


def asignar(relevamiento, apariencia):
    """Cambia la apariencia de un link ya creado. ``None`` = la predeterminada del programa."""
    if relevamiento.tipo != relevamiento.Tipo.PUBLICO:
        raise AparienciaError("Solo los relevamientos con link público tienen apariencia.")
    if (
        apariencia is not None
        and not apariencias_elegibles([programa_id_de(relevamiento)], actual_id=relevamiento.apariencia_id)
        .filter(pk=apariencia.pk)
        .exists()
    ):
        raise AparienciaError("Esa apariencia no es de este programa o está archivada.")
    relevamiento.apariencia = apariencia
    relevamiento.save(update_fields=["apariencia", "modificado"])
