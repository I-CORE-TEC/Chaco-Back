from django import forms

from core.models import Localidad, Provincia
from programas.services.catalogo_geografico import catalogos_geograficos

from ..models import Ciudadano
from ..services.sin_documento import LOCALIDAD_DE_OTRA_PROVINCIA, OBLIGATORIO, validar_datos
from .ciudadanos import INPUT_CLASS

ARGENTINA = "argentina"
OTRO_PAIS = "otro_pais"


class SinDocumentoForm(forms.Form):
    """Los datos con los que se arma el código de quien no tiene documento (Cambio 701).

    La provincia y la localidad viajan por nombre, que es lo que entiende la cascada del
    catálogo (`nodo-cascada-geo.js`), y acá se pasan a instancias. Las reglas son las del
    servicio (`validar_datos`): esto solo las cuelga de su campo.
    """

    nombre = forms.CharField(max_length=120, widget=forms.TextInput(attrs={"class": INPUT_CLASS}))
    apellido = forms.CharField(max_length=120, widget=forms.TextInput(attrs={"class": INPUT_CLASS}))
    genero = forms.ChoiceField(
        label="Género",
        choices=[("", "Elegí una opción"), *Ciudadano.Genero.choices],
        widget=forms.Select(attrs={"class": INPUT_CLASS}),
    )
    fecha_nacimiento = forms.DateField(
        label="Fecha de nacimiento",
        widget=forms.DateInput(attrs={"class": INPUT_CLASS, "type": "date"}, format="%Y-%m-%d"),
    )
    nacio_en = forms.ChoiceField(
        label="¿Dónde nació?",
        choices=[(ARGENTINA, "En Argentina"), (OTRO_PAIS, "En otro país")],
        initial=ARGENTINA,
        widget=forms.Select(attrs={"class": INPUT_CLASS, "x-model": "nacioEn"}),
    )
    provincia = forms.ChoiceField(
        label="Provincia de nacimiento",
        required=False,
        widget=forms.Select(attrs={"class": INPUT_CLASS, "data-geo": "provincia"}),
    )
    localidad = forms.CharField(
        label="Localidad de nacimiento",
        required=False,
        help_text="Si no figura en la lista o no la sabe, dejala vacía.",
        widget=forms.Select(attrs={"class": INPUT_CLASS, "data-geo": "localidad", "data-geo-provincia": "provincia"}),
    )
    pais = forms.CharField(
        label="País de nacimiento",
        max_length=80,
        required=False,
        widget=forms.TextInput(attrs={"class": INPUT_CLASS}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.catalogos = catalogos_geograficos()
        self.fields["provincia"].choices = [
            ("", "Elegí una provincia"),
            *((nombre, nombre) for nombre in self.catalogos["provincias"]),
        ]
        self.fields["localidad"].widget.attrs["data-geo-valor"] = self["localidad"].value() or ""
        # Son obligatorios según dónde nació: el asterisco va, el `required` del navegador no.
        for nombre in ("provincia", "pais"):
            self.fields[nombre].marca_requerido = True

    @property
    def nacio_afuera(self):
        return self["nacio_en"].value() == OTRO_PAIS

    def clean(self):
        datos = super().clean()
        if datos.get("nacio_en") == OTRO_PAIS:
            datos["provincia"] = datos["localidad"] = None
            if not datos.get("pais") and "pais" not in self.errors:
                self.add_error("pais", OBLIGATORIO)
        else:
            datos["pais"] = ""
            self._resolver_lugar(datos)
        for campo, mensaje in validar_datos(datos).items():
            if campo not in self.errors and not (campo == "provincia" and self.nacio_afuera):
                self.add_error(campo, mensaje)
        return datos

    def _resolver_lugar(self, datos):
        nombre, localidad = datos.get("provincia"), datos.get("localidad")
        datos["provincia"] = Provincia.objects.filter(nombre=nombre).order_by("pk").first() if nombre else None
        datos["localidad"] = None
        if localidad and datos["provincia"]:
            # El nombre se repite entre municipios de una provincia; para el lugar de
            # nacimiento alcanza con cualquiera de ellas.
            datos["localidad"] = (
                Localidad.objects.filter(nombre=localidad, municipio__provincia=datos["provincia"])
                .order_by("pk")
                .first()
            )
            if datos["localidad"] is None:
                self.add_error("localidad", LOCALIDAD_DE_OTRA_PROVINCIA)

    def datos_de_alta(self):
        return {campo: valor for campo, valor in self.cleaned_data.items() if campo != "nacio_en"}
