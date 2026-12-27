"""Qué apariencia se ve en un link público y cuáles puede elegir cada quien (análisis 011).

La apariencia **efectiva** se resuelve en este orden: la del relevamiento, la predeterminada de su programa,
DATAÑACH. La del relevamiento viene en el mismo SELECT que el link (``select_related("apariencia")``), así que
siempre es la vigente. La predeterminada pide una consulta y se cachea cinco minutos **por programa**: editarla,
archivarla o cambiarla borra esa clave (``services/apariencia.py``).

Los valores de DATAÑACH viven acá y no se leen de su fila: no se edita, y así un link se ve aunque la fila falte.
La fila existe para listarla, duplicarla y elegirla.
"""

from dataclasses import asdict, dataclass

from django.core.cache import cache
from django.db.models import Count, Q
from django.templatetags.static import static
from django.urls import reverse

from core.colores import es_color, opacidad_de_capa
from core.db import q_uuid_en_texto
from programas.models import AparienciaLinkPublico, Relevamiento
from programas.services.autorizacion import programas_siis_visibles

#: Lo que el link mostró siempre. La migración ``0153`` tiene su propia copia.
VALORES_DATANACH = {
    "color_principal": "#5059bc",
    "color_secundario": "#f98dff",
    "color_pie": "#252f40",
    "marca_nombre": "DATAÑACH",
    "marca_bajada": "Portal Ciudadano · Gobierno del Chaco",
    "etiqueta": "Programa +Más Futuro, Incentivo al Mérito",
    "titulo": "Preinscripción alumnos del último año",
    "bajada": "Completá la inscripción en tres pasos. Solo necesitás tu DNI.",
    "texto_confirmacion": "Tu formulario fue recibido y va a ser revisado por el equipo del programa.",
    "texto_no_disponible": "Este formulario ya no admite inscripciones.",
    "contacto_email": "consultasincentivojunvetud@gmail.com",
    "contacto_whatsapp": "3625153720",
    "contacto_aclaracion": "Solo en caso de problemas técnicos.",
}
LOGO_DATANACH = "custom/chaco/mini-logo.png"
#: Los que, vacíos, muestran el texto de DATAÑACH (RN-011-06). El contacto tiene su propia regla.
HEREDABLES = (
    "marca_nombre",
    "marca_bajada",
    "etiqueta",
    "titulo",
    "bajada",
    "texto_confirmacion",
    "texto_no_disponible",
    "contacto_aclaracion",
)
#: Pieza de la URL pública → campo del modelo.
ARCHIVOS_PUBLICOS = {"logo": "logo", "logo2": "logo_secundario", "fondo": "imagen_fondo"}

CACHE_SEGUNDOS = 5 * 60


@dataclass(frozen=True)
class AparienciaEfectiva:
    """Lo que consumen las pantallas del link y el correo: valores listos, sin nada que consultar."""

    nombre: str
    propia: bool
    color_principal: str
    color_secundario: str
    color_pie: str
    marca_nombre: str
    marca_bajada: str
    etiqueta: str
    titulo: str
    bajada: str
    texto_confirmacion: str
    texto_no_disponible: str
    contacto_email: str
    contacto_whatsapp: str
    contacto_aclaracion: str
    logo_propio: str = ""
    logo_secundario: str = ""
    imagen_fondo: str = ""

    @property
    def logo(self):
        """La URL del logo del panel: el cargado o el de siempre."""
        return self.logo_propio or static(LOGO_DATANACH)

    @property
    def segundo_color(self):
        """Sin segundo color el degradé va del principal al principal: un color sólido."""
        return self.color_secundario or self.color_principal

    @property
    def paleta(self):
        return [self.color_principal, self.segundo_color, self.color_pie]

    @property
    def opacidad_capa(self):
        """La capa del color principal que va sobre la imagen de fondo, con punto decimal para CSS."""
        return f"{opacidad_de_capa(self.color_principal):.2f}"

    @property
    def aclaracion_propia(self):
        return self.contacto_aclaracion != VALORES_DATANACH["contacto_aclaracion"]

    @property
    def confirmacion_propia(self):
        return self.texto_confirmacion != VALORES_DATANACH["texto_confirmacion"]


