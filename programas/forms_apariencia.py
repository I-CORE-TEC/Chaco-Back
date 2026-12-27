"""Formularios de la apariencia del link público de Becas (análisis 011)."""

from django import forms

from core.colores import es_color
from core.widgets import ColorInput, ImagenInput
from programas.models import AparienciaLinkPublico, ProgramaSiis
from programas.selectors.apariencia import VALORES_DATANACH, apariencias_elegibles, programa_id_de

INPUT_CLASS = "nodo-field"
ACEPTA_IMAGENES = ".png,.jpg,.jpeg,.webp"


def _texto(**attrs):
    return forms.TextInput(attrs={"class": INPUT_CLASS, **attrs})


def _parrafo(filas=2):
    return forms.Textarea(attrs={"class": INPUT_CLASS, "rows": filas})


def _imagen():
    return ImagenInput(attrs={"class": INPUT_CLASS, "accept": ACEPTA_IMAGENES})


class AparienciaForm(forms.ModelForm):
    """Alta y edición. El alta arranca con los valores de DATAÑACH: se cambia lo que haga falta."""

    class Meta:
        model = AparienciaLinkPublico
        fields = [
            "programa",
            "nombre",
            "logo",
            "logo_secundario",
            "marca_nombre",
            "marca_bajada",
            "color_principal",
            "color_secundario",
            "color_pie",
            "imagen_fondo",
            "etiqueta",
            "titulo",
            "bajada",
            "texto_confirmacion",
            "texto_no_disponible",
            "contacto_email",
            "contacto_whatsapp",
            "contacto_aclaracion",
        ]
        widgets = {
            "programa": forms.Select(attrs={"class": INPUT_CLASS}),
            "nombre": _texto(),
            "logo": _imagen(),
            "logo_secundario": _imagen(),
            "imagen_fondo": _imagen(),
            "marca_nombre": _texto(),
            "marca_bajada": _texto(),
            "color_principal": ColorInput(attrs={"class": INPUT_CLASS}, contraste=True),
            "color_secundario": ColorInput(attrs={"class": INPUT_CLASS}),
            "color_pie": ColorInput(attrs={"class": INPUT_CLASS}, contraste=True),
            "etiqueta": _texto(),
            "titulo": _texto(),
            "bajada": _parrafo(),
            "texto_confirmacion": _parrafo(3),
            "texto_no_disponible": _parrafo(3),
            "contacto_email": forms.EmailInput(attrs={"class": INPUT_CLASS}),
            "contacto_whatsapp": _texto(inputmode="numeric"),
            "contacto_aclaracion": _texto(),
        }
        labels = {"imagen_fondo": "Imagen que reemplaza el degradé"}
        help_texts = {
            "nombre": "Solo se ve en el backoffice.",
            "logo": "PNG, JPG o WebP, hasta 1 MB y 2000 px. Va sobre un recuadro blanco. Sin logo se ve el de DATAÑACH.",
            "logo_secundario": "Opcional. Se muestra en el pie sobre un recuadro blanco, por ejemplo el del Ministerio.",
            "imagen_fondo": (
                "Opcional. PNG, JPG o WebP, hasta 1 MB y 2000 px; conviene vertical. "
                "Se oscurece para que el texto blanco se lea."
            ),
            "color_secundario": "El otro extremo del degradé. Si queda vacío, el panel va de un solo color.",
            "titulo": "Hasta 90 caracteres.",
            "contacto_whatsapp": "Solo números, sin 0 ni 15. No se muestra en el paso 1.",
            "contacto_aclaracion": "Debajo del contacto, en el pie.",
        }

    def __init__(self, *args, programas=None, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            # Una apariencia no cambia de programa: la usan links del suyo.
            del self.fields["programa"]
        else:
            campo = self.fields["programa"]
            campo.queryset = programas if programas is not None else ProgramaSiis.objects.none()
            campo.required = True
            campo.empty_label = "Elegí un programa"
            for nombre, valor in VALORES_DATANACH.items():
                self.initial.setdefault(nombre, valor)
        for nombre, valor in VALORES_DATANACH.items():
            if not nombre.startswith(("color_", "contacto_e", "contacto_w")):
                self.fields[nombre].widget.attrs["placeholder"] = valor

    def clean_nombre(self):
        return self.cleaned_data["nombre"].strip()

    def clean(self):
        cleaned = super().clean()
        for campo in ("color_principal", "color_secundario", "color_pie"):
            if cleaned.get(campo):
                cleaned[campo] = cleaned[campo].lower()
        programa = self.instance.programa if self.instance.pk else cleaned.get("programa")
        nombre = cleaned.get("nombre")
        if programa and nombre:
            # Sin distinguir mayúsculas, como la restricción de la base en MySQL y MariaDB.
            repetida = AparienciaLinkPublico.objects.filter(programa=programa, nombre__iexact=nombre)
            if repetida.exclude(pk=self.instance.pk).exists():
                self.add_error("nombre", "Ya hay una apariencia con ese nombre en el programa.")
        if (
            cleaned.get("contacto_whatsapp")
            and not cleaned.get("contacto_email")
            and "contacto_email" not in self.errors
        ):
            self.add_error("contacto_email", "Cargá también un correo: en el paso 1 del link es lo único que se ve.")
        return cleaned

    def apariencia_tentativa(self):
        """Lo que hay en pantalla, aunque no se pueda guardar: es lo que dibuja la vista previa.

        No se guarda nunca. Un color con poco contraste se muestra igual —el aviso está en su campo—; uno mal
        escrito cae al de DATAÑACH en ``valores_efectivos``.
        """
        self.is_valid()
        tentativa = AparienciaLinkPublico(nombre=self.data.get("nombre", "")[:80])
        for campo in VALORES_DATANACH:
            valor = self.cleaned_data.get(campo)
            if valor is None:
                valor = (self.data.get(campo) or "").strip()
                if campo.startswith("color_"):
                    valor = valor if es_color(valor) else ""
                else:
                    valor = valor[: self.fields[campo].max_length]
            setattr(tentativa, campo, valor)
        return tentativa


class OpcionesAparienciaSelect(forms.RadioSelect):
    """Las apariencias como tarjetas con miniatura (mockup 1c). Cada opción lleva el programa al que pertenece:
    ``nodo-apariencia.js`` muestra las de la convocatoria elegida."""

    template_name = "programas/becas/apariencias/_opciones_widget.html"

    def create_option(self, *args, **kwargs):
        opcion = super().create_option(*args, **kwargs)
        opcion["apariencia"] = getattr(opcion["value"], "instance", None)
        return opcion


def campo_apariencia(queryset, *, widget=None):
    """El «Apariencia del link» de los formularios de relevamiento. Vacío = la predeterminada del programa."""
    return forms.ModelChoiceField(
        queryset=queryset,
        required=False,
        # Con radios, Django saca la opción vacía salvo que se le diga ``blank``.
        blank=True,
        label="Apariencia del link",
        empty_label="La predeterminada del programa",
        help_text="Colores, logo y textos que ve la persona. Solo aparecen las activas del programa.",
        widget=widget or OpcionesAparienciaSelect(),
        error_messages={"invalid_choice": "Esa apariencia no es de este programa o está archivada."},
    )


class AparienciaRelevamientoForm(forms.Form):
    """Cambiar la apariencia de un link ya creado, desde el detalle del relevamiento."""

    def __init__(self, *args, relevamiento, **kwargs):
        kwargs.setdefault("initial", {"apariencia": relevamiento.apariencia_id})
        super().__init__(*args, **kwargs)
        self.fields["apariencia"] = campo_apariencia(
            apariencias_elegibles([programa_id_de(relevamiento)], actual_id=relevamiento.apariencia_id),
            widget=forms.Select(attrs={"class": INPUT_CLASS}),
        )
        self.fields["apariencia"].label_from_instance = etiqueta_apariencia


def etiqueta_apariencia(apariencia):
    if apariencia.es_sistema:
        return f"{apariencia.nombre} (sistema)"
    if apariencia.archivada:
        return f"{apariencia.nombre} (archivada)"
    return apariencia.nombre
