# Cambio 698: código propio y lugar de nacimiento de quien no tiene documento. Cuatro columnas
# nuevas `NULL` sin default: los legajos existentes no cambian y el código viejo, que no las
# nombra, sigue dando de alta.

import django.db.models.deletion
from django.db import migrations, models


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
    ]
