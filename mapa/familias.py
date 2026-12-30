"""Las capas «Familias» y «Densidad poblacional» del mapa, armadas a partir de las viviendas cargadas.

- Familias: un pin por vivienda con los apellidos de quienes viven ahí. Son datos personales: solo para quien
  además de `mapa.ver` tiene `ciudadano.ver`.
- Densidad: totales por localidad, sin nombres ni domicilios. El centro del círculo sale de sus viviendas,
  redondeado a dos decimales (~1 km) para que en una zona con pocas casas no señale ninguna.

Cuentan las personas activas con vivienda cargada: no es la población de la zona.
"""

from collections import Counter
from itertools import groupby
from operator import itemgetter

from django.urls import reverse

from legajos.models import Ciudadano
from legajos.services.viviendas import ocupacion
from programas.services.situacion_emergencia import tamano_de_circulo

CAPA_FAMILIAS = "familia"
CAPA_DENSIDAD = "densidad"
GRUPO_HACINADA = "hacinada"
GRUPO_SIN_HACINAMIENTO = "sin-hacinamiento"
CHIPS_FAMILIAS = [
    (GRUPO_HACINADA, "Con hacinamiento", "fa-triangle-exclamation"),
    (GRUPO_SIN_HACINAMIENTO, "Sin hacinamiento", "fa-house"),
]
#: Los pines aparecen al acercar el mapa y la densidad se apaga en ese mismo paso.
ZOOM_FAMILIAS = 14
#: Desde cuántas viviendas críticas una localidad se pinta en rojo (con menos, en naranja).
CRITICAS_EN_ROJO = 10


def _plural(numero, palabra):
    return f"{numero} {palabra}{'' if numero == 1 else 's'}"


def _viviendas():
    """Las viviendas con alguien viviendo, con sus habitantes. Una sola consulta, sean cuantas sean."""
    campos = ("domicilio", "latitud", "longitud", "cuartos", "localidad_id", "localidad__nombre")
    filas = (
        Ciudadano.objects.filter(activo=True, vivienda__isnull=False)
        .order_by("vivienda__domicilio", "vivienda_id", "apellido", "pk")
        .values_list("vivienda_id", "apellido", "pk", *(f"vivienda__{campo}" for campo in campos))
    )
    for vivienda_id, grupo in groupby(filas, key=itemgetter(0)):
        grupo = list(grupo)
        casa = {"pk": vivienda_id, **dict(zip(campos, grupo[0][3:]))}
        yield casa, [(apellido, pk) for _, apellido, pk, *_ in grupo]


def _pin(casa, habitantes):
    apellidos = [apellido for apellido, _ in Counter(a for a, _ in habitantes).most_common()]
    familia = " y ".join(apellidos[:2]) + (" y otras" if len(apellidos) > 2 else "")
    datos = ocupacion(len(habitantes), casa["cuartos"])
    hacinada = datos["tono"] == "danger"
    cuartos = _plural(casa["cuartos"], "cuarto") if casa["cuartos"] else "cuartos sin cargar"
    primero = next(pk for apellido, pk in habitantes if apellido == apellidos[0])
    return {
        "id": f"vivienda-{casa['pk']}",
        "capa": CAPA_FAMILIAS,
        "grupo": GRUPO_HACINADA if hacinada else GRUPO_SIN_HACINAMIENTO,
        "lat": float(casa["latitud"]),
        "lng": float(casa["longitud"]),
        "etiqueta": f"{apellidos[0]} · {len(habitantes)}",
        "icono": "fa-house",
        "tono": "danger" if hacinada else "brand",
        "titulo": f"Flia. {familia}",
        "subtitulo": ", ".join(parte for parte in (casa["domicilio"], casa["localidad__nombre"]) if parte),
        "meta": f"{_plural(len(habitantes), 'persona')}, {cuartos}",
        "dato": datos["por_cuarto"],
        "dato_tono": datos["tono"],
        "datos": [
            ["Personas", str(len(habitantes))],
            ["Cuartos", str(casa["cuartos"] or "—")],
            ["Por cuarto", datos["por_cuarto"] or "—"],
        ],
        "url": reverse("legajos:ciudadano_detalle", args=[primero]),
        "url_texto": "Abrir legajo",
        "zoom_min": ZOOM_FAMILIAS,
    }


