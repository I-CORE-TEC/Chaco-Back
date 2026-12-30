"""Los grupos familiares de una persona, armados a partir de sus vínculos.

No se guardan: se calculan de ``VinculoFamiliar`` cada vez, así un vínculo que entra por Becas, Emergencia o el
legajo se ve en el acto y no hay dos datos que puedan quedar distintos.

Un grupo es el de una persona o una pareja: ellas, sus hijos y quien convive con ellas. Alguien tiene el grupo de
cada uno de sus padres (uno solo si están en pareja o viven juntos) y el propio si tiene pareja o hijos.
"""

from django.db.models import Q

from legajos.models import VinculoFamiliar, Vivienda
from legajos.models.contactos import TipoVinculo
from legajos.services.viviendas import ocupacion

#: Cómo se lee «hijo/a» desde la otra punta (``VINCULO_VISTO_DESDE_EL_OTRO``).
ROTULO_SIN_SEXO = "Padre/Madre"
#: Se conocen o acompañan a la persona, pero no son de la familia aunque vivan con ella.
NO_SON_FAMILIA = {TipoVinculo.AMIGO, TipoVinculo.VECINO, TipoVinculo.REFERENTE}


class _Vinculos:
    """Los vínculos activos, pedidos de a tandas y sin repetir personas."""

    def __init__(self):
        self.filas = []
        self.personas = {}
        self._cargadas = set()
        self._vistas = set()

    def cargar(self, ids):
        nuevas = set(ids) - self._cargadas
        if not nuevas:
            return
        self._cargadas |= nuevas
        consulta = (
            VinculoFamiliar.objects.filter(
                Q(ciudadano_principal_id__in=nuevas) | Q(ciudadano_vinculado_id__in=nuevas), activo=True
            )
            .select_related("ciudadano_principal", "ciudadano_vinculado")
            .order_by("pk")
        )
        for vinculo in consulta:
            if vinculo.pk not in self._vistas:
                self._vistas.add(vinculo.pk)
                self.filas.append(vinculo)
                for persona in (vinculo.ciudadano_principal, vinculo.ciudadano_vinculado):
                    self.personas.setdefault(persona.pk, persona)

    def de(self, pk):
        """``(otra_persona, vínculo, es_principal)`` de cada vínculo de ``pk``."""
        for vinculo in self.filas:
            if vinculo.ciudadano_principal_id == pk:
                yield vinculo.ciudadano_vinculado_id, vinculo, True
            elif vinculo.ciudadano_vinculado_id == pk:
                yield vinculo.ciudadano_principal_id, vinculo, False

    def padres(self, pk):
        padres = set()
        for otra, vinculo, es_principal in self.de(pk):
            tipo = vinculo.tipo_vinculo
            if es_principal and (
                tipo in (TipoVinculo.PADRE, TipoVinculo.MADRE) or (tipo == TipoVinculo.TUTOR and vinculo.convive)
            ):
                padres.add(otra)
            elif not es_principal and tipo == TipoVinculo.HIJO:
                padres.add(otra)
        return padres

    def hijos(self, pk):
        return {otra for otra, _, _ in self.de(pk) if pk in self.padres(otra)}

    def parejas(self, pk):
        return {otra for otra, vinculo, _ in self.de(pk) if vinculo.tipo_vinculo == TipoVinculo.PAREJA}

    def hermanos(self, pk):
        return {otra for otra, vinculo, _ in self.de(pk) if vinculo.tipo_vinculo == TipoVinculo.HERMANO}

    def convivientes(self, pk):
        """Con otro vínculo, pero declarados en la misma casa: ``{persona: cómo se la nombra desde pk}``."""
        otros = {}
        for otra, vinculo, es_principal in self.de(pk):
            if vinculo.convive and vinculo.tipo_vinculo not in NO_SON_FAMILIA:
                otros.setdefault(otra, vinculo.get_tipo_vinculo_display() if es_principal else "Familiar")
        return otros


def _unir(nucleos, vinculos):
    """Junta los núcleos que comparten a alguien o cuyas cabezas viven en la misma casa."""
    unidos = []
    for nucleo in nucleos:
        cabezas = set(nucleo)
        casas = {vinculos.personas[pk].vivienda_id for pk in cabezas} - {None}
        for otro in list(unidos):
            if cabezas & otro[0] or casas & otro[1]:
                unidos.remove(otro)
                cabezas |= otro[0]
                casas |= otro[1]
        unidos.append((cabezas, casas))
    return [cabezas for cabezas, _ in unidos]


def _nombre(persona):
    return f"{persona.nombre} {persona.apellido}".strip()


def _rotulo_de_padre(persona, propios):
    # El vínculo leído desde el hijo no dice si es padre o madre: eso lo sabe el sexo del legajo.
    cargado = propios.get(persona.pk)
    if cargado and cargado != ROTULO_SIN_SEXO:
        return cargado
    return {"M": "Padre", "F": "Madre"}.get(persona.genero, ROTULO_SIN_SEXO)


