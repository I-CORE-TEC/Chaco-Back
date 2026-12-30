from django import forms

from legajos.models.contactos import TipoVinculo


class FamiliarForm(forms.Form):
    documento = forms.CharField(
        label="Documento o código",
        max_length=40,
        help_text="La persona tiene que tener legajo.",
        widget=forms.TextInput(attrs={"class": "nodo-field", "autocomplete": "off"}),
    )
    tipo_vinculo = forms.ChoiceField(
        label="Es su…",
        choices=[("", "Elegí el vínculo"), *TipoVinculo.choices],
        widget=forms.Select(attrs={"class": "nodo-field"}),
    )
    convive = forms.BooleanField(label="Viven en la misma casa", required=False)
