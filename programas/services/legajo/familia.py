"""Grupo familiar en el legajo: los vínculos registrados y los apoderados declarados en Becas."""

from django.utils.functional import cached_property

from legajos.models import Vivienda
from legajos.models.contactos import TipoVinculo
from legajos.services.viviendas import ocupacion
from programas.services.emergencia_confirmacion import VINCULO_DECLARADO_AL_ALOJAR
from programas.services.emergencia_programa import puede_operar_la_mesa

from .base import AporteAlLegajo
from .becas import AporteBecas
from .programas import programas_por_ciudadano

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
        return list(Vivienda.objects.filter(pk__in=ids).order_by("domicilio", "pk")) if ids else []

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
        return {"familiares": self.familiares, "vivienda": self._vivienda()}
