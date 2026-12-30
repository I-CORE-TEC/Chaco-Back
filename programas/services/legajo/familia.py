"""Grupo familiar en el legajo: los vínculos registrados y los apoderados declarados en Becas."""

from django.utils.functional import cached_property

from legajos.models import Vivienda
from legajos.models.contactos import TipoVinculo
from legajos.services.grupos_familiares import grupos_de
from legajos.services.viviendas import ocupacion
from programas.services.emergencia_confirmacion import VINCULO_DECLARADO_AL_ALOJAR
from programas.services.emergencia_programa import puede_operar_la_mesa

from .base import AporteAlLegajo
from .becas import AporteBecas
from .programas import programas_por_ciudadano

#: Cuántos parientes nombra la frase de convivencia antes de resumir el resto.
NOMBRADOS_EN_LA_FRASE = 3


def _parientes(miembros):
    nombres = [f"{m['persona'].nombre} ({m['rotulo'][:1].lower()}{m['rotulo'][1:]})" for m in miembros]
    if len(nombres) > NOMBRADOS_EN_LA_FRASE:
        nombres = [*nombres[:NOMBRADOS_EN_LA_FRASE], f"{len(nombres) - NOMBRADOS_EN_LA_FRASE} más"]
    return " y ".join(filter(None, [", ".join(nombres[:-1]), nombres[-1]]))


def frase_de_convivencia(ciudadano, grupos):
    """Con quién de sus grupos vive y quién tiene otra casa. Sin casa cargada no se afirma nada."""
    if ciudadano.vivienda_id is None:
        return ""
    miembros = {m["persona"].pk: m for g in grupos for m in g["miembros"] if not m["es_este"] and m["rotulo"]}
    juntos = [m for m in miembros.values() if m["persona"].vivienda_id == ciudadano.vivienda_id]
    aparte = [m for m in miembros.values() if m["persona"].vivienda_id not in (None, ciudadano.vivienda_id)]
    frases = []
    if juntos:
        frases.append(f"Vive con {_parientes(juntos)}.")
    if aparte:
        frases.append(f"{_parientes(aparte)} {'viven' if len(aparte) > 1 else 'vive'} en otra casa.")
    return " ".join(frases)


#: ``VinculoFamiliar`` se guarda visto desde la persona principal («su hijo/a es…»). Desde la otra punta se lee al
#: revés; los tipos que no figuran son simétricos.
VINCULO_VISTO_DESDE_EL_OTRO = {
    TipoVinculo.PADRE: "Hijo/a",
    TipoVinculo.MADRE: "Hijo/a",
    TipoVinculo.HIJO: "Padre/Madre",
    TipoVinculo.ABUELO: "Nieto/a",
    TipoVinculo.TIO: "Sobrino/a",
    TipoVinculo.YERNO: "Suegro/a",
    TipoVinculo.SUEGRO: "Yerno/Nuera",
    TipoVinculo.TUTOR: "A cargo",
    TipoVinculo.REFERENTE: "Persona que acompaña",
}


