"""Escenario de la apariencia del link público: dos programas con su link y archivos en un `MEDIA_ROOT` propio."""

import tempfile
from datetime import timedelta
from io import BytesIO

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from PIL import Image

from programas.models import AparienciaLinkPublico, Convocatoria, ProgramaSiis, Relevamiento, Segmento
from programas.selectors.apariencia import VALORES_DATANACH
from programas.tests.base_becas import BecasPantallaTestCase


def png(nombre="logo.png", color="navy"):
    buffer = BytesIO()
    Image.new("RGB", (12, 12), color).save(buffer, "PNG")
    return SimpleUploadedFile(nombre, buffer.getvalue(), content_type="image/png")


class AparienciaTestCase(BecasPantallaTestCase):
    def setUp(self):
        super().setUp()
        media = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(media.cleanup)
        ajuste = override_settings(MEDIA_ROOT=media.name)
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        self.admin = User.objects.create_superuser("admin-apariencia", "a@example.com", "x")
        self.programa, self.link = self.crear_link("Ñachec")
        self.otro_programa, self.otro_link = self.crear_link("Deportes")
        self.sistema = AparienciaLinkPublico.objects.create(nombre="DATAÑACH", es_sistema=True, **VALORES_DATANACH)

    def crear_link(self, nombre, **extra):
        programa, _ = ProgramaSiis.objects.get_or_create(nombre=nombre)
        segmento, _ = Segmento.objects.get_or_create(
            nombre=f"Segmento {nombre}", defaults={"cupo_maximo": 100, "programa": programa}
        )
        hoy = timezone.localdate()
        convocatoria, _ = Convocatoria.objects.get_or_create(
            nombre=f"Convocatoria {nombre}",
            segmento=segmento,
            defaults={"fecha_inicio": hoy - timedelta(days=30), "fecha_fin": hoy + timedelta(days=90)},
        )
        datos = {
            "tipo": Relevamiento.Tipo.PUBLICO,
            "fecha_asignada": timezone.now() - timedelta(days=1),
            "fecha_hasta": timezone.now() + timedelta(days=10),
            **extra,
        }
        return programa, Relevamiento.objects.create(convocatoria=convocatoria, **datos)

    def crear_apariencia(self, nombre="Verde", programa=None, **extra):
        datos = {
            "color_principal": "#1e6e46",
            "color_secundario": "#2f8a3c",
            "color_pie": "#0f3322",
            "titulo": f"Título de {nombre}",
            **extra,
        }
        return AparienciaLinkPublico.objects.create(nombre=nombre, programa=programa or self.programa, **datos)
