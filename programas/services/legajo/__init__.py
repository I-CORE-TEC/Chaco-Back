"""Qué aporta cada programa al legajo del ciudadano: su solapa, sus filas del Resumen y sus hechos del Historial.

Un programa nuevo se suma escribiendo su :class:`~programas.services.legajo.base.AporteAlLegajo` y agregándolo a
:data:`~programas.services.legajo.programas.PROGRAMAS`; la ficha (`legajos.selectors.ciudadanos`) y el listado no se
tocan. El orden es el de la barra de solapas, el del Resumen y el de los badges del listado.
"""

from .becas import AporteBecas
from .familia import AporteFamilia
from .insumos import AporteInsumos
from .programas import PROGRAMAS, programas_por_ciudadano

__all__ = ["APORTES", "aportes_del_legajo", "opciones_de_vivienda", "programas_por_ciudadano"]

APORTES = (*PROGRAMAS, AporteInsumos, AporteFamilia)


def aportes_del_legajo(ciudadano, user):
    """Los aportes que ``user`` ve de ``ciudadano``: con permiso **y** con registros."""

    todos = {}
    for clase in APORTES:
        todos[clase.id] = clase(ciudadano, user, todos)
    return [aporte for aporte in todos.values() if aporte.permitido(user) and aporte.hay_registros()]


def opciones_de_vivienda(ciudadano, user, aportes=None):
    """``(casas, familiares)`` entre los que se elige dónde y con quién vive ``ciudadano``."""

    if aportes is None:
        aportes = {}
        for clase in (AporteBecas, AporteFamilia):
            aportes[clase.id] = clase(ciudadano, user, aportes)
    familia = aportes[AporteFamilia.id]
    return familia.casas, familia.familiares