def _zona(localidad_id, zona, maximo, *, ve_familias):
    lats, lngs = zip(*zona["puntos"])
    criticas = zona["criticas"]
    tono = "danger" if criticas >= CRITICAS_EN_ROJO else "warning" if criticas else "success"
    datos = [["Viviendas", str(zona["viviendas"])], ["Personas", str(zona["personas"])], ["Críticas", str(criticas)]]
    sin_ubicar = zona["viviendas"] - len(zona["puntos"])
    if sin_ubicar:
        datos.append(["Sin ubicar", _plural(sin_ubicar, "vivienda")])
    return {
        "id": f"zona-{localidad_id}",
        "capa": CAPA_DENSIDAD,
        "lat": round(sum(lats) / len(lats), 2),
        "lng": round(sum(lngs) / len(lngs), 2),
        "forma": "circulo",
        "tamano": tamano_de_circulo(zona["personas"], maximo),
        "tono": tono,
        "icono": "fa-people-roof",
        "titulo": zona["nombre"],
        "etiqueta": zona["nombre"],
        "rotulo": f"{zona['nombre']} · {criticas}",
        "subtitulo": "Viviendas cargadas en el sistema",
        "meta": f"{_plural(zona['viviendas'], 'vivienda')} · {_plural(zona['personas'], 'persona')}",
        "dato": str(criticas),
        "dato_tono": tono,
        "datos": datos,
        "acciones": [{"accion": "acercar", "texto": "Ver las familias", "icono": "fa-magnifying-glass-plus"}]
        if ve_familias
        else [],
        "zoom_max": ZOOM_FAMILIAS - 1,
    }


def familias_y_densidad(*, ve_familias):
    """``(pines, zonas, resumen)``. ``pines`` queda vacío si quien mira no puede ver ciudadanos."""
    pines, zonas = [], {}
    resumen = {"viviendas": 0, "sin_ubicar": 0, "sin_localidad": 0, "personas": 0}
    for casa, habitantes in _viviendas():
        ubicada = casa["latitud"] is not None and casa["longitud"] is not None
        resumen["viviendas"] += 1
        resumen["sin_ubicar"] += not ubicada
        if ubicada and ve_familias:
            pines.append(_pin(casa, habitantes))
        if casa["localidad_id"] is None:
            resumen["sin_localidad"] += 1
            continue
        zona = zonas.setdefault(
            casa["localidad_id"],
            {"nombre": casa["localidad__nombre"], "viviendas": 0, "personas": 0, "criticas": 0, "puntos": []},
        )
        zona["viviendas"] += 1
        zona["personas"] += len(habitantes)
        zona["criticas"] += ocupacion(len(habitantes), casa["cuartos"])["tono"] == "danger"
        if ubicada:
            zona["puntos"].append((float(casa["latitud"]), float(casa["longitud"])))
    dibujables = {pk: zona for pk, zona in zonas.items() if zona["puntos"]}
    # Una localidad sin ninguna vivienda ubicada no tiene dónde dibujarse: se dice cuántas quedan afuera.
    resumen["zonas_sin_ubicar"] = sum(zona["viviendas"] for zona in zonas.values() if not zona["puntos"])
    resumen["personas"] = sum(zona["personas"] for zona in dibujables.values())
    maximo = max((zona["personas"] for zona in dibujables.values()), default=0)
    circulos = [_zona(pk, zona, maximo, ve_familias=ve_familias) for pk, zona in dibujables.items()]
    circulos.sort(key=lambda zona: (-int(zona["dato"]), zona["titulo"]))
    pines.sort(key=lambda pin: (pin["grupo"] != GRUPO_HACINADA, pin["titulo"]))
    return pines, circulos, resumen
