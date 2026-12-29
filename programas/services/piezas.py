"""Zonas organizadas en piezas: quién puede usar las camas de una pieza y cuáles elegir para una familia.

Una pieza que **no se comparte** la usa una sola familia: con una cama tomada, las demás quedan
bloqueadas para el resto. El bloqueo no se guarda (lo deriva `programas.services.ocupacion`); acá está
la regla que se aplica al escribir y el orden en que se eligen las camas de una familia.
"""

from django.core.exceptions import ValidationError
from django.db.models import Q

from legajos.models import VinculoFamiliar
from programas.models import Derivacion, Estadia, IntegranteGrupo, Pieza, ReservaPlaza

PIEZA_DE_OTRA_FAMILIA = (
    "La pieza {numero} no se comparte y la está usando otra familia. Si es la misma familia, marcalo al ingresar "
    "o cargá el vínculo en el legajo."
)


def familia_de_derivacion(derivacion_id):
    """Los ids de las personas de la familia de una derivación: el responsable y sus integrantes."""

    fila = (
        Derivacion.objects.filter(pk=derivacion_id).values_list("caso__grupo_id", "caso__grupo__responsable_id").first()
    )
    if fila is None:
        return set()
    grupo_id, responsable_id = fila
    integrantes = IntegranteGrupo.objects.filter(grupo_id=grupo_id, ciudadano__isnull=False)
    return {responsable_id, *integrantes.values_list("ciudadano_id", flat=True)}


def exigir_pieza_para(
    plaza, *, momento, ciudadano_id=None, derivacion_id=None, excepto_reserva=None, misma_familia=False
):
    """Falla si la pieza de ``plaza`` no se comparte y la está usando gente que no es de quien entra.

    Se llama con la plaza ya bloqueada. Bloquea además la pieza: dos ingresos a dos camas distintas de la
    misma pieza no se pueden mirar por separado. ``misma_familia`` es la confirmación de quien carga.
    """

    if plaza.pieza_id is None or misma_familia:
        return
    pieza = Pieza.objects.select_for_update().filter(pk=plaza.pieza_id).first()
    if pieza is None or pieza.compartida:
        return

    estadias = Estadia.objects.activas().filter(plaza__pieza_id=pieza.pk).exclude(plaza_id=plaza.pk)
    reservas = ReservaPlaza.objects.que_toman(momento).filter(plaza__pieza_id=pieza.pk).exclude(plaza_id=plaza.pk)
    if excepto_reserva is not None:
        reservas = reservas.exclude(pk=excepto_reserva.pk)

    ocupantes = set(estadias.values_list("ciudadano_id", flat=True))
    for persona_id, derivacion in reservas.values_list("ciudadano_id", "derivacion_id"):
        if derivacion_id is None or derivacion != derivacion_id:
            ocupantes.add(persona_id)
    if derivacion_id is not None and ocupantes:
        ocupantes -= familia_de_derivacion(derivacion_id)
    ocupantes.discard(ciudadano_id)
    if ocupantes and ciudadano_id is not None:
        vinculos = VinculoFamiliar.objects.filter(
            Q(ciudadano_principal_id=ciudadano_id, ciudadano_vinculado_id__in=ocupantes)
            | Q(ciudadano_vinculado_id=ciudadano_id, ciudadano_principal_id__in=ocupantes)
        ).values_list("ciudadano_principal_id", "ciudadano_vinculado_id")
        ocupantes -= {persona for par in vinculos for persona in par}
    if ocupantes:
        raise ValidationError({"plaza": PIEZA_DE_OTRA_FAMILIA.format(numero=pieza.numero)})


def elegir_camas(libres, cantidad):
    """De ``libres`` (ya en el orden de preferencia, sector por sector), las ``cantidad`` camas de una familia.

    Primero un sector donde entre entera. Adentro, las piezas: si una sola alcanza, la más chica que
    alcance; si no, las más grandes hasta completar, para abrir la menor cantidad de piezas. Las camas
    sueltas (sector sin piezas) cuentan como hasta ahora.
    """

    if not any(cama.pieza_id for cama in libres):
        return libres[:cantidad]

    sectores = {}
    for cama in libres:
        sectores.setdefault(cama.sector_id, []).append(cama)
    # Estable: entre los que alcanzan queda el orden que traían.
    ordenados = sorted(sectores.values(), key=lambda camas: len(camas) < cantidad)

    elegidas = []
    for camas in ordenados:
        falta = cantidad - len(elegidas)
        if falta <= 0:
            break
        sueltas = [cama for cama in camas if cama.pieza_id is None]
        piezas = {}
        for cama in camas:
            if cama.pieza_id is not None:
                piezas.setdefault(cama.pieza_id, []).append(cama)
        grupos = list(piezas.values())
        while grupos and falta > 0:
            alcanzan = [grupo for grupo in grupos if len(grupo) >= falta]
            grupo = min(alcanzan, key=len) if alcanzan else max(grupos, key=len)
            grupos.remove(grupo)
            tomadas = grupo[:falta]
            elegidas += tomadas
            falta -= len(tomadas)
        elegidas += sueltas[: max(falta, 0)]
    return elegidas
