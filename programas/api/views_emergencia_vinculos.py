"""API de campo: vínculo familiar entre personas alojadas.

Pide admitir en el edificio (``dispositivo.admitir``) y ver personas (``ciudadano.ver``), no editar el legajo: :func:`~programas.services.plazas_app.puede_vincular`. Estadía
terminada, inexistente o de un edificio que el usuario no ve: **404**; sin permiso: **403** ``SIN_PERMISO``.
"""

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response

from programas.api.serializers_emergencia_vinculos import ParentescoSerializer, VinculoEnvioSerializer
from programas.api.views_emergencia import _SIN_MODULO, _SIN_TOKEN, _400, _VistaDeCampo
from programas.api.views_emergencia_estadias import _mapa_actualizado
from programas.models import Estadia
from programas.services.plazas_app import puede_vincular, q_plazas_en_alcance
from programas.services.vinculos_de_estadia import PARENTESCOS, vincular_alojados

MENSAJE_SIN_VINCULAR = "No tenés permiso para cargar vínculos familiares."


def sin_permiso_de_vinculo():
    return Response({"detail": MENSAJE_SIN_VINCULAR, "code": "SIN_PERMISO"}, status=status.HTTP_403_FORBIDDEN)


class ParentescosView(_VistaDeCampo):
    @extend_schema(
        responses={200: ParentescoSerializer(many=True), 401: _SIN_TOKEN, 403: _SIN_MODULO},
        description="Los parentescos que cuentan como familia (sin amigo, vecino ni referente).",
    )
    def get(self, request):
        filas = [{"valor": valor, "titulo": titulo} for valor, titulo in PARENTESCOS]
        return Response(ParentescoSerializer(filas, many=True).data)


class VinculosDeEstadiaView(_VistaDeCampo):
    @extend_schema(
        request=VinculoEnvioSerializer,
        responses={
            201: OpenApiResponse(description="`{ok: true, mapa}`: el mapa del edificio."),
            400: _400("`familiar_estadia_id` o `tipo_vinculo`: ya no está alojada acá, es la misma o ya figura."),
            401: _SIN_TOKEN,
            403: OpenApiResponse(description="`code: SIN_PERMISO`."),
            404: OpenApiResponse(description="La estadía terminó, no existe o es de un edificio que no ve."),
        },
        description="La persona de la estadía `{id}` es `tipo_vinculo` de la persona de `familiar_estadia_id`.",
    )
    def post(self, request, pk):
        consulta = (
            Estadia.objects.activas()
            .select_related("ciudadano", "dispositivo__tipo", "plaza__sector")
            .filter(q_plazas_en_alcance(request.user, "dispositivo_id", "plaza__sector__edificio_id"))
        )
        estadia = self._o_404(consulta, pk)
        if estadia.plaza is None or not puede_vincular(
            request.user, estadia.dispositivo, estadia.plaza.sector.edificio_id
        ):
            return sin_permiso_de_vinculo()
        datos, rechazo = self._entrada(VinculoEnvioSerializer, request)
        if rechazo is not None:
            return rechazo
        _, rechazo = self._ejecutar(
            lambda: vincular_alojados(estadia, datos["familiar_estadia_id"], datos["tipo_vinculo"])
        )
        if rechazo is not None:
            return rechazo
        mapa = _mapa_actualizado(request, estadia.dispositivo, estadia.plaza.sector.edificio_id)
        return Response({"ok": True, "mapa": mapa}, status=status.HTTP_201_CREATED)
