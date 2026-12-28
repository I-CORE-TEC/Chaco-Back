"""Insumos en el legajo: lo que la persona recibió del stock (Cambio 629). La privacidad la resuelve ``stock_legajo``."""

from django.utils.functional import cached_property

from programas.selectors.stock import resumen_de_entregas
from programas.services.stock_legajo import entregas_del_legajo, ve_entregas_de_insumos

from .base import MAX_EVENTOS, AporteAlLegajo


class AporteInsumos(AporteAlLegajo):
    id = "entregas_insumos"
    nombre = "Insumos"
    template = "legajos/solapas/_entregas_insumos.html"

    @classmethod
    def permitido(cls, user):
        return super().permitido(user) and ve_entregas_de_insumos(user)

    @cached_property
    def _resumen(self):
        return resumen_de_entregas(self.ciudadano)

    def hay_registros(self):
        return self.cantidad > 0

    @property
    def cantidad(self):
        return self._resumen["cantidad"]

    def filas_de_resumen(self):
        return [
            {
                "situacion": f"{self.cantidad} entrega{'' if self.cantidad == 1 else 's'}",
                "tono": "gray",
                "detalle": "Última entrega del stock",
                "nota": "",
                "fecha": self._resumen["ultima"],
            }
        ]

    def contexto(self, parametros):
        return {"entregas_insumos": entregas_del_legajo(self.user, self.ciudadano, parametros.get("entregas_page"))}

    def eventos(self):
        return [
            {
                "fecha": entrega["creado_en"],
                "titulo": "Entrega de insumos",
                "detalle": " · ".join([*entrega["lineas"], entrega["lugar"]]),
            }
            for entrega in entregas_del_legajo(self.user, self.ciudadano, por_pagina=MAX_EVENTOS).object_list
        ]
