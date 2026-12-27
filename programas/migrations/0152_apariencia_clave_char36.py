# La columna `AparienciaLinkPublico.clave_publica` (0151) se lleva a `char(36)` en MySQL/MariaDB: con MariaDB
# 10.7+ Django 5 manda el UUID **con guiones** y una columna `char(32)` —la que queda tras un restore desde
# MySQL— da «Data too long» (patrón de programas.0145, Cambio 99). La tabla es nueva: no hay filas que
# normalizar al ir. Va aparte de 0151 para que el CreateModel (no idempotente) no corra con `atomic = False`;
# acá el paso se condiciona al tipo real de la columna (`modificar_columna`).

from django.db import migrations

from core.migraciones import modificar_columna

TABLA = "programas_apariencialinkpublico"
COLUMNA = "clave_publica"


def ampliar_uuid_mysql(apps, schema_editor):
    if schema_editor.connection.vendor != "mysql":
        return
    modificar_columna(schema_editor, TABLA, COLUMNA, "char(36)", "NOT NULL")


def restaurar_uuid_mysql(apps, schema_editor):
    if schema_editor.connection.vendor != "mysql":
        return
    # RED-18: se normaliza a hex antes de achicar, o MariaDB trunca los UUID con guiones.
    schema_editor.execute(
        f"UPDATE {TABLA} SET {COLUMNA} = REPLACE({COLUMNA}, '-', '') WHERE CHAR_LENGTH({COLUMNA}) = 36"
    )
    modificar_columna(schema_editor, TABLA, COLUMNA, "char(32)", "NOT NULL")


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("programas", "0151_apariencia_link_publico"),
    ]

    operations = [
        migrations.RunPython(ampliar_uuid_mysql, restaurar_uuid_mysql),
    ]
