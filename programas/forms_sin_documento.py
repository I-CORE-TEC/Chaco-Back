"""Los campos de quien no tiene documento, los mismos en el Formulario 1 y en la ficha de Emergencia.

La Provincia y la Localidad viajan por nombre, que es lo que entiende la cascada del catálogo
(``nodo-cascada-geo.js``): la pantalla que los muestra embebe ``catalogos-geo`` y carga ese script.
Las reglas las pone ``emergencia_sin_documento``.
"""

from django import forms

from core.widgets import SwitchInput
from programas.forms import INPUT_CLASS
from programas.services.catalogo_geografico import catalogos_geograficos


def sin_documento():
    return forms.BooleanField(
        label="No tiene documento",
        required=False,
        help_text="Queda en el legajo con un código propio. Completá sexo, nacimiento y dónde nació.",
        widget=SwitchInput(),
    )


def provincia_nacimiento():
    return forms.ChoiceField(
        label="Provincia de nacimiento",
        required=False,
        help_text="Solo para quien no tiene documento.",
        widget=forms.Select(attrs={"class": INPUT_CLASS, "data-geo": "provincia"}),
    )


def localidad_nacimiento():
    return forms.CharField(
        label="Localidad de nacimiento",
        required=False,
        help_text="Si no figura o no la sabe, dejala vacía.",
        widget=forms.Select(
            attrs={"class": INPUT_CLASS, "data-geo": "localidad", "data-geo-provincia": "provincia_nacimiento"}
        ),
    )


def pais_nacimiento():
    return forms.CharField(
        label="País de nacimiento",
        required=False,
        max_length=80,
        help_text="Solo si nació en otro país; dejá la provincia vacía.",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS}),
    )


def otra_persona():
    return forms.BooleanField(
        label="Es otra persona",
        required=False,
        help_text="Marcalo si el sistema avisa que puede tener legajo y no es ella.",
        widget=SwitchInput(),
    )


def preparar_lugar(form):
    """Las provincias del catálogo y la localidad ya elegida. Devuelve el catálogo para la página."""

    catalogos = catalogos_geograficos()
    form.fields["provincia_nacimiento"].choices = [
        ("", "Elegí una provincia"),
        *((nombre, nombre) for nombre in catalogos["provincias"]),
    ]
    form.fields["localidad_nacimiento"].widget.attrs["data-geo-valor"] = form["localidad_nacimiento"].value() or ""
    return catalogos
