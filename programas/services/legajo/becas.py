"""Becas en el legajo: los casos de la persona y los que presentó como apoderada de otra."""

from django.db.models import prefetch_related_objects
from django.utils.functional import cached_property

from programas.models import Formulario
from programas.services.autorizacion import sin_formularios_publicos_si_no_puede

from .base import MAX_EVENTOS, AporteAlLegajo

#: Los JSON de un caso pesan varios KB y ninguna de estas pantallas los abre.
_JSON_DEL_CASO = ("data", "respuestas", "definicion", "datos_identificacion", "datos_siis")


class AporteBecas(AporteAlLegajo):
    """El legajo es transversal: muestra los casos de cualquier segmento a quien tiene ``ciudadano.ver``.

    BEC-23 (D-B23): los del link público se ocultan a quien no tiene ``becas.relevamiento.publico``, en todas las
    superficies. La capacidad se pregunta sin acotar al Programa Becas para no sumar una lectura de ``Programa``.
    """

    id = "becas"
    nombre = "Becas"
    template = "programas/becas/_resumen_ciudadano.html"

    def _visibles(self, queryset):
        return list(
            sin_formularios_publicos_si_no_puede(queryset, self.user)
            .select_related("relevamiento__convocatoria__segmento", "relevamiento__convocatoria__subsegmento")
            .defer(*_JSON_DEL_CASO)
        )

    @cached_property
    def formularios(self):
        """Los propios y los de quien representa, del más nuevo al más viejo.

        Son dos lecturas por índice y no un ``OR``: con las dos FK en la misma condición el motor puede recorrer
        la tabla entera de casos.
        """
        propios = self._visibles(self.ciudadano.formularios_becas.select_related("apoderado_ciudadano"))
        como_apoderado = [
            formulario
            for formulario in self._visibles(
                self.ciudadano.formularios_becas_como_apoderado.select_related("ciudadano")
            )
            if formulario.ciudadano_id != self.ciudadano.pk
        ]
        for formulario in propios:
            formulario.participa_como = "Titular"
        for formulario in como_apoderado:
            titular = formulario.ciudadano.apellido_nombre if formulario.ciudadano_id else "una persona sin identificar"
            formulario.participa_como = f"Apoderado/a de {titular}"
        formularios = sorted(propios + como_apoderado, key=lambda f: (f.creado, f.pk), reverse=True)
        prefetch_related_objects(formularios, "lista_espera")
        for formulario in formularios:
            formulario.en_espera_activa = any(not espera.promovido for espera in formulario.lista_espera.all())
        return formularios

    def hay_registros(self):
        return bool(self.formularios)

    @property
    def cantidad(self):
        return len(self.formularios)

    def filas_de_resumen(self):
        return [
            {
                "formulario": formulario,
                "detalle": formulario.relevamiento.convocatoria.nombre,
                "nota": (
                    formulario.relevamiento.convocatoria.segmento.nombre
                    if formulario.participa_como == "Titular"
                    else formulario.participa_como
                ),
                "fecha": formulario.creado,
            }
            for formulario in self.formularios
        ]

    def contexto(self, parametros):
        return {"formularios": self.formularios}

    def eventos(self):
        return [
            {
                "fecha": formulario.creado,
                "titulo": "Caso de Becas presentado",
                "detalle": " · ".join(
                    [formulario.relevamiento.convocatoria.nombre]
                    + ([] if formulario.participa_como == "Titular" else [formulario.participa_como])
                ),
            }
            for formulario in self.formularios[:MAX_EVENTOS]
        ]

    @classmethod
    def ids_con_registros(cls, ids, user):
        def personas(campo):
            casos = Formulario.objects.filter(**{f"{campo}__in": ids})
            # `.order_by()`: una rama de un UNION no puede traer el `Meta.ordering`.
            return sin_formularios_publicos_si_no_puede(casos, user).order_by().values_list(campo, flat=True)

        return set(personas("ciudadano_id").union(personas("apoderado_ciudadano_id")))