APARIENCIA_DATANACH = AparienciaEfectiva(nombre="DATAÑACH", propia=False, **VALORES_DATANACH)


def url_publica(apariencia, pieza):
    """URL sin sesión de un archivo, o ``""``. El ``v`` cambia con cada guardado: el navegador cachea una hora."""
    if not getattr(apariencia, ARCHIVOS_PUBLICOS[pieza]):
        return ""
    ruta = reverse("portal:apariencia_archivo", args=[apariencia.clave_publica, pieza])
    return f"{ruta}?v={int(apariencia.modificado.timestamp())}" if apariencia.modificado else ruta


def valores_efectivos(apariencia):
    """Los valores que se ven con ``apariencia``, guardada o a medio completar, con lo vacío heredado."""
    if apariencia is None or apariencia.es_sistema:
        return APARIENCIA_DATANACH
    valores = {campo: (getattr(apariencia, campo) or "").strip() or VALORES_DATANACH[campo] for campo in HEREDABLES}
    # El contacto se hereda entero o nada: mostrar el correo de otro programa al lado de un WhatsApp propio
    # mandaría las consultas al lugar equivocado.
    contacto = {campo: getattr(apariencia, campo) or "" for campo in ("contacto_email", "contacto_whatsapp")}
    if not any(contacto.values()):
        contacto = {campo: VALORES_DATANACH[campo] for campo in contacto}
    # Un color termina dentro de un ``style``: lo que no es ``#rrggbb`` no llega a la página, venga de donde venga.
    colores = {
        campo: getattr(apariencia, campo) if es_color(getattr(apariencia, campo)) else VALORES_DATANACH[campo]
        for campo in ("color_principal", "color_pie")
    }
    secundario = apariencia.color_secundario
    return AparienciaEfectiva(
        nombre=apariencia.nombre,
        propia=True,
        color_secundario=secundario if es_color(secundario) else "",
        logo_propio=url_publica(apariencia, "logo"),
        logo_secundario=url_publica(apariencia, "logo2"),
        imagen_fondo=url_publica(apariencia, "fondo"),
        **valores,
        **contacto,
        **colores,
    )


def clave_predeterminada(programa_id):
    return f"becas:apariencia:predeterminada:{programa_id}"


def _predeterminada(programa_id):
    """La efectiva del programa, cacheada. Se guarda un ``dict`` de textos y no el objeto: durante un rolling
    conviven dos versiones de la clase contra el mismo Redis."""
    if programa_id is None:
        return APARIENCIA_DATANACH
    clave = clave_predeterminada(programa_id)
    guardada = cache.get(clave)
    if guardada is not None:
        try:
            return AparienciaEfectiva(**guardada)
        except TypeError:
            pass  # la escribió otra versión: se vuelve a leer
    efectiva = valores_efectivos(
        AparienciaLinkPublico.objects.filter(
            programa_id=programa_id, es_predeterminada=True, estado=AparienciaLinkPublico.Estado.ACTIVA
        ).first()
    )
    cache.set(clave, asdict(efectiva), CACHE_SEGUNDOS)
    return efectiva


def programa_id_de(relevamiento):
    return relevamiento.convocatoria.segmento.programa_id


def apariencia_efectiva(relevamiento):
    """La apariencia con la que se ve el link de ``relevamiento``."""
    if relevamiento.apariencia_id:
        return valores_efectivos(relevamiento.apariencia)
    return _predeterminada(programa_id_de(relevamiento))


