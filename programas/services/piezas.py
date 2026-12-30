"""Zonas organizadas en piezas: quién puede usar las camas de una pieza y cuáles elegir para una familia.

Una pieza que **no se comparte** la usa una sola familia: con una cama tomada, las demás quedan
bloqueadas para el resto. El bloqueo no se guarda (lo deriva `programas.services.ocupacion`); acá está
la regla que se aplica al escribir y el orden en que se eligen las camas de una familia.
"""

from django.core.exceptions import ValidationError
from django.db.models import Q

from legajos.models import VinculoFamiliar
from legajos.services.grupos_familiares import NO_SON_FAMILIA
from programas.models import Derivacion, Estadia, IntegranteGrupo, Pieza, Plaza, ReservaPlaza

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
    # Quien viene a su propia cama guardada ya pasó esta regla cuando se la reservaron.
    if excepto_reserva is not None and excepto_reserva.plaza_id == plaza.pk:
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
        # Con alguien de la familia derivada adentro (o una cama guardada para ella) alcanza, igual que el vínculo.
        familia = familia_de_derivacion(derivacion_id)
        if ocupantes & familia or reservas.filter(derivacion_id=derivacion_id).exists():
            return
    if not _puede_entrar(ciudadano_id, ocupantes, _vinculados(ciudadano_id, ocupantes)):
        raise ValidationError({"plaza": PIEZA_DE_OTRA_FAMILIA.format(numero=pieza.numero)})


def _vinculados(ciudadano_id, personas):
    """De ``personas``, las que son familia de ``ciudadano_id``: un vínculo vigente que no sea de amistad,
    vecindad ni referencia."""

    if ciudadano_id is None or not personas:
        return set()
    vinculos = (
        VinculoFamiliar.objects.filter(
            Q(ciudadano_principal_id=ciudadano_id, ciudadano_vinculado_id__in=personas)
            | Q(ciudadano_vinculado_id=ciudadano_id, ciudadano_principal_id__in=personas),
            activo=True,
        )
        .exclude(tipo_vinculo__in=NO_SON_FAMILIA)
        .values_list("ciudadano_principal_id", "ciudadano_vinculado_id")
    )
    return {persona for par in vinculos for persona in par}


def _puede_entrar(ciudadano_id, ocupantes, vinculados):
    """A una pieza que no se comparte entra quien ya está en ella o quien es familia de **alguno** de los que están.

    Con un solo vínculo cargado alcanza (30/12/2026). Vale igual en la web y en la app.
    """

    return not ocupantes or ciudadano_id in ocupantes or bool(ocupantes & vinculados)


def camas_de_su_pieza(plaza_ids, ciudadano_id, momento):
    """De las camas bloqueadas ``plaza_ids``, las que ``ciudadano_id`` sí puede usar. Consultas fijas.

    Es la misma regla que aplica :func:`exigir_pieza_para` al escribir, para que la pantalla ofrezca lo
    que el servicio va a aceptar.
    """

    pieza_de = dict(Plaza.objects.filter(pk__in=plaza_ids, pieza__isnull=False).values_list("pk", "pieza_id"))
    if not pieza_de:
        return set()
    ocupantes = {pieza_id: set() for pieza_id in pieza_de.values()}
    for consulta in (Estadia.objects.activas(), ReservaPlaza.objects.que_toman(momento)):
        for pieza_id, persona_id in consulta.filter(plaza__pieza_id__in=ocupantes).values_list(
            "plaza__pieza_id", "ciudadano_id"
        ):
            ocupantes[pieza_id].add(persona_id)
    vinculados = _vinculados(ciudadano_id, set().union(*ocupantes.values()))
    return {pk for pk, pieza_id in pieza_de.items() if _puede_entrar(ciudadano_id, ocupantes[pieza_id], vinculados)}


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
