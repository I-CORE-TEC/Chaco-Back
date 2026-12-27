"""Lo que pasa con un caso cuando alguien lo resuelve desde una pantalla (Cambio 692).

Aprobar y promover viven en :mod:`programas.services.cupo`. Acá están el rechazo, el
descarte de una carga duplicada y el alta en SIIS que sigue a una aprobación. Los errores
de regla salen como ``ValidationError`` con el texto que ve el operador; el permiso y el
alcance los controla la vista.
"""

import logging

from django.core.exceptions import ValidationError
from django.db import transaction

from programas.models import Formulario
from programas.services.becas import registrar_traza
from programas.services.cupo import cerrar_espera_activa
from programas.services.siis_envio import Catalogos, enviar_beneficiario_a_siis, mensaje_envio

logger = logging.getLogger(__name__)

CONSERVAR_PREVIO = "conservar_previo"
CONSERVAR_ACTUAL = "conservar_actual"


def informar_a_siis(formulario, user):
    """Alta del beneficiario en SIIS tras la aprobación o la promoción.

    Va afuera de la transacción que resolvió el caso y **nunca la deshace**: un fallo acá
    se registra (o se loguea) y el coordinador reintenta desde el caso. Devuelve
    ``(nivel, texto)`` y no avisa por su cuenta: quien llama decide si el texto va solo o
    pegado al del desenlace (ALR-16).
    """
    try:
        # SIIS-09: dentro de un request los catálogos salen de la copia local,
        # nunca de la red. Ver ``Catalogos.sin_red``.
        envio = enviar_beneficiario_a_siis(formulario, user, catalogos=Catalogos.sin_red())
    except ValueError as error:
        # SIIS-04: el estado releído bajo lock ya no habilita el envío (otro
        # revisor lo rechazó o lo dio de baja entre la carga y el POST).
        return "warning", str(error)
    except Exception:  # noqa: BLE001 — la resolución ya está confirmada
        logger.exception("Fallo inesperado al informar el beneficiario %s a SIIS", formulario.pk)
        return "error", "No se pudo informar el beneficiario a SIIS; reintentá desde el caso."
    return mensaje_envio(envio)


@transaction.atomic
def rechazar_caso(formulario, motivo, user, *, motivo_sin_consulta=""):
    """Rechaza el caso si **sigue** pendiente; si no, ``ValidationError`` y no toca nada.

    El caso que trae la vista se leyó antes de consultar a SIIS: en esa ventana otro
    request (o el proceso masivo) puede aprobarlo. Sin candado, el rechazo pisaba esa
    aprobación —le liberaba el cupo y le mandaba el correo de «no fue aprobado»— sin dejar
    rastro. Se decide con el estado releído bajo candado.
    """
    estado_actual = (
        Formulario.objects.select_for_update().filter(pk=formulario.pk).values_list("estado", flat=True).first()
    )
    if estado_actual != Formulario.Estado.ENVIADO:
        raise ValidationError("Otro usuario resolvió este caso mientras lo rechazabas. No se cambió nada.")
    formulario.estado = Formulario.Estado.RECHAZADO
    formulario.motivo_rechazo = motivo
    formulario.save(update_fields=["estado", "motivo_rechazo", "modificado"])
    cambios = [("estado", estado_actual, f"RECHAZADO: {motivo}")]
    if motivo_sin_consulta:
        cambios.append(("Consulta SIIS", "No se pudo consultar", motivo_sin_consulta))
    registrar_traza(formulario, user, cambios)
    # Rechazado sale de la lista de espera: si no, seguía ocupando un
    # lugar y se lo podía promover a APROBADO desde Cupo.
    cerrar_espera_activa(formulario, user, "caso rechazado")


@transaction.atomic
def resolver_duplicado(formulario, decision, user):
    """Descarta una de las dos cargas de la misma persona. Devuelve el texto del resultado.

    Ninguna de las dos ramas manda el aviso del Cambio 44, y es deliberado: las dos cargas
    son de la MISMA persona en el mismo relevamiento, así que rechazar una es limpieza, no la
    resolución de su inscripción. La que sobrevive queda ENVIADO y recibe su correo cuando
    se resuelva; avisar acá le diría «no fue aprobada» a alguien cuyo trámite sigue abierto.
    """
    # Las dos cargas en una consulta y por pk: es el orden en que las toma el cruce del
    # padrón, y al revés los dos se esperarían entre sí (Cambio 687).
    cargas = {
        carga.pk: carga
        for carga in Formulario.objects.select_for_update()
        .filter(pk__in=[formulario.pk, formulario.duplicado_de_id])
        .order_by("pk")
    }
    formulario, previo = cargas[formulario.pk], cargas.get(formulario.duplicado_de_id)
    if previo is None:
        raise ValidationError("No se encontró la carga anterior vinculada.")
    # La vista miró ``conflicto_resuelto`` sin candado: pudo resolverse desde otra pestaña.
    if formulario.conflicto_resuelto:
        raise ValidationError("El conflicto ya lo resolvió otro usuario.")

    if decision == CONSERVAR_PREVIO:
        if formulario.estado != Formulario.Estado.ENVIADO:
            raise ValidationError("Esta carga ya fue resuelta y no puede descartarse desde aquí.")
        _descartar(
            formulario,
            user,
            motivo=f"Carga duplicada del Formulario {previo.numero}.",
            traza=f"Se conservó el caso {previo.numero}",
        )
        texto = f"Se conservó el caso {previo.numero} y se descartó esta carga duplicada."
    elif decision == CONSERVAR_ACTUAL:
        if previo.estado != Formulario.Estado.ENVIADO:
            raise ValidationError("La carga anterior ya fue procesada y no puede reemplazarse desde aquí.")
        _descartar(
            previo,
            user,
            motivo=f"Reemplazado por la carga duplicada del Formulario {formulario.numero}.",
            traza=f"Reemplazado por el caso {formulario.numero}",
        )
        registrar_traza(formulario, user, [("Conflicto DNI", "PENDIENTE", "Carga conservada")])
        texto = f"Se conservó esta carga y se descartó el caso {previo.numero}."
    else:
        raise ValidationError("Seleccioná qué carga querés conservar.")

    formulario.conflicto_resuelto = True
    formulario.save(update_fields=["conflicto_resuelto", "modificado"])
    return texto


def _descartar(carga, user, *, motivo, traza):
    estado_anterior = carga.estado
    carga.estado = Formulario.Estado.RECHAZADO
    carga.motivo_rechazo = motivo
    carga.save(update_fields=["estado", "motivo_rechazo", "modificado"])
    registrar_traza(carga, user, [("Conflicto DNI", estado_anterior, traza)])
    cerrar_espera_activa(carga, user, "carga duplicada descartada")
