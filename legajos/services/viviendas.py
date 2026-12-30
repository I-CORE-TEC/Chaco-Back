"""Cargar la casa de una persona y mudar a ella a sus familiares."""

from django.db import transaction
from django.utils import timezone

from legajos.models import Ciudadano, Vivienda

#: Más de tres personas por cuarto es hacinamiento crítico (INDEC); más de dos, la casa queda ajustada.
CRITICO, AJUSTADO = 3, 2

#: Lo que la casa le pasa al legajo de quien se muda. Lo vacío no pisa lo que ya estaba.
DATOS_DE_LA_CASA = ("domicilio", "localidad_id", "latitud", "longitud", "tipo_vivienda", "tenencia_vivienda")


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


@transaction.atomic
def mudar(personas, vivienda):
    """Las ``personas`` pasan a vivir en ``vivienda`` y dejan la que tenían."""
    for persona in Ciudadano.objects.select_for_update().filter(pk__in=[p.pk for p in personas]):
        cambios = {"vivienda": vivienda, "modificado": timezone.now()}
        for campo in DATOS_DE_LA_CASA:
            valor = getattr(vivienda, campo)
            if valor not in (None, ""):
                cambios[campo] = valor
        for campo, valor in cambios.items():
            setattr(persona, campo, valor)
        persona.save(update_fields=list(cambios))


@transaction.atomic
def cargar_vivienda(persona, convivientes, datos, vivienda=None):
    """Crea la casa (o toma ``vivienda``) y muda a ``persona`` y a ``convivientes``.

    ``datos`` son los de la casa; en una que ya existe solo se actualizan los cuartos, y si vinieron.
    """
    if vivienda is None:
        # El punto del mapa sirve solo si la dirección es la misma que ya estaba ubicada.
        if datos["domicilio"] == persona.domicilio:
            datos = datos | {"latitud": persona.latitud, "longitud": persona.longitud}
        vivienda = Vivienda.objects.create(localidad_id=persona.localidad_id, **datos)
    elif datos.get("cuartos"):
        vivienda.cuartos = datos["cuartos"]
        vivienda.save(update_fields=["cuartos", "modificado"])
    mudar([persona, *convivientes], vivienda)
    return vivienda
