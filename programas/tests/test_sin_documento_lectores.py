"""Lo que lee el DNI de un legajo no se rompe, ni mezcla personas, cuando está vacío (Cambio 699)."""

from datetime import date

from django.contrib.auth.models import User
from django.utils import timezone

from conversaciones.models import Conversacion
from core.dni import SIN_DOCUMENTO
from legajos.models import Ciudadano
from portal.selectors.ciudadano import get_ciudadano_conversaciones
from programas.api.serializers import FormularioSerializer
from programas.models import Formulario, InscripcionPrograma, Programa
from programas.selectors.personas_sugeridas import sugerir_personas
from programas.services import dashboard_becas, reportes_becas, siis_envio
from programas.services.becas import resolver_ciudadano_offline
from programas.services.cupo import motivo_bloqueo_aprobacion
from programas.services.padron import identidad_del_caso
from programas.services.proceso_masivo import _solo_los_aprobables, sin_los_que_no_se_envian
from programas.services.respuestas import _identidad_de
from programas.tests.test_becas_revision import _BaseRevisionTest


class LectoresSinDniTests(_BaseRevisionTest):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user("operador")
        self.persona = self.crear_persona("AP80CH-1")
        self.caso = Formulario.objects.create(
            relevamiento=self.rel_a,
            ciudadano=self.persona,
            estado=Formulario.Estado.ENVIADO,
            validado_renaper=True,
        )

    @staticmethod
    def crear_persona(codigo):
        return Ciudadano.objects.create(
            nombre="Ana", apellido="Paz", genero="F", fecha_nacimiento=date(1980, 1, 1), codigo_sin_documento=codigo
        )

    def fresco(self):
        return Formulario.objects.get(pk=self.caso.pk)

    def test_becas_no_lo_aprueba_ni_lo_manda_a_siis(self):
        self.assertIn("DNI", motivo_bloqueo_aprobacion(self.fresco()))
        self.assertFalse(_solo_los_aprobables(Formulario.objects.filter(pk=self.caso.pk)).exists())
        self.assertEqual(siis_envio._base_envio(self.fresco(), self.user)["documento"], "")
        self.assertIn("dni", siis_envio.armar_payload(self.fresco())[1])

    def test_la_lista_de_exclusion_de_siis_no_lo_pierde(self):
        self.assertTrue(sin_los_que_no_se_envian(Formulario.objects.filter(pk=self.caso.pk), ["30111222"]).exists())

    def test_la_identidad_del_caso_es_texto(self):
        self.assertEqual(identidad_del_caso(self.fresco()), ("", "F"))
        self.assertEqual(_identidad_de(self.fresco())["dni"], SIN_DOCUMENTO)

    def test_un_apoderado_sin_dni_no_se_desvincula(self):
        apoderado = self.crear_persona("AP80CH-2")
        caso = self.fresco()
        # Solo un caso del link desvincula al apoderado cuando su DNI ya no coincide.
        type(caso.relevamiento).objects.filter(pk=caso.relevamiento_id).update(tipo="PUBLICO", territorial=None)
        caso.apoderado_ciudadano = apoderado
        caso.save()
        resolver_ciudadano_offline(self.fresco())
        self.assertEqual(self.fresco().apoderado_ciudadano, apoderado)

    def test_la_api_manda_el_dni_como_texto_vacio(self):
        self.assertEqual(FormularioSerializer(self.fresco()).data["ciudadano_dni"], "")

    def test_los_reportes_muestran_el_codigo_sin_consultas_por_fila(self):
        fila = dict(Formulario.objects.values(*dashboard_becas._COLUMNAS_CASO).get(pk=self.caso.pk))
        self.assertEqual(dashboard_becas._identificacion(fila), ("AP80CH-1", "Paz, Ana"))
        self.caso.fecha_aprobacion_reporte = timezone.now()
        with self.assertNumQueries(1):
            reporte = reportes_becas.reporte_beneficiarios_desde_queryset([self.caso])
        self.assertEqual(reporte.filas[0][:2], ("Ana Paz", "AP80CH-1"))

    def test_guardar_el_legajo_no_toca_los_casos(self):
        persona = Ciudadano.objects.get(pk=self.persona.pk)
        with self.assertNumQueries(1):
            persona.save()

    def test_dos_inscripciones_del_mismo_dia_no_chocan(self):
        programa = Programa.objects.create(codigo="P698", nombre="P698")
        for persona in (self.persona, self.crear_persona("AP80CH-2")):
            InscripcionPrograma.objects.create(ciudadano=persona, programa=programa)
        self.assertEqual(InscripcionPrograma.objects.filter(programa=programa).count(), 2)

    def test_el_portal_no_muestra_conversaciones_de_otras_personas_sin_dni(self):
        Conversacion.objects.create(tipo="anonima", dni_ciudadano=None)
        propia = Conversacion.objects.create(tipo="personal", ciudadano_usuario=self.user)
        self.assertEqual(list(get_ciudadano_conversaciones(self.user, self.persona)), [propia])

    def test_las_sugerencias_por_dni_no_lo_ofrecen(self):
        self.assertEqual(sugerir_personas("Paz Ana")["resultados"], [])
