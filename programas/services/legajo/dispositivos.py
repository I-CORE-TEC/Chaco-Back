"""Dispositivos en el legajo: la trayectoria de estadías y la plaza que la persona tiene reservada."""

from django.utils.functional import cached_property

from programas.models import Estadia, ReservaPlaza
from programas.selectors.trayectoria import nombre_publicable, trayectoria_de, ubicacion_de
from programas.services.dispositivos import CAP_VER, puede_en_programa_dispositivos
from programas.services.estadias import estado_visible

from .base import MAX_EVENTOS, AporteAlLegajo


class AporteDispositivos(AporteAlLegajo):
    """La ve quien es del programa (``dispositivo.ver`` con alcance a Dispositivos), sin filtro por institución.

    Lo que limita es la ubicación reservada: esa institución no se nombra (``nombre_publicable``).
    """

    id = "dispositivos"
    nombre = "Dispositivos"
    template = "legajos/solapas/_dispositivos.html"

    @classmethod
    def permitido(cls, user):
        return super().permitido(user) and puede_en_programa_dispositivos(user, CAP_VER)

    @cached_property
    def _estadias(self):
        return list(
            Estadia.objects.filter(ciudadano=self.ciudadano)
            .select_related("dispositivo__tipo", "plaza__sector", "motivo")
            .order_by("-fecha_ingreso", "-pk")
        )

    @staticmethod
    def _reservas_vigentes():
        # Las de una derivación de Emergencia son de la familia, no de la persona, aunque lleven al responsable.
        return ReservaPlaza.objects.que_toman().filter(derivacion__isnull=True)

    @cached_property
    def _reservas(self):
        return list(
            self._reservas_vigentes()
            .filter(ciudadano=self.ciudadano)
            .select_related("plaza__sector__dispositivo__tipo")
            .order_by("desde", "pk")
        )

    def hay_registros(self):
        return bool(self._estadias or self._reservas)

    @property
    def cantidad(self):
        return len(self._estadias)

    def _fila_de_reserva(self, reserva):
        nombre, tipo, publicable = nombre_publicable(reserva.plaza.sector.dispositivo)
        return {
            "situacion": "Plaza reservada",
            "tono": "warning",
            "detalle": f"{nombre} · {tipo}" if tipo else nombre,
            "nota": ubicacion_de(reserva) if publicable else "",
            "fecha": reserva.desde,
            "hasta": reserva.hasta,
        }

    def filas_de_resumen(self):
        filas = []
        abierta = next((e for e in self._estadias if e.estado == Estadia.Estado.ACTIVA), None)
        estadia = abierta or next(iter(self._estadias), None)
        if estadia is not None:
            nombre, tipo, publicable = nombre_publicable(estadia.dispositivo)
            situacion, tono = estado_visible(estadia)
            filas.append(
                {
                    "situacion": situacion,
                    "tono": tono,
                    "detalle": f"{nombre} · {tipo}" if tipo else nombre,
                    "nota": ubicacion_de(estadia) if publicable else "",
                    "fecha": estadia.fecha_ingreso if abierta else estadia.fecha_egreso or estadia.fecha_ingreso,
                }
            )
        return filas + [self._fila_de_reserva(reserva) for reserva in self._reservas]

    def contexto(self, parametros):
        return {
            **trayectoria_de(self.ciudadano, parametros.get("estadias_page"), usuario=self.user),
            "reservas": [self._fila_de_reserva(reserva) for reserva in self._reservas],
        }

    def eventos(self):
        eventos = []
        for estadia in self._estadias[:MAX_EVENTOS]:
            nombre, tipo, publicable = nombre_publicable(estadia.dispositivo)
            lugar = nombre if publicable else "una institución"
            detalle = " · ".join(filter(None, (tipo, ubicacion_de(estadia)))) if publicable else nombre
            eventos.append(
                {
                    "fecha": estadia.fecha_ingreso,
                    "titulo": f"Ingreso a {lugar}",
                    "detalle": detalle,
                }
            )
            if estadia.fecha_egreso:
                eventos.append(
                    {
                        "fecha": estadia.fecha_egreso,
                        "titulo": f"Egreso de {lugar}",
                        "detalle": estadia.motivo.nombre if estadia.motivo_id else "",
                    }
                )
        for reserva in self._reservas:
            fila = self._fila_de_reserva(reserva)
            eventos.append({"fecha": fila["fecha"], "titulo": fila["situacion"], "detalle": fila["detalle"]})
        return eventos

    @classmethod
    def ids_con_registros(cls, ids, user):
        alojadas = Estadia.objects.filter(ciudadano_id__in=ids).order_by().values_list("ciudadano_id", flat=True)
        con_reserva = cls._reservas_vigentes().filter(ciudadano_id__in=ids).order_by()
        return set(alojadas.union(con_reserva.values_list("ciudadano_id", flat=True)))
