"""Emergencia en el legajo: los casos de la persona, como responsable de la familia o como integrante."""

from django.utils.functional import cached_property

from programas.models import CasoEmergencia, GrupoFamiliar, IntegranteGrupo
from programas.services.emergencia import ESTADOS_VISIBLES_CASO
from programas.services.emergencia_programa import puede_operar_la_mesa

from .base import MAX_EVENTOS, AporteAlLegajo


class AporteEmergencia(AporteAlLegajo):
    """La ve quien trabaja en la mesa (``emergencia.operar`` o ``supervisar``), que es quien abre la ficha del caso."""

    id = "emergencia"
    nombre = "Emergencia"
    template = "legajos/solapas/_emergencia.html"

    @classmethod
    def permitido(cls, user):
        return super().permitido(user) and puede_operar_la_mesa(user)

    @cached_property
    def casos(self):
        # Dos lecturas por índice y no un OR con JOIN, que recorre la tabla de casos.
        grupos = set(GrupoFamiliar.objects.filter(responsable=self.ciudadano).values_list("pk", flat=True))
        grupos |= set(IntegranteGrupo.objects.filter(ciudadano=self.ciudadano).values_list("grupo_id", flat=True))
        if not grupos:
            return []
        return [
            self._fila(caso)
            for caso in CasoEmergencia.objects.filter(grupo_id__in=grupos)
            .select_related("grupo")
            .order_by("-creado", "-pk")
        ]

    def _fila(self, caso):
        situacion, tono = ESTADOS_VISIBLES_CASO[caso.estado]
        es_responsable = caso.grupo.responsable_id == self.ciudadano.pk
        return {
            "pk": caso.pk,
            "numero": caso.numero,
            "situacion": situacion,
            "tono": tono,
            "rol": "Responsable del grupo" if es_responsable else "Integrante del grupo",
            "personas": caso.grupo.total_declarado,
            "creado": caso.creado,
            "cerrado_en": caso.cerrado_en,
        }

    def hay_registros(self):
        return bool(self.casos)

    @property
    def cantidad(self):
        return len(self.casos)

    def filas_de_resumen(self):
        return [
            {
                "situacion": caso["situacion"],
                "tono": caso["tono"],
                "detalle": f"Caso N.º {caso['numero']}",
                "nota": caso["rol"],
                "fecha": caso["creado"],
            }
            for caso in self.casos
        ]

    def contexto(self, parametros):
        return {"casos_emergencia": self.casos}

    def eventos(self):
        eventos = []
        for caso in self.casos[:MAX_EVENTOS]:
            detalle = f"Caso N.º {caso['numero']} · {caso['rol']}"
            eventos.append(
                {"fecha": caso["creado"], "titulo": "Caso de emergencia abierto", "detalle": detalle, "tono": "warning"}
            )
            if caso["cerrado_en"]:
                eventos.append(
                    {"fecha": caso["cerrado_en"], "titulo": "Caso de emergencia cerrado", "detalle": detalle}
                )
        return eventos

    @classmethod
    def ids_con_registros(cls, ids, user):
        responsables = GrupoFamiliar.objects.filter(responsable_id__in=ids).values_list("responsable_id", flat=True)
        integrantes = IntegranteGrupo.objects.filter(ciudadano_id__in=ids).values_list("ciudadano_id", flat=True)
        return set(responsables) | set(integrantes)