def _grupo(cabezas, persona, padres, vinculos, propios, hermanos):
    """Un grupo: quién lo encabeza y quién lo integra, con lo que cada uno es para ``persona``.

    ``hermanos`` son los que se suman sin estar cargados como hijos de una cabeza.
    """
    miembros = {}

    def sumar(pk, rotulo):
        if pk not in miembros:
            miembros[pk] = {"rotulo": "" if pk == persona.pk else rotulo, "confirmar": False}

    cabezas_en_orden = sorted(cabezas, key=lambda pk: (vinculos.personas[pk].apellido, pk))
    mis_padres = [pk for pk in cabezas_en_orden if pk in padres]

    def nombre_de(pk):
        return vinculos.personas[pk].nombre

    for pk in cabezas_en_orden:
        if pk in padres:
            sumar(pk, _rotulo_de_padre(vinculos.personas[pk], propios))
        elif mis_padres:
            su_pareja = next((padre for padre in mis_padres if padre in vinculos.parejas(pk)), mis_padres[0])
            sumar(pk, f"Pareja de {nombre_de(su_pareja)}")
        else:
            sumar(pk, "Pareja")
    for pk in cabezas_en_orden:
        for hijo in sorted(vinculos.hijos(pk)):
            if mis_padres:
                es_hermano = bool(vinculos.padres(hijo) & set(mis_padres))
                rotulo = "Hermano/a" if es_hermano else f"Hijo/a de {nombre_de(pk)}"
            else:
                rotulo = "Hijo/a" if persona.pk in vinculos.padres(hijo) else f"Hijo/a de {nombre_de(pk)}"
            # Lo cargado entre las dos personas manda sobre lo deducido (un padre dentro del grupo de un tutor).
            sumar(hijo, propios.get(hijo) or rotulo)
    for pk in cabezas_en_orden:
        for otra, rotulo in sorted(vinculos.convivientes(pk).items()):
            sumar(otra, propios.get(otra) or f"{rotulo} de {nombre_de(pk)}")
    for pk in sorted(hermanos):
        # Con un grupo de padres, ese hermano no está cargado como hijo de ninguno: se marca.
        sumar(pk, "Hermano/a")
        miembros[pk]["confirmar"] = bool(mis_padres)
    nombrados = mis_padres or [persona.pk]
    return {
        "titulo": "Grupo familiar de " + " y ".join(_nombre(vinculos.personas[pk]) for pk in nombrados),
        "cabezas": cabezas_en_orden,
        "miembros": miembros,
    }


def grupos_de(persona, rotulos=None):
    """Los grupos familiares de ``persona``, primero el de la casa donde vive.

    ``rotulos`` (``{pk: "Madre"}``) dice qué es cada familiar directo de ``persona``; lo que no está se deduce.
    """
    propios = rotulos or {}
    vinculos = _Vinculos()
    vinculos.cargar([persona.pk])
    vinculos.personas[persona.pk] = persona

    directos = {otra for otra, _, _ in vinculos.de(persona.pk)}
    vinculos.cargar(directos)
    padres = vinculos.padres(persona.pk)
    hermanos = vinculos.hermanos(persona.pk)
    # Sin padre ni madre cargados, los de un hermano son probables, no seguros.
    probables = set() if padres else {padre for hermano in hermanos for padre in vinculos.padres(hermano)}
    ascendientes = padres | probables
    # Primero los de los padres: recién ahí se sabe quiénes son sus parejas.
    vinculos.cargar(ascendientes)
    vinculos.cargar({pareja for padre in ascendientes for pareja in vinculos.parejas(padre)})
    vinculos.personas[persona.pk] = persona

    grupos = []
    sin_padres_cargados = {hermano for hermano in hermanos if not vinculos.padres(hermano)}
    # Con padres probables, quien está en duda es la persona misma, y sus hermanos con ella.
    en_duda = sin_padres_cargados if padres else sin_padres_cargados | {persona.pk}
    for cabezas in _unir([{padre} | vinculos.parejas(padre) for padre in sorted(ascendientes)], vinculos):
        grupos.append(_grupo(cabezas, persona, ascendientes, vinculos, propios, en_duda))

    pareja_o_hijos = vinculos.parejas(persona.pk) | vinculos.hijos(persona.pk)
    sin_otro_grupo = not grupos and (hermanos or vinculos.convivientes(persona.pk))
    if pareja_o_hijos or sin_otro_grupo:
        cabezas = {persona.pk} | vinculos.parejas(persona.pk)
        grupos.append(_grupo(cabezas, persona, set(), vinculos, propios, hermanos if sin_otro_grupo else set()))

    return _con_vivienda(grupos, persona, vinculos)


def _con_vivienda(grupos, persona, vinculos):
    casas = {
        casa.pk: casa
        for casa in Vivienda.objects.filter(
            pk__in={vinculos.personas[pk].vivienda_id for grupo in grupos for pk in grupo["cabezas"]} - {None}
        ).prefetch_related("habitantes")
    }
    for grupo in grupos:
        de_las_cabezas = [vinculos.personas[pk].vivienda_id for pk in grupo["cabezas"]]
        # Con las cabezas en casas distintas vale la de la persona.
        casa_id = persona.vivienda_id if persona.vivienda_id in de_las_cabezas else None
        casa = casas.get(casa_id or next((pk for pk in de_las_cabezas if pk), None))
        miembros = []
        for pk, datos in grupo["miembros"].items():
            miembro = vinculos.personas[pk]
            if not casa or miembro.vivienda_id == casa.pk:
                residencia = ""
            else:
                residencia = "Vive en otra casa" if miembro.vivienda_id else "Sin casa cargada"
            miembros.append(datos | {"persona": miembro, "residencia": residencia, "es_este": pk == persona.pk})
        grupo["miembros"] = miembros
        grupo["casa"] = casa
        grupo["vive_aca"] = bool(casa) and persona.vivienda_id == casa.pk
        grupo["ocupacion"] = ocupacion(len(casa.habitantes.all()), casa.cuartos) if casa else None
    return sorted(grupos, key=lambda grupo: not grupo["vive_aca"])
