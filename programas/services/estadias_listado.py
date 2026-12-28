"""Listado de estadías de un dispositivo: contador, filtros, píldoras y la página que dibuja la tabla.

Lo usan la ficha de la institución, la solapa Estadías del edificio y la API de la app.
"""

from django.core.paginator import Paginator
from django.db.models import Q

from core.paginacion import POR_PAGINA
from programas.models import Estadia
from programas.selectors.buscar_estadias import q_buscar_estadias
from programas.selectors.estadia_origen_emergencia import q_estadias_de_emergencia
from programas.services.estadias import estado_visible

POR_PAGINA_ESTADIAS = POR_PAGINA

#: Valores del filtro «Estado»: vacío = las alojadas (lo que se mira todo el día).
FILTRO_ALOJADAS = ""
FILTRO_EGRESADAS = Estadia.Estado.EGRESADA
FILTRO_TODAS = "TODAS"
FILTRO_ORIGEN_EMERGENCIA = "emergencia"


def contar_alojadas(dispositivo, *, q_alcance=None):
    """Las personas alojadas hoy (estadías activas): el contador de la solapa. Una consulta.

    ``q_alcance`` es el acote por edificio sobre ``Estadia`` (``q_edificios_en_alcance``).
    """

    return (
        Estadia.objects.activas()
        .filter(dispositivo=dispositivo)
        .filter(q_alcance if q_alcance is not None else Q())
        .count()
    )


def normalizar_filtros(estado, sector, sector_ids):
    """Lleva lo que llegó por la URL a valores que el servicio entiende; lo ajeno se descarta."""

    estado = estado if estado in (FILTRO_EGRESADAS, FILTRO_TODAS) else FILTRO_ALOJADAS
    texto = str(sector)
    # Solo dígitos ASCII: `isdigit()` acepta «²» (y `int()` lo rechaza con un 500) y `int()`
    # acepta dígitos de otros alfabetos, espacios y signos que una URL armada a mano puede traer.
    sector = int(texto) if texto.isascii() and texto.isdecimal() else None
    return estado, sector if sector in sector_ids else None


def pildoras_de_estadias(estado, sector, sectores, origen=None):
    """Las píldoras de la fila de filtros, armadas acá porque el componente no decide nada.

    «Sector» solo aparece si el dispositivo tiene sectores: una píldora con «Todos» como única
    opción no filtra nada. «Origen» solo se arma si la pantalla lo pide (``origen`` distinto de ``None``, Cambio 575).
    """

    pildoras = [
        {
            "nombre": "estado",
            "etiqueta": "Estado",
            "todos": "Alojadas",
            "opciones": [(FILTRO_EGRESADAS, "Egresadas"), (FILTRO_TODAS, "Todas")],
            "valor": estado,
        },
    ]
    if sectores:
        pildoras.append(
            {
                "nombre": "sector",
                "etiqueta": "Sector",
                "todos": "Todos",
                "opciones": [(fila["pk"], fila["nombre"]) for fila in sectores],
                "valor": sector or "",
            }
        )
    if origen is not None:
        pildoras.append(
            {
                "nombre": "origen",
                "etiqueta": "Origen",
                "todos": "Todas",
                "opciones": [(FILTRO_ORIGEN_EMERGENCIA, "Emergencia")],
                "valor": origen,
            }
        )
    return pildoras


def estadias_del_dispositivo(
    dispositivo,
    *,
    estado=FILTRO_ALOJADAS,
    sector=None,
    pagina=1,
    q_alcance=None,
    origen="",
    buscar="",
    por_pagina=POR_PAGINA_ESTADIAS,
):
    """La página de estadías del dispositivo, lista para dibujar.

    Trae a la persona y a la plaza con su sector en la misma consulta y solo las columnas
    que la tabla muestra. A cada estadía de la página le deja ``estado_texto`` y ``tono`` (de
    la tabla única de `programas.services.estadias`), para que el template no decida nada.
    """

    consulta = (
        Estadia.objects.filter(dispositivo=dispositivo)
        .filter(q_alcance if q_alcance is not None else Q())
        .select_related("ciudadano", "plaza__sector")
        .only(
            "id",
            "estado",
            "fecha_ingreso",
            "fecha_egreso",
            "ciudadano__id",
            "ciudadano__nombre",
            "ciudadano__apellido",
            "ciudadano__dni",
            "ciudadano__codigo_sin_documento",
            "plaza__id",
            "plaza__codigo",
            "plaza__sector__id",
            "plaza__sector__nombre",
        )
        .order_by("-fecha_ingreso", "-id")
    )
    if estado == FILTRO_EGRESADAS:
        consulta = consulta.filter(estado=Estadia.Estado.EGRESADA)
    elif estado != FILTRO_TODAS:
        consulta = consulta.filter(estado=Estadia.Estado.ACTIVA)
    if sector:
        consulta = consulta.filter(plaza__sector_id=sector)
    if origen == FILTRO_ORIGEN_EMERGENCIA:
        consulta = consulta.filter(q_estadias_de_emergencia())
    busqueda = q_buscar_estadias(buscar)
    if busqueda is not None:
        consulta = consulta.filter(busqueda)
    pagina_de_estadias = Paginator(consulta, por_pagina).get_page(pagina)
    # Recorrer el `Page` lo materializa en una lista, así que los atributos llegan al template.
    for estadia in pagina_de_estadias:
        estadia.estado_texto, estadia.tono = estado_visible(estadia)
    return pagina_de_estadias
