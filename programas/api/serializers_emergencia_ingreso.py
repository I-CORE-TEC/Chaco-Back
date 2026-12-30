"""Cuerpos del ingreso de una persona a una cama desde la app (Cambio 614).

Solo la forma del envío y de las respuestas: las reglas de fondo (plaza libre, persona ya alojada, alta del
legajo) son de ``programas.services.ingreso`` y ``programas.services.estadias``.
"""

from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework import serializers

from core.dni import validar_documento_buscado
from legajos.models import Ciudadano
from programas.api.serializers_emergencia_vinculos import VinculoEnvioSerializer
from programas.services.emergencia_sin_documento import DNI_Y_SIN_DOCUMENTO


class PersonaNuevaEnvioSerializer(serializers.Serializer):
    """El alta manual de la persona que no está en el padrón.

    Lo que el modelo exige de verdad es DNI, nombre y apellido; ``sexo`` y ``fecha_nacimiento`` son opcionales
    (la app los pide, pero una persona sin esos datos no queda sin cama). Sin ``estado_renaper``: no se validó.

    Quien no tiene documento va con ``sin_documento`` y sin ``dni``: ahí sexo, fecha y lugar de nacimiento son
    obligatorios y nace su legajo con un código (``emergencia_sin_documento``).
    """

    dni = serializers.CharField(max_length=32, required=False, allow_blank=True, default="")
    sin_documento = serializers.BooleanField(required=False, default=False)
    provincia_nacimiento = serializers.CharField(required=False, allow_blank=True, default="")
    localidad_nacimiento = serializers.CharField(required=False, allow_blank=True, default="")
    pais_nacimiento = serializers.CharField(required=False, allow_blank=True, default="")
    otra_persona = serializers.BooleanField(required=False, default=False)
    nombre = serializers.CharField(max_length=Ciudadano._meta.get_field("nombre").max_length)
    apellido = serializers.CharField(max_length=Ciudadano._meta.get_field("apellido").max_length)
    # CharField y no ChoiceField: un enum «sexo» más choca con los del esquema (drf-spectacular).
    sexo = serializers.CharField(max_length=1, required=False, allow_null=True, allow_blank=True, default="")
    fecha_nacimiento = serializers.DateField(required=False, allow_null=True, default=None)

    def validate(self, datos):
        if datos["sin_documento"]:
            if datos["dni"]:
                raise serializers.ValidationError({"dni": [DNI_Y_SIN_DOCUMENTO]})
            return datos
        try:
            datos["dni"] = validar_documento_buscado(datos["dni"])
        except ValidationError as error:
            raise serializers.ValidationError({"dni": error.messages}) from None
        return datos

    def validate_sexo(self, valor):
        if valor and valor not in Ciudadano.Genero.values:
            raise serializers.ValidationError("El sexo es F, M o X.")
        return valor or ""

    def validate_fecha_nacimiento(self, valor):
        if valor and valor > timezone.localdate():
            raise serializers.ValidationError("La fecha de nacimiento no puede ser futura.")
        return valor


class FormularioEnvioSerializer(serializers.Serializer):
    """Lo respondido del formulario de ingreso: la versión con la que la app lo dibujó y ``{clave: valor}``."""

    version = serializers.IntegerField(min_value=0)
    respuestas = serializers.DictField(child=serializers.JSONField(), required=False, default=dict)


class IngresarEnvioSerializer(serializers.Serializer):
    """``{plaza_id?, ciudadano_id? | persona_nueva?, formulario?}``: una de las dos formas de indicar a la persona."""

    plaza_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    ciudadano_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    persona_nueva = PersonaNuevaEnvioSerializer(required=False, allow_null=True, default=None)
    formulario = FormularioEnvioSerializer(required=False, allow_null=True, default=None)
    misma_familia = serializers.BooleanField(
        required=False, default=False, help_text="Confirma que es de la familia que ya está en la pieza."
    )
    vinculo = VinculoEnvioSerializer(
        required=False,
        allow_null=True,
        default=None,
        help_text="Opcional: quien ingresa es `tipo_vinculo` de alguien de su pieza. Va en la transacción del ingreso.",
    )

    def validate(self, datos):
        if datos["ciudadano_id"] is None and datos["persona_nueva"] is None:
            raise serializers.ValidationError(
                {"ciudadano_id": ["Indicá a la persona: `ciudadano_id` o `persona_nueva`."]}
            )
        if datos["ciudadano_id"] is not None and datos["persona_nueva"] is not None:
            raise serializers.ValidationError(
                {"persona_nueva": ["Mandá `ciudadano_id` o `persona_nueva`, no las dos."]}
            )
        return datos


class PersonaDelIngresoSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    dni = serializers.CharField()
    codigo_sin_documento = serializers.CharField(help_text="Su código si no tiene documento; si no, vacío.")
    nombre_completo = serializers.CharField()


class AlojamientoDelIngresoSerializer(serializers.Serializer):
    """Dónde está alojada hoy. ``dispositivo``, ``plaza`` y ``desde`` vienen vacíos si es de fuera del alcance."""

    mensaje = serializers.CharField()
    dentro_del_alcance = serializers.BooleanField()
    dispositivo = serializers.CharField(allow_blank=True)
    plaza = serializers.CharField(allow_blank=True)
    desde = serializers.DateTimeField(allow_null=True)


class PersonaDelIngresoRespuestaSerializer(serializers.Serializer):
    encontrada = serializers.BooleanField()
    puede_dar_de_alta = serializers.BooleanField(required=False)
    persona = PersonaDelIngresoSerializer(required=False)
    alojada = serializers.BooleanField(required=False)
    alojamiento = AlojamientoDelIngresoSerializer(required=False, allow_null=True)
    plaza_reservada_id = serializers.IntegerField(required=False, allow_null=True)


class FormularioDeIngresoSerializer(serializers.Serializer):
    definicion = serializers.DictField()
    version = serializers.IntegerField()
    requiere_archivo = serializers.BooleanField()


class FormularioDeIngresoRespuestaSerializer(serializers.Serializer):
    formulario = FormularioDeIngresoSerializer(allow_null=True)
