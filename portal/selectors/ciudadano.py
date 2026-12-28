from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404

from conversaciones.models import Conversacion


def get_ciudadano_perfil(user):
    return user.ciudadano_perfil


def q_conversaciones_de(user, ciudadano):
    """Las de su usuario y las de su DNI. Sin DNI, solo las de su usuario.

    ``dni_ciudadano=None`` sería ``IS NULL``: traería las conversaciones anónimas y las de
    cualquier otra persona sin documento.
    """
    propias = Q(ciudadano_usuario=user)
    return propias | Q(dni_ciudadano=ciudadano.dni) if ciudadano.dni else propias


def get_ciudadano_conversaciones(user, ciudadano):
    return Conversacion.objects.filter(q_conversaciones_de(user, ciudadano)).order_by("-fecha_inicio")


def get_ciudadano_conversacion_or_404(user, ciudadano, pk):
    conversacion = get_object_or_404(
        Conversacion.objects.prefetch_related("mensajes"),
        pk=pk,
    )
    es_de_su_dni = bool(ciudadano.dni) and conversacion.dni_ciudadano == ciudadano.dni
    if not es_de_su_dni and conversacion.ciudadano_usuario != user:
        raise Http404
    return conversacion
