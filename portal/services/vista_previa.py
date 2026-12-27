"""Las pantallas del link público con una apariencia, sin inscribir a nadie (análisis 011, RF-011-02 y 10).

Se renderizan **las mismas plantillas** que ve la persona, con datos de ejemplo: una vista previa dibujada aparte
se desactualizaría sola. ``vista_previa`` apaga en el shell los scripts, Tag Manager y la interacción; el HTML va
en el ``srcdoc`` de un iframe sin permiso para ejecutar scripts.
"""

from types import SimpleNamespace

from django.template.loader import render_to_string
from django.utils.dateparse import parse_date

from portal.forms.inscripcion import InscripcionPaso1Form, InscripcionPaso2Form
from programas.services.becas import definicion_formulario

PANTALLAS = (
    ("paso1", "Paso 1"),
    ("paso2", "Paso 2"),
    ("enviada", "Enviada"),
    ("no_disponible", "No disponible"),
)
IDENTIFICACION_DE_EJEMPLO = {
    "dni": "30123456",
    "sexo": "F",
    "origen": "personas",
    "datos": {"nombre": "Nombre", "apellido": "de ejemplo", "fecha_nacimiento": "2008-05-10"},
}
#: Para una apariencia que todavía no se probó en ningún relevamiento.
DEFINICION_DE_EJEMPLO = {
    "requiere_gps": False,
    "items": [
        {
            "tipo_item": "grupo",
            "clave": "ejemplo",
            "titulo": "Datos de contacto",
            "subtitulo": "Las preguntas son las del formulario de cada convocatoria.",
            "items": [
                {"tipo_item": "campo", "clave": "ej-1", "tipo": "TEXTO", "texto": "Correo", "obligatorio": True},
                {"tipo_item": "campo", "clave": "ej-2", "tipo": "TEXTO", "texto": "Escuela", "obligatorio": False},
            ],
        }
    ],
}


def _paso1(relevamiento):
    return "paso1.html", {"form": InscripcionPaso1Form(), "captcha_tipo": "aritmetico", "captcha_pregunta": "3 + 4"}


def _paso2(relevamiento):
    definicion = definicion_formulario(relevamiento) if relevamiento else DEFINICION_DE_EJEMPLO
    form = InscripcionPaso2Form(definicion=definicion, identificacion=IDENTIFICACION_DE_EJEMPLO)
    return "paso2.html", {
        "form": form,
        "identificacion": IDENTIFICACION_DE_EJEMPLO,
        "nacimiento": parse_date(IDENTIFICACION_DE_EJEMPLO["datos"]["fecha_nacimiento"]),
        "requiere_gps": definicion["requiere_gps"],
        "planos": form.planos(),
    }


def _enviada(relevamiento):
    return "confirmacion.html", {"comprobante": {"numero": 1, "email": "no•••@ejemplo.org", "correo_enviado": True}}


def _no_disponible(relevamiento):
    return "no_disponible.html", {"aun_no_abierto": False}


ARMADORES = {"paso1": _paso1, "paso2": _paso2, "enviada": _enviada, "no_disponible": _no_disponible}


def html_de_vista_previa(apariencia, pantalla, relevamiento=None):
    """El HTML completo de ``pantalla`` con la ``AparienciaEfectiva`` dada. Una pantalla desconocida es el paso 1."""
    plantilla, contexto = ARMADORES.get(pantalla, _paso1)(relevamiento)
    convocatoria = relevamiento.convocatoria if relevamiento else SimpleNamespace(nombre="Convocatoria de ejemplo")
    return render_to_string(
        f"portal/inscripcion/{plantilla}",
        {
            **contexto,
            "relevamiento": relevamiento,
            "convocatoria": convocatoria,
            "apariencia": apariencia,
            "vista_previa": True,
        },
    )
