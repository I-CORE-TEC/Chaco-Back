# Crea DATAÑACH, la apariencia del sistema, con lo que hoy muestra el link público (análisis 011, RF-011-07).
# Los valores van escritos acá y no importados: una migración aplicada no puede cambiar porque cambie el código.
# Sin logo cargado: la del sistema usa el `mini-logo.png` estático, como hoy.
# Reversa: borra esa fila; los relevamientos que la tenían elegida quedan sin apariencia, que se ve igual.

from django.db import migrations

VALORES = {
    "nombre": "DATAÑACH",
    "color_principal": "#5059bc",
    "color_secundario": "#f98dff",
    "color_pie": "#252f40",
    "marca_nombre": "DATAÑACH",
    "marca_bajada": "Portal Ciudadano · Gobierno del Chaco",
    "etiqueta": "Programa +Más Futuro, Incentivo al Mérito",
    "titulo": "Preinscripción alumnos del último año",
    "bajada": "Completá la inscripción en tres pasos. Solo necesitás tu DNI.",
    "texto_confirmacion": "Tu formulario fue recibido y va a ser revisado por el equipo del programa.",
    "texto_no_disponible": "Este formulario ya no admite inscripciones.",
    "contacto_email": "consultasincentivojunvetud@gmail.com",
    "contacto_whatsapp": "3625153720",
    "contacto_aclaracion": "Solo en caso de problemas técnicos.",
}


def crear(apps, schema_editor):
    Apariencia = apps.get_model("programas", "AparienciaLinkPublico")
    # Idempotente: el reintento de una migración cortada no crea una segunda.
    if not Apariencia.objects.filter(es_sistema=True).exists():
        Apariencia.objects.create(es_sistema=True, **VALORES)


def borrar(apps, schema_editor):
    Apariencia = apps.get_model("programas", "AparienciaLinkPublico")
    Relevamiento = apps.get_model("programas", "Relevamiento")
    Relevamiento.objects.filter(apariencia__es_sistema=True).update(apariencia=None)
    Apariencia.objects.filter(es_sistema=True).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("programas", "0152_apariencia_clave_char36"),
    ]

    operations = [
        migrations.RunPython(crear, borrar),
    ]
