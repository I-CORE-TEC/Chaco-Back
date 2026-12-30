"""Cargar la casa de una persona y mudar a ella a sus familiares."""

from django.db import transaction
from django.utils import timezone

from legajos.models import Ciudadano, Vivienda

#: Más de tres personas por cuarto es hacinamiento crítico (INDEC); más de dos, la casa queda ajustada.
CRITICO, AJUSTADO = 3, 2


def ocupacion(personas, cuartos):
    """Personas por cuarto, con el nivel en palabras. Sin cuartos cargados no hay cifra."""
    datos = {"personas": personas, "cuartos": cuartos, "por_cuarto": None, "tono": "gray", "nivel": ""}
    if not cuartos:
        return datos
    razon = personas / cuartos
    if razon > CRITICO:
        tono, nivel = "danger", "Hacinamiento crítico"
    elif razon > AJUSTADO:
        tono, nivel = "warning", "Ajustada"
    else:
        tono, nivel = "success", "Con lugar"
    texto = f"{razon:.1f}".removesuffix(".0").replace(".", ",")
    return datos | {
        "por_cuarto": texto,
        "tono": tono,
        "nivel": nivel,
        # La barra se llena al llegar al umbral crítico.
        "maximo": cuartos * CRITICO,
    }


def _datos_para(persona, vivienda):
    """Lo que la casa le pasa al legajo de quien se muda."""
    cambios = {"vivienda": vivienda, "domicilio": vivienda.domicilio, "modificado": timezone.now()}
    # El punto es del domicilio: si la casa lo tiene se copia; si no, el anterior sirve solo en la misma dirección.
    misma_direccion = (persona.domicilio, persona.localidad_id) == (vivienda.domicilio, vivienda.localidad_id)
    if vivienda.latitud is not None or not misma_direccion:
        cambios |= {"latitud": vivienda.latitud, "longitud": vivienda.longitud}
    if vivienda.localidad:
        cambios["localidad"] = vivienda.localidad
        municipio = vivienda.localidad.municipio
        if municipio:
            cambios |= {"municipio": municipio, "provincia": municipio.provincia}
    if vivienda.tipo_vivienda:
        cambios["tipo_vivienda"] = vivienda.tipo_vivienda
    return cambios


def _punto_de_la_casa(persona, domicilio, localidad_id, punto):
    """El punto elegido; sin uno, el de la persona solo si la casa nueva está en su misma dirección."""
    if punto != (None, None):
        return punto
    # Completar la localidad que faltaba no es cambiar de dirección.
    if domicilio == persona.domicilio and persona.localidad_id in (None, localidad_id):
        return persona.latitud, persona.longitud
    return None, None


@transaction.atomic
def mudar(personas, vivienda):
    """Las ``personas`` que no vivían en ``vivienda`` pasan a vivir ahí y dejan la que tenían.

    A quien ya vive en la casa no se le toca el legajo: un domicilio corregido a mano no se revierte.
    """
    ids = [persona.pk for persona in personas]
    for persona in Ciudadano.objects.select_for_update().filter(pk__in=ids):
        if persona.vivienda_id == vivienda.pk:
            continue
        cambios = _datos_para(persona, vivienda)
        for campo, valor in cambios.items():
            setattr(persona, campo, valor)
        persona.save(update_fields=list(cambios))


@transaction.atomic
def cargar_vivienda(persona, convivientes, datos, vivienda=None, familiares=()):
    """Crea la casa (o toma ``vivienda``) y muda a ``persona`` y a ``convivientes``.

    ``datos`` son los de la casa. Sin localidad, la nueva toma la de ``persona``; en una que ya existe
    solo se actualizan los cuartos, y si vinieron. Cuando es la casa donde la persona ya vive, los ``familiares`` que vivían con ella y no quedaron marcados salen.
    La tenencia es de cada persona: solo se le carga a ``persona``.
    """
    datos = dict(datos)
    tenencia = datos.pop("tenencia_vivienda", "")
    if vivienda is None:
        localidad = datos.pop("localidad", None)
        localidad_id = localidad.pk if localidad else persona.localidad_id
        punto = (datos.pop("latitud", None), datos.pop("longitud", None))
        punto = _punto_de_la_casa(persona, datos["domicilio"], localidad_id, punto)
        vivienda = Vivienda.objects.create(
            localidad_id=localidad_id,
            latitud=punto[0],
            longitud=punto[1],
            tenencia_vivienda=tenencia,
            **datos,
        )
    else:
        if datos.get("cuartos"):
            vivienda.cuartos = datos["cuartos"]
            vivienda.save(update_fields=["cuartos", "modificado"])
        tenencia = ""
        if persona.vivienda_id == vivienda.pk:
            quedan = {conviviente.pk for conviviente in convivientes}
            salen = [familiar.pk for familiar in familiares if familiar.pk not in quedan]
            for familiar in Ciudadano.objects.select_for_update().filter(pk__in=salen, vivienda=vivienda):
                familiar.vivienda = None
                familiar.save(update_fields=["vivienda", "modificado"])
    mudar([persona, *convivientes], vivienda)
    if tenencia:
        persona.tenencia_vivienda = tenencia
        persona.save(update_fields=["tenencia_vivienda", "modificado"])
    return vivienda
