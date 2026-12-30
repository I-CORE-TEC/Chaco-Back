"""Campos de formulario que comparten varios módulos."""

from django import forms


class LocalidadConMunicipioField(forms.ModelChoiceField):
    """La localidad con su municipio entre paréntesis: el nombre solo se repite entre municipios."""

    def label_from_instance(self, localidad):
        return f"{localidad.nombre} ({localidad.municipio.nombre})"
