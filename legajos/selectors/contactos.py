from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.shortcuts import get_object_or_404

from ..models import (
    Adjunto,
    Ciudadano,
    LegajoAtencion,
)
from ..services.linking import get_legajos_queryset_for_ciudadano


def _format_legajo_codigo(legajo):
    return f"{str(legajo.codigo)[:12]}..." if legajo.codigo else str(legajo.id)


def _tamano_de(archivo):
    """El peso del blob, o ``None`` si el archivo ya no está en el storage.

    ``FileField.size`` va al disco: un blob perdido —un restore sin ``media/``, un
    borrado a mano— tiraba ``OSError`` y se llevaba puesta la lista entera (LEG-04).
    El adjunto se sigue listando, marcado como faltante.
    """
    try:
        return archivo.archivo.size
    except OSError:
        return None


def _serialize_adjunto(archivo, *, legajo=None, origen="ciudadano"):
    tamano = _tamano_de(archivo)
    payload = {
        "id": archivo.id,
        "nombre": archivo.archivo.name.split("/")[-1],
        "etiqueta": archivo.etiqueta,
        "url": archivo.archivo.url,
        "tamano": tamano,
        "faltante": tamano is None,
        "fecha_subida": archivo.creado.isoformat(),
        "tipo_origen": origen,
    }
    if legajo is None:
        payload.update({"legajo_id": "-", "legajo_codigo": "Ciudadano"})
    else:
        payload.update(
            {
                "legajo_id": str(legajo.id),
                "legajo_codigo": _format_legajo_codigo(legajo),
            }
        )
    return payload


def adjuntos_del_ciudadano(ciudadano, legajos=None):
    """Los adjuntos de la persona y los de sus acompañamientos, del más nuevo al más viejo."""
    if legajos is None:
        legajos = get_legajos_queryset_for_ciudadano(ciudadano)
    # `select_related` porque se lee `archivo.content_type.model`: sin esto era una consulta por adjunto (LEG-04).
    return (
        Adjunto.objects.filter(
            Q(content_type=ContentType.objects.get_for_model(Ciudadano), object_id=ciudadano.id)
            | Q(
                content_type=ContentType.objects.get_for_model(LegajoAtencion),
                object_id__in=[legajo.id for legajo in legajos],
            )
        )
        .select_related("content_type")
        .order_by("-creado")
    )


def build_ciudadano_archivos_payload(ciudadano_id):
    ciudadano = get_object_or_404(Ciudadano, id=ciudadano_id)
    legajos = list(get_legajos_queryset_for_ciudadano(ciudadano))
    archivos = adjuntos_del_ciudadano(ciudadano, legajos)

    legajos_por_id = {str(legajo.id): legajo for legajo in legajos}
    archivos_data = []
    for archivo in archivos:
        if archivo.content_type.model == "ciudadano":
            archivos_data.append(_serialize_adjunto(archivo))
            continue
        legajo = legajos_por_id.get(str(archivo.object_id))
        if legajo:
            archivos_data.append(_serialize_adjunto(archivo, legajo=legajo, origen="legajo"))

    return {
        "results": archivos_data,
        "count": len(archivos_data),
    }


def build_legajo_archivos_payload(legajo_id):
    legajo = get_object_or_404(LegajoAtencion, id=legajo_id)
    content_type = ContentType.objects.get_for_model(LegajoAtencion)
    archivos = Adjunto.objects.filter(content_type=content_type, object_id=legajo.id).order_by("-creado")
    return {
        "success": True,
        "archivos": [
            {
                "id": archivo.id,
                "nombre": archivo.archivo.name.split("/")[-1],
                "etiqueta": archivo.etiqueta,
                "url": archivo.archivo.url,
                "fecha": archivo.creado.strftime("%d/%m/%Y %H:%M"),
            }
            for archivo in archivos
        ],
    }
