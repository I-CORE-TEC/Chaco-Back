"""Formas del vínculo familiar desde la app de campo."""

from rest_framework import serializers

from programas.services.vinculos_de_estadia import PARENTESCOS


class ParentescoSerializer(serializers.Serializer):
    valor = serializers.CharField()
    titulo = serializers.CharField()


class VinculoEnvioSerializer(serializers.Serializer):
    familiar_estadia_id = serializers.IntegerField()
    tipo_vinculo = serializers.ChoiceField(choices=PARENTESCOS)