def apariencias_elegibles(programa_id, *, actual_id=None):
    """Las que se le pueden asignar a un relevamiento del programa: activas suyas y DATAÑACH.

    ``actual_id`` es la que ya tiene: si se archivó, sigue en la lista para no cambiarla sin querer.
    """
    propias = Q(programa_id=programa_id, estado=AparienciaLinkPublico.Estado.ACTIVA) if programa_id else Q(pk__in=[])
    filtro = propias | Q(es_sistema=True)
    if actual_id:
        filtro |= Q(pk=actual_id)
    return AparienciaLinkPublico.objects.filter(filtro).order_by("es_sistema", "-es_predeterminada", "nombre")


def apariencias_para_alta(programas):
    """Las que se ofrecen al crear un relevamiento: activas de ``programas`` (ids o subconsulta) y DATAÑACH."""
    return AparienciaLinkPublico.objects.filter(
        Q(programa__in=programas, estado=AparienciaLinkPublico.Estado.ACTIVA) | Q(es_sistema=True)
    ).order_by("es_sistema", "programa_id", "-es_predeterminada", "nombre")


def apariencias_visibles(user):
    """Las de los programas que el usuario ve en Becas, más DATAÑACH."""
    programas = programas_siis_visibles(user).order_by().values("pk")
    return AparienciaLinkPublico.objects.filter(Q(programa__in=programas) | Q(es_sistema=True))


def _links_que_la_usan(apariencia):
    """Los relevamientos públicos que se ven con ella: los que la eligieron y, si es la predeterminada, los del
    programa que no eligieron ninguna."""
    filtro = Q(apariencia=apariencia)
    if apariencia.es_predeterminada:
        filtro |= Q(apariencia__isnull=True, convocatoria__segmento__programa_id=apariencia.programa_id)
    return Relevamiento.objects.filter(filtro, tipo=Relevamiento.Tipo.PUBLICO)


def links_abiertos(apariencia):
    """Los links en curso que cambian cuando se guarda ``apariencia`` (RF-011-08)."""
    return (
        _links_que_la_usan(apariencia)
        .filter(estado=Relevamiento.Estado.EN_CURSO)
        .select_related("convocatoria")
        .order_by("convocatoria__nombre", "numero")
    )


def contar_links(apariencias):
    """Le pone ``links_en_curso`` y ``links_cerrados`` a cada apariencia de la página, en dos consultas."""
    apariencias = list(apariencias)
    abiertos = Count("pk", filter=Q(estado=Relevamiento.Estado.EN_CURSO))
    publicos = Relevamiento.objects.filter(tipo=Relevamiento.Tipo.PUBLICO).order_by()
    elegidos = {
        fila["apariencia_id"]: fila
        for fila in publicos.filter(apariencia__in=[a.pk for a in apariencias])
        .values("apariencia_id")
        .annotate(total=Count("pk"), abiertos=abiertos)
    }
    con_herencia = [a.programa_id for a in apariencias if a.es_predeterminada]
    heredados = {}
    if con_herencia:
        heredados = {
            fila["convocatoria__segmento__programa_id"]: fila
            for fila in publicos.filter(apariencia__isnull=True, convocatoria__segmento__programa_id__in=con_herencia)
            .values("convocatoria__segmento__programa_id")
            .annotate(total=Count("pk"), abiertos=abiertos)
        }
    nada = {"total": 0, "abiertos": 0}
    for apariencia in apariencias:
        filas = [elegidos.get(apariencia.pk, nada)]
        if apariencia.es_predeterminada:
            filas.append(heredados.get(apariencia.programa_id, nada))
        apariencia.links_en_curso = sum(fila["abiertos"] for fila in filas)
        apariencia.links_cerrados = sum(fila["total"] for fila in filas) - apariencia.links_en_curso
    return apariencias


def apariencia_con_archivos_publicos(clave):
    """La apariencia cuyos archivos se pueden pedir sin sesión, o ``None``: activa, del sistema o en uso."""
    apariencia = AparienciaLinkPublico.objects.filter(q_uuid_en_texto("clave_publica", clave)).order_by("pk").first()
    if apariencia is None:
        return None
    if apariencia.es_sistema or not apariencia.archivada or _links_que_la_usan(apariencia).exists():
        return apariencia
    return None
