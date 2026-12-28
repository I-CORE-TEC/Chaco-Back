"""Validar a mano la identidad del titular de un caso de Becas, con motivo y traza."""

from django.core.exceptions import ValidationError
from django.db import transaction

from legajos.models import Ciudadano
from programas.models import Formulario
from programas.services.becas import registrar_traza, resolver_ciudadano_offline
from programas.services.inscripcion_publica import caso_del_mismo_legajo
from programas.services.integrantes import crear_integrantes
from programas.services.titular_sin_documento import marcar_duplicado

YA_VALIDADA = "La identidad de este caso ya está validada."


@transaction.atomic
def validar_identidad_a_mano(formulario, usuario, motivo, legajo_id=None):
    """``legajo_id``: el que ya tenía quien se inscribió sin documento; sin él se le crea uno.

    Lanza ``ValidationError`` si otra persona ya validó el caso o si lo declarado no sirve
    para crear el legajo.
    """
    # Con el caso tomado: dos validaciones a la vez dejarían un legajo creado y sin caso.
    formulario = Formulario.objects.select_for_update().get(pk=formulario.pk)
    if formulario.validado_renaper:
        raise ValidationError(YA_VALIDADA)
    formulario.validado_renaper = True
    formulario.identidad_forzada = True
    formulario.identidad_forzada_motivo = motivo
    formulario.origen_validacion = Formulario.OrigenValidacion.FORZADA
    formulario.save(
        update_fields=[
            "validado_renaper",
            "identidad_forzada",
            "identidad_forzada_motivo",
            "origen_validacion",
            "modificado",
        ]
    )
    cambios = [("Validación de identidad", "Pendiente", f"Validada manualmente — {motivo}")]
    if legajo_id and not formulario.ciudadano_id:
        # Con el legajo tomado, quien lo vincule a la vez a otro caso espera y ve este.
        cambios += _vincular(formulario, Ciudadano.objects.select_for_update().get(pk=legajo_id))
    elif not formulario.ciudadano_id:
        # Un caso del link sin legajo lo crea acá, con lo declarado que el operador da por bueno.
        resolver_ciudadano_offline(formulario)
    registrar_traza(formulario, usuario, cambios)
    return crear_integrantes(formulario, usuario)


def _vincular(formulario, legajo):
    formulario.ciudadano = legajo
    formulario.datos_identificacion = None
    formulario.save(update_fields=["ciudadano", "datos_identificacion", "modificado"])
    cambios = [("Legajo", "Sin legajo", f"Se vinculó el que ya tenía ({legajo.documento})")]
    # Recién ahora se sabe quién es: puede tener otro caso en la convocatoria (RN-P5).
    previo = None if formulario.duplicado_de_id else caso_del_mismo_legajo(formulario)
    if previo:
        marcar_duplicado(formulario, previo)
        cambios.append(("Posible duplicado", "No", f"La persona ya tiene el caso {previo.numero}"))
    return cambios