class AporteFamilia(AporteAlLegajo):
    """Alcanza ``ciudadano.ver``. Las observaciones del vínculo son texto libre y pueden nombrar un caso: no salen."""

    id = "familia"
    nombre = "Grupo familiar"
    template = "legajos/solapas/_familia.html"

    @cached_property
    def familiares(self):
        ve_emergencia = puede_operar_la_mesa(self.user)
        filas = {}
        for vinculo in self.ciudadano.vinculos_como_principal.filter(activo=True).select_related("ciudadano_vinculado"):
            self._sumar(
                filas,
                vinculo.ciudadano_vinculado,
                vinculo.get_tipo_vinculo_display(),
                self._origen(vinculo, ve_emergencia),
                vinculo.convive,
            )
        for vinculo in self.ciudadano.vinculos_como_vinculado.filter(activo=True).select_related("ciudadano_principal"):
            self._sumar(
                filas,
                vinculo.ciudadano_principal,
                VINCULO_VISTO_DESDE_EL_OTRO.get(vinculo.tipo_vinculo, vinculo.get_tipo_vinculo_display()),
                self._origen(vinculo, ve_emergencia),
                vinculo.convive,
            )
        # Solo lo que es un vínculo se puede quitar desde acá; lo que dice Becas sale de su caso.
        for fila in filas.values():
            fila["quitable"] = True
        for persona, rotulo in self._apoderados_de_becas():
            self._sumar(filas, persona, rotulo, "Becas", None)
        return sorted(filas.values(), key=lambda fila: (fila["persona"].apellido, fila["persona"].nombre))

    @staticmethod
    def _origen(vinculo, ve_emergencia):
        # Que hubo una emergencia lo sabe solo quien ve la solapa Emergencia.
        return (
            "Emergencia"
            if ve_emergencia and vinculo.observaciones.startswith(VINCULO_DECLARADO_AL_ALOJAR)
            else "Legajo"
        )

    @staticmethod
    def _sumar(filas, persona, rotulo, origen, convive):
        """Una fila por persona: el segundo dato suma su origen y no pisa el vínculo que ya estaba."""
        fila = filas.setdefault(
            persona.pk, {"persona": persona, "vinculo": rotulo, "origen": origen, "convive": convive}
        )
        if origen not in fila["origen"].split(", "):
            fila["origen"] += f", {origen}"
        if fila["convive"] is None or convive:
            fila["convive"] = convive

    def _apoderados_de_becas(self):
        for formulario in self.aportes[AporteBecas.id].formularios:
            if formulario.participa_como != "Titular":
                if formulario.ciudadano_id:
                    yield formulario.ciudadano, "A cargo"
            elif formulario.apoderado_ciudadano_id and formulario.apoderado_ciudadano_id != self.ciudadano.pk:
                yield formulario.apoderado_ciudadano, "Apoderado/a"

    def hay_registros(self):
        return bool(self.familiares) or self.ciudadano.vivienda_id is not None

    @cached_property
    def casas(self):
        """Las viviendas de la persona y de su familia: a las que se puede mudar."""
        ids = {fila["persona"].vivienda_id for fila in self.familiares} | {self.ciudadano.vivienda_id}
        ids.discard(None)
        casas = Vivienda.objects.filter(pk__in=ids).prefetch_related("habitantes").order_by("domicilio", "pk")
        return list(casas) if ids else []

    def _vivienda(self):
        casa = self.ciudadano.vivienda
        if casa is None:
            return None
        habitantes = list(casa.habitantes.order_by("apellido", "nombre"))
        return {"casa": casa, "habitantes": habitantes, "ocupacion": ocupacion(len(habitantes), casa.cuartos)}

    @property
    def cantidad(self):
        return len(self.familiares)

    def contexto(self, parametros):
        programas = programas_por_ciudadano([fila["persona"].pk for fila in self.familiares], self.user)
        for fila in self.familiares:
            fila["programas"] = programas[fila["persona"].pk]
        # Solo lo cargado como vínculo: «Apoderado/a» de Becas no dice qué parentesco hay.
        rotulos = {fila["persona"].pk: fila["vinculo"] for fila in self.familiares if fila.get("quitable")}
        grupos = grupos_de(self.ciudadano, rotulos)
        return {
            "familiares": self.familiares,
            "grupos": grupos,
            "convivencia": frase_de_convivencia(self.ciudadano, grupos),
            "vivienda": self._vivienda_aparte(grupos),
        }

    def _vivienda_aparte(self, grupos):
        """La casa se muestra sola cuando ningún grupo la cuenta entera (vive solo, o con otra familia)."""
        vivienda = self._vivienda()
        if vivienda is None:
            return None
        habitantes = {persona.pk for persona in vivienda["habitantes"]}
        for grupo in grupos:
            if grupo["casa"] == vivienda["casa"] and habitantes <= {m["persona"].pk for m in grupo["miembros"]}:
                return None
        return vivienda
