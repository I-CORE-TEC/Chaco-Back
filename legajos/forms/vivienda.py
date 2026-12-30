from django import forms

from legajos.models import Vivienda

NUEVA = "nueva"


class ViviendaForm(forms.ModelForm):
    """Dónde vive la persona y quién vive con ella.

    ``casas`` y ``familiares`` acotan lo que se puede elegir: las viviendas de la propia familia y sus personas.
    """

    destino = forms.ChoiceField(label="Casa")
    convivientes = forms.TypedMultipleChoiceField(label="Quiénes viven en esta casa", coerce=int, required=False)

    class Meta:
        model = Vivienda
        fields = ["domicilio", "cuartos", "tipo_vivienda", "tenencia_vivienda"]
        widgets = {
            "domicilio": forms.TextInput(attrs={"class": "nodo-field"}),
            "cuartos": forms.NumberInput(attrs={"class": "nodo-field", "min": 1, "max": 30}),
            "tipo_vivienda": forms.Select(attrs={"class": "nodo-field"}),
            "tenencia_vivienda": forms.Select(attrs={"class": "nodo-field"}),
        }

    def __init__(self, *args, persona, casas, familiares, **kwargs):
        super().__init__(*args, **kwargs)
        self.persona = persona
        self.casas = {str(casa.pk): casa for casa in casas}
        self.familiares = {familiar.pk: familiar for familiar in familiares}
        self.fields["destino"].choices = [*((pk, casa.domicilio) for pk, casa in self.casas.items()), (NUEVA, NUEVA)]
        self.fields["convivientes"].choices = [(pk, familiar) for pk, familiar in self.familiares.items()]
        self.fields["domicilio"].required = False

    def clean(self):
        datos = super().clean()
        if datos.get("destino") == NUEVA and not datos.get("domicilio"):
            self.add_error("domicilio", "Escribí el domicilio de la casa.")
        return datos

    @property
    def casa_elegida(self):
        return self.casas.get(self.cleaned_data["destino"])

    @property
    def convivientes_elegidos(self):
        return [self.familiares[pk] for pk in self.cleaned_data["convivientes"]]
