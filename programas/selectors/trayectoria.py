"""Trayectoria de una persona en el programa Dispositivos (solapa del legajo, P16).

Lee de `Estadia` —la permanencia de la persona en cada dispositivo— y **no filtra por el
alcance de quien mira**: cualquiera del programa ve la trayectoria completa, abiertas y
cerradas, en cualquier institución de la red (decisión §4.11 de la propuesta v2). Lo que
limita lo que se ve adentro es la sensibilidad de cada sección, no el alcance.

Sensibilidad en el MVP
----------------------

Esta lectura solo trae datos de la estadía misma: institución, tipo, fechas, estado y
motivo de egreso **del catálogo** (`Estadia.motivo`). Una institución de ubicación reservada no se nombra a quien no la
tiene en su alcance (`nombre_publicable`). Las observaciones del egreso
(`Estadia.motivo_egreso`) son texto libre, pueden traer datos sensibles y **no** van acá.

Ninguno de esos datos es una sección sensible, porque las secciones sensibles son las
de la ficha de ingreso (salud, consumo, violencia), que todavía no se guardan contra la
estadía. **Cuando existan, no se agregan acá:** la ficha pasa por la sección bloqueada del
arquetipo Revisión, que decide `bloqueada` por capacidad en la vista y no manda los datos
al template. Que esta función no devuelva campos de la ficha es lo que garantiza que no
puedan filtrarse; el test de la solapa lo afirma.

Es una vista de lectura. El enlace al detalle exige `ciudadano.ver` y el mismo alcance
de `dispositivo.ver` que P7; se resuelve para toda la página, nunca por fila.
"""

from django.core.paginator import Paginator
from django.db.models import Exists, OuterRef
from django.urls import reverse
from django.utils import timezone

from core import rbac
from programas.models import Estadia
from programas.services.dispositivos import dispositivos_visibles
from programas.services.estadias import estado_visible

#: Estadías por página. La trayectoria de una persona crece sin techo; el tope es de la vista.
POR_PAGINA = 10


#: Lo que se lee en lugar del nombre de una institución de protección.
UBICACION_RESERVADA = "Ubicación reservada"


def ubicacion_de(registro):
    """«Pabellón A · A-02» de una estadía o una reserva, o vacío si no tiene plaza identificable."""
    if registro.plaza_id is None:
        return ""
    return f"{registro.plaza.sector.nombre} · {registro.plaza.codigo}"


def nombre_publicable(dispositivo):
    """``(nombre, tipo, publicable)``: una institución de ubicación reservada no se nombra, ni ella ni su tipo.

    La solapa se ve sin filtro por alcance: sin esto, cualquiera del programa leía en qué refugio de protección
    está una persona. Quien la tiene en su alcance la abre desde la fila de su estadía.
    """
    if dispositivo.tipo.ubicacion_reservada:
        return UBICACION_RESERVADA, "", False
    return dispositivo.nombre, dispositivo.tipo.nombre, True


def _fila(estadia):
    # Texto y tono salen de la tabla única de `programas.services.estadias`, la misma del detalle del dispositivo.
    estado, tono = estado_visible(estadia)
    en_alcance = getattr(estadia, "puede_ver_detalle", False)
    nombre, tipo, publicable = nombre_publicable(estadia.dispositivo)
    if en_alcance:
        nombre, tipo, publicable = estadia.dispositivo.nombre, estadia.dispositivo.tipo.nombre, True
    fila = {
        "dispositivo": nombre,
        "tipo": tipo,
        "ubicacion": ubicacion_de(estadia) if publicable else "",
        "ingreso": estadia.fecha_ingreso,
        "egreso": estadia.fecha_egreso,
        "estado": estado,
        "tono": tono,
        "motivo": estadia.motivo.nombre if estadia.motivo_id else "",
    }
    if en_alcance:
        fila["url_estadia"] = reverse("dispositivos:estadia_detalle", args=[estadia.dispositivo_id, estadia.pk])
    return fila


def _texto_hoy(estadia):
    """La frase de la alerta «Hoy»: dónde está alojada la persona y desde cuándo."""
    if estadia is None:
        return "sin estadía activa en la red."
    desde = timezone.localtime(estadia.fecha_ingreso).strftime("%d/%m/%Y")
    nombre, _tipo, publicable = nombre_publicable(estadia.dispositivo)
    if not publicable:
        return f"alojada en una institución de ubicación reservada desde el {desde}."
    ubicacion = ubicacion_de(estadia)
    donde = f"{nombre} ({ubicacion})" if ubicacion else nombre
    return f"alojada en {donde} desde el {desde}."


def trayectoria_de(ciudadano, pagina=None, *, usuario=None):
    """La trayectoria de `ciudadano`: página de filas, contadores y la estadía de hoy.

    Tres consultas, sin importar cuántas estadías tenga: el COUNT del paginador, la
    página con `dispositivo`, su tipo, la plaza y su sector ya traídos, y la estadía
    abierta. El alcance del detalle se anota con EXISTS en la lectura de la página,
    sin otra consulta por estadía. Los contadores salen del COUNT, no del recorte.
    """
    base = Estadia.objects.filter(ciudadano=ciudadano).select_related("dispositivo__tipo", "plaza__sector", "motivo")
    activa = base.activas().first()
    if usuario is not None and rbac.puede(usuario, "ciudadano.ver"):
        base = base.annotate(
            puede_ver_detalle=Exists(dispositivos_visibles(usuario).filter(pk=OuterRef("dispositivo_id")))
        )
    paginador = Paginator(base, POR_PAGINA)
    pagina_obj = paginador.get_page(pagina)
    filas = [_fila(e) for e in pagina_obj.object_list]
    # El `Page` solo lleva la paginación (número, contador, anterior/siguiente): se le
    # cambian las instancias por las filas ya recortadas, así que ni un
    # `{% for e in page_obj %}` puede tocar las observaciones del egreso, la clave de
    # alojamiento ni quién registró cada movimiento.
    pagina_obj.object_list = filas
    return {
        "page_obj": pagina_obj,
        "filas": filas,
        "n_estadias": paginador.count,
        "hay_activa": activa is not None,
        "hoy": _texto_hoy(activa),
    }
