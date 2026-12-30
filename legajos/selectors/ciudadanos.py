from django.db.models import Q
from django.utils import timezone

from core.dni import inicio_de_codigo_sin_documento
from core.edad import edad_en_anios
from core.rbac import puede
from programas.services.legajo import aportes_del_legajo

from ..forms.familiar import FamiliarForm
from ..forms.vivienda import NUEVA, ViviendaForm
from ..models import Ciudadano
from ..services.viviendas import AJUSTADO, CRITICO
from .contactos import adjuntos_del_ciudadano


def buscar_ciudadanos_rapido(q):
    """
    Búsqueda rápida para el header del backoffice.
    - Input numérico: busca por DNI exacto.
    - Código de quien no tiene documento, entero o empezado (``MF97BA-1``).
    - Input texto (≥3 chars): busca por nombre o apellido (icontains).
    Retorna máximo 10 ciudadanos activos con datos para el dropdown.
    """
    q = q.strip()
    if not q:
        return []

    qs = Ciudadano.objects.filter(activo=True)

    if q.isdigit():
        qs = qs.filter(dni=q)
    elif codigo := inicio_de_codigo_sin_documento(q):
        qs = qs.filter(codigo_sin_documento__istartswith=codigo)
    elif len(q) >= 3:
        qs = qs.filter(Q(nombre__icontains=q) | Q(apellido__icontains=q))
    else:
        return []

    hoy = timezone.localdate()
    resultados = []
    for c in qs.order_by("apellido", "nombre")[:10]:
        edad = edad_en_anios(c.fecha_nacimiento, hoy)
        resultados.append(
            {
                "id": c.pk,
                "nombre": c.nombre,
                "apellido": c.apellido,
                "dni": c.dni_o_vacio,
                "documento": c.documento_rotulado,
                "edad": edad,
                "foto_url": c.foto.url if c.foto else None,
            }
        )
    return resultados


def get_ciudadanos_queryset(search=""):
    queryset = Ciudadano.objects.filter(activo=True)
    if codigo := inicio_de_codigo_sin_documento(search):
        queryset = queryset.filter(codigo_sin_documento__istartswith=codigo)
    elif search:
        queryset = queryset.filter(
            Q(dni__icontains=search) | Q(nombre__icontains=search) | Q(apellido__icontains=search)
        )
    return queryset.only("id", "nombre", "apellido", "dni", "codigo_sin_documento", "genero", "creado").order_by(
        "apellido", "nombre"
    )


def get_ciudadano_unico_de_busqueda(search=""):
    """El id del único ciudadano activo que responde a la búsqueda, o ``None``.

    Sin texto, con 0 o con 2 o más coincidencias no hay «único». Se lee con ``[:2]``: alcanza
    para distinguir 1 de varios sin contar el padrón entero.
    """
    if not (search or "").strip():
        return None
    ids = list(get_ciudadanos_queryset(search).values_list("pk", flat=True)[:2])
    return ids[0] if len(ids) == 1 else None


#: Las solapas que tiene toda persona. Entre Resumen e Historial van las de los programas que tiene.
SOLAPA_RESUMEN = {"id": "resumen", "nombre": "Resumen", "template": "legajos/solapas/_resumen.html"}
SOLAPA_HISTORIAL = {"id": "historial", "nombre": "Historial", "template": "legajos/solapas/_historial.html"}
SOLAPA_ARCHIVOS = {"id": "archivos", "nombre": "Archivos", "template": "legajos/solapas/_archivos.html"}

#: Filas que cada programa pone en el Resumen, y hechos que muestra el Historial. El resto está en su solapa.
MAX_FILAS_POR_PROGRAMA = 5
MAX_EVENTOS_DEL_HISTORIAL = 50


def _resumen(aportes):
    """Las filas de cada programa, recortadas; ``hay_mas`` avisa que alguna quedó afuera."""

    filas, hay_mas = [], False
    for aporte in aportes:
        propias = aporte.filas_de_resumen()
        hay_mas = hay_mas or len(propias) > MAX_FILAS_POR_PROGRAMA
        filas += [{**fila, "programa": aporte.nombre, "solapa": aporte.id} for fila in propias[:MAX_FILAS_POR_PROGRAMA]]
    return {"filas": filas, "hay_mas": hay_mas, "filas_por_programa": MAX_FILAS_POR_PROGRAMA}


