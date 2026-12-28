# Cambio 699: código propio y lugar de nacimiento de quien no tiene documento. Cuatro columnas
# nuevas `NULL` sin default: los legajos existentes no cambian y el código viejo, que no las
# nombra, sigue dando de alta.

import django.db.models.deletion
from django.db import migrations, models
from django.db.migrations.exceptions import IrreversibleError

MENSAJE_BARRERA = (
    "Hay legajos sin DNI: revertir legajos.0014 borraría sus códigos y legajos.0013 no podría "
    "volver a exigir el DNI. Volver atrás se hace bajando solo el código (esta migración es "
    "compatible con la versión anterior) o con restore: runbook D.4 de docs/internal/processes.md."
)


def sin_cambios(apps, schema_editor):
    """La barrera no toca nada hacia adelante: solo existe para el camino de vuelta."""


def frenar_si_hay_personas_sin_dni(apps, schema_editor):
    # Es la última operación, así que al desaplicar corre primera: aborta antes de cualquier DDL.
    # Es condicional: mientras nadie haya cargado una persona sin DNI, se puede volver.
    if apps.get_model("legajos", "Ciudadano").objects.filter(dni__isnull=True).exists():
        raise IrreversibleError(MENSAJE_BARRERA)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0005_municipios_chaco_general_san_martin_las_palmas"),
        ("legajos", "0013_ciudadano_dni_opcional"),
    ]

    operations = [
        migrations.AddField(
            model_name="ciudadano",
            name="codigo_sin_documento",
            field=models.CharField(
                blank=True,
                editable=False,
                max_length=20,
                null=True,
                unique=True,
                verbose_name="Código sin documento",
            ),
        ),
        migrations.AddField(
            model_name="ciudadano",
            name="localidad_nacimiento",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="nacidos",
                to="core.localidad",
                verbose_name="Localidad de nacimiento",
            ),
        ),
        migrations.AddField(
            model_name="ciudadano",
            name="pais_nacimiento",
            field=models.CharField(
                blank=True, max_length=80, null=True, verbose_name="País de nacimiento"
            ),
        ),
        migrations.AddField(
            model_name="ciudadano",
            name="provincia_nacimiento",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="nacidos",
                to="core.provincia",
                verbose_name="Provincia de nacimiento",
            ),
        ),
        migrations.RunPython(sin_cambios, frenar_si_hay_personas_sin_dni),
    ]
