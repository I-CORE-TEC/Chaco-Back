"""Selectors para la app de legajos."""

from .ciudadanos import (  # noqa: F401
    build_ciudadano_detail_context,
    get_ciudadano_unico_de_busqueda,
    get_ciudadanos_queryset,
)
from .contactos import (  # noqa: F401
    build_ciudadano_archivos_payload,
    build_legajo_archivos_payload,
)
from .legajos import (  # noqa: F401
    ESTADO_CERRADO,
    legajos_abiertos,
    resumen_legajos_atencion,
)
