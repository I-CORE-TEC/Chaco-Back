# Cambio 699: `Ciudadano.dni` admite NULL, que es «no tiene documento». Solo relaja la columna:
# ningún legajo cambia y el código viejo sigue escribiendo el DNI como siempre. El índice UNIQUE
# queda, y en MySQL y MariaDB varios NULL no chocan entre sí.
#
# La vuelta a NOT NULL falla si ya hay legajos sin DNI, y tiene que fallar: no hay DNI que
# ponerles. Primero se les carga uno. Por eso esta release va antes que cualquier pantalla que
# los cree.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("legajos", "0012_ciudadano_coordenadas"),
    ]

    operations = [
        migrations.AlterField(
            model_name="ciudadano",
            name="dni",
            field=models.CharField(
                db_index=True, max_length=20, null=True, unique=True
            ),
        ),
    ]
