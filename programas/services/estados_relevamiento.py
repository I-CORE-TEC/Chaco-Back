"""Cambios de estado de un relevamiento de Becas, para la web y la app de campo (Cambio 690).

Cada función mueve el relevamiento solo si **en la base** sigue en uno de los estados
``desde``, y devuelve si lo movió. La condición va en el mismo ``UPDATE``: entre que la
pantalla lo leyó y lo guarda pudo cerrarlo el proceso nocturno u otro usuario.

Quién puede hacerlo, la pausa y el mensaje de error los resuelve quien llama. El cierre
por fecha vive en :mod:`programas.services.vencimientos`.
"""

from django.utils import timezone

from programas.models import Relevamiento

Estado = Relevamiento.Estado


def iniciar(relevamiento):
    return _mover(relevamiento, (Estado.ASIGNADO,), Estado.EN_CURSO)


def finalizar(relevamiento, *, desde):
    return _mover(relevamiento, desde, Estado.FINALIZADO, fecha_finalizado=timezone.now())


def convocatoria_admite_campo(relevamiento):
    """Si la convocatoria cerró o venció, el proceso nocturno desharía la vuelta a campo."""
    convocatoria = relevamiento.convocatoria
    return convocatoria.activo and not convocatoria.esta_vencida


def volver_a_campo(relevamiento, *, desde, **campos):
    return _mover(
        relevamiento, desde, Estado.EN_CURSO, fecha_finalizado=None, cerrado_automaticamente_en=None, **campos
    )


def terminar(relevamiento, *, desde):
    return _mover(relevamiento, desde, Estado.TERMINADO, cerrado_automaticamente_en=None)


def _mover(relevamiento, desde, hacia, **campos):
    campos = {"estado": hacia, "modificado": timezone.now(), **campos}
    if not Relevamiento.objects.filter(pk=relevamiento.pk, estado__in=desde).update(**campos):
        return False
    for campo, valor in campos.items():
        setattr(relevamiento, campo, valor)
    return True