def _historial(ciudadano, aportes):
    """Los hechos de los programas que ``aportes`` deja ver, los adjuntos y el alta, del más nuevo al más viejo."""

    eventos = [evento for aporte in aportes for evento in aporte.eventos()]
    eventos += [
        {"fecha": adjunto.creado, "titulo": "Archivo agregado", "detalle": adjunto.etiqueta}
        for adjunto in adjuntos_del_ciudadano(ciudadano)[:MAX_EVENTOS_DEL_HISTORIAL]
    ]
    eventos.append({"fecha": ciudadano.creado, "titulo": "Alta del legajo"})
    eventos.sort(key=lambda evento: evento["fecha"], reverse=True)
    visibles = [
        {**evento, "cuando": timezone.localtime(evento["fecha"]).strftime("%d/%m/%Y")}
        for evento in eventos[:MAX_EVENTOS_DEL_HISTORIAL]
    ]
    return {"eventos": visibles, "hay_mas": len(eventos) > MAX_EVENTOS_DEL_HISTORIAL}


def _form_vivienda(ciudadano, aportes):
    """El formulario «dónde vive», con lo que ya se sabe cargado."""

    # Sin solapa de familia no hay parientes ni casa: solo se puede cargar una nueva.
    familia = next((aporte for aporte in aportes if aporte.id == "familia"), None)
    casas, familiares = (familia.casas, familia.familiares) if familia else ([], [])
    actual = ciudadano.vivienda
    if actual:
        marcados = [f["persona"].pk for f in familiares if f["persona"].vivienda_id == actual.pk]
    else:
        marcados = [f["persona"].pk for f in familiares if f["convive"] and f["persona"].vivienda_id is None]
    return ViviendaForm(
        casas=casas,
        familiares=[f["persona"] for f in familiares],
        initial={
            "destino": str(actual.pk) if actual else NUEVA,
            "domicilio": ciudadano.domicilio,
            "localidad": ciudadano.localidad_id,
            "cuartos": actual.cuartos if actual else None,
            "tipo_vivienda": ciudadano.tipo_vivienda,
            "tenencia_vivienda": ciudadano.tenencia_vivienda,
            "convivientes": marcados,
        },
    )


def build_ciudadano_detail_context(ciudadano, user=None, parametros=None):
    """La barra de solapas y el contenido de la **abierta** (``?tab=``); las demás navegan.

    Qué solapas de programa hay lo dicen los registros de la persona y el permiso de quien mira
    (``programas.services.legajo``). Una solapa desconocida, o que esta persona no tiene, cae en Resumen.
    """

    parametros = parametros or {}
    aportes = aportes_del_legajo(ciudadano, user)
    solapas = [
        SOLAPA_RESUMEN,
        *(
            {"id": aporte.id, "nombre": aporte.nombre, "template": aporte.template, "cantidad": aporte.cantidad}
            for aporte in aportes
        ),
        SOLAPA_HISTORIAL,
        SOLAPA_ARCHIVOS,
    ]
    abierta = next((solapa for solapa in solapas if solapa["id"] == parametros.get("tab")), SOLAPA_RESUMEN)
    tab = abierta["id"]
    context = {"solapas": solapas, "tab": tab, "template_solapa": abierta["template"]}
    if puede(user, "ciudadano.editar"):
        context["form_vivienda"] = _form_vivienda(ciudadano, aportes)
        context["umbrales"] = (CRITICO, AJUSTADO)
        context["form_familiar"] = FamiliarForm()
    if tab == SOLAPA_RESUMEN["id"]:
        context.update(_resumen(aportes))
        context["puede_ver_sensible"] = puede(user, "ciudadano.sensible")
    elif tab == SOLAPA_HISTORIAL["id"]:
        context.update(_historial(ciudadano, aportes))
    else:
        for aporte in aportes:
            if aporte.id == tab:
                context.update(aporte.contexto(parametros))
    return context
