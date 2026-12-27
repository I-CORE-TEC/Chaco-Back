"""La pausa y ``aprobados_materias`` valen en todas las vías masivas de alta (B-ERR-01).

Antes solo las aplicaba el proceso masivo: ``enviar_casos_siis`` no miraba la
pausa, y ``reenviar_siis_pendientes`` y el vaciado de la tabla intermedia, ninguna
de las dos. Un alta en SIIS no tiene baja.

Cada test pone al lado a otra persona que sí corresponde informar y comprueba que
sale: sin eso, un comando que no manda a nadie también pasaría. Las llamadas a SIIS
van siempre simuladas.
"""

from datetime import date
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import override_settings

from legajos.models import Ciudadano
from programas.models import (
    AltaIntermediaSIIS,
    Convocatoria,
    EnvioSIIS,
    Formulario,
    ProgramaSiis,
    Relevamiento,
    Segmento,
    Subsegmento,
)
from programas.services import proceso_masivo
from programas.services.siis_envio import guardar_en_tabla_intermedia, sincronizar_tabla_intermedia
from programas.tests.test_proceso_masivo import crear_tabla_aprobados_materias
from programas.tests.test_siis_enviar_exclusion import _alta_ok, _BaseExclusionTest, _catalogos_falsos

LIBRE = 27999888


@override_settings(SIIS_API_CLIENT_ID="id-de-prueba", SIIS_API_CLIENT_SECRET="secreto-de-prueba")
class _BaseReglasTest(_BaseExclusionTest):
    """``self.formulario`` es el que se frena; ``self.libre`` está en otro programa."""

    def setUp(self):
        super().setUp()
        self.libre = self._caso_en_otro_programa(str(LIBRE))
        self.api = patch("programas.services.siis_envio.cargar_beneficiario", side_effect=_alta_ok).start()
        for modulo in ("enviar_casos_siis", "reenviar_siis_pendientes", "procesar_casos_siis"):
            patch(f"programas.management.commands.{modulo}.Catalogos", _catalogos_falsos).start()
        self.addCleanup(patch.stopall)

    def _caso_en_otro_programa(self, dni):
        programa = ProgramaSiis.objects.create(
            nombre="Otro",
            siis_programa_id=80,
            siis_programa_datos={"id": 80, "nombre": "Otro", "jurisdiccion_id": 28},
            siis_funcion_id=4,
            siis_funcion_nombre="Nivel Operativo",
        )
        segmento = Segmento.objects.create(nombre="Otro seg", cupo_maximo=10, programa=programa)
        convocatoria = Convocatoria.objects.create(
            nombre="Otra conv", segmento=segmento, fecha_inicio=date(2026, 1, 1), fecha_fin=date(2026, 12, 31)
        )
        relevamiento = Relevamiento.objects.create(
            convocatoria=convocatoria, territorial=self.user, fecha_asignada=date(2026, 6, 1), zona="B"
        )
        ciudadano = Ciudadano.objects.create(
            dni=dni, nombre="Ana", apellido="Gomez", fecha_nacimiento=date(1994, 3, 2), genero="F"
        )
        return Formulario.objects.create(
            relevamiento=relevamiento,
            ciudadano=ciudadano,
            celular="3624123457",
            email_contacto="ana@email.com",
            estado=Formulario.Estado.APROBADO,
            validado_renaper=True,
            data=self.formulario.data,
        )

    def habilitar_materias(self, *dnis):
        crear_tabla_aprobados_materias(*dnis)

    def pausar(self, modelo=Convocatoria, objeto=None):
        modelo.objects.filter(pk=(objeto or self.convocatoria).pk).update(pausado=True)

    def dar_error_tecnico(self):
        for caso in (self.formulario, self.libre):
            EnvioSIIS.objects.create(
                formulario=caso, estado=EnvioSIIS.Estado.ERROR, codigo_error="ERROR_TECNICO", documento="1"
            )

    def guardar_los_dos(self):
        for caso in (self.formulario, self.libre):
            alta, envio = guardar_en_tabla_intermedia(caso, self.user, catalogos=self.cat)
            self.assertIsNotNone(alta, envio)

    def correr(self, comando, *args):
        salida = StringIO()
        call_command(comando, *args, stdout=salida, stderr=salida)
        return salida.getvalue()

    def drenar(self, *args):
        return self.correr("procesar_casos_siis", "--solo-enviar", "--si", *args)

    def dnis_mandados(self):
        return [llamada.args[0]["dni"] for llamada in self.api.call_args_list]


class PausaTests(_BaseReglasTest):
    def setUp(self):
        super().setUp()
        self.habilitar_materias(self.ciudadano.dni, str(LIBRE))

    def test_enviar_casos_siis(self):
        self.pausar()

        salida = self.correr("enviar_casos_siis", "--aplicar")

        self.assertEqual(self.dnis_mandados(), [LIBRE])
        self.assertIn("1 caso(s) quedan afuera: están pausados", salida)

    def test_enviar_casos_siis_ningun_flag_levanta_la_pausa(self):
        self.pausar()

        self.correr(
            "enviar_casos_siis",
            "--sin-filtro-materias",
            "--reintentar-rechazados",
            "--estados",
            "APROBADO,ENVIADO",
            "--si-entiendo",
            "--aplicar",
        )

        self.assertEqual(self.dnis_mandados(), [LIBRE])

    def test_reenviar_siis_pendientes(self):
        self.dar_error_tecnico()
        self.pausar()

        salida = self.correr("reenviar_siis_pendientes", "--aplicar")

        self.assertEqual(self.dnis_mandados(), [LIBRE])
        self.assertIn("1 caso(s) quedan afuera: están pausados", salida)

    def test_vaciado_de_la_tabla_intermedia(self):
        self.guardar_los_dos()
        self.pausar()

        cuenta = sincronizar_tabla_intermedia(self.user)

        self.assertEqual(self.dnis_mandados(), [LIBRE])
        self.assertEqual(cuenta["altas"], 1)
        self.assertFalse(AltaIntermediaSIIS.objects.get(formulario=self.formulario).sincronizado)
        self.assertFalse(self.formulario.envios_sis.exists())

    def test_cada_nivel_de_la_cadena_frena_las_tres_vias(self):
        subsegmento = Subsegmento.objects.create(segmento=self.segmento, nombre="Sub", cupo_maximo=5)
        Convocatoria.objects.filter(pk=self.convocatoria.pk).update(subsegmento=subsegmento)
        self.guardar_los_dos()
        niveles = (
            (Relevamiento, self.relevamiento),
            (Convocatoria, self.convocatoria),
            (Subsegmento, subsegmento),
            (Segmento, self.segmento),
            (ProgramaSiis, self.programa),
        )
        for modelo, objeto in niveles:
            with self.subTest(nivel=modelo.__name__):
                self.pausar(modelo, objeto)
                casos, afuera = proceso_masivo.con_las_reglas_del_masivo(Formulario.objects.all())
                altas, retenidas = proceso_masivo.altas_guardadas()
                self.assertEqual([caso.pk for caso in casos], [self.libre.pk])
                self.assertEqual(afuera["pausados"], 1)
                self.assertEqual([alta.formulario_id for alta in altas], [self.libre.pk])
                self.assertEqual(retenidas["pausadas"], 1)
                modelo.objects.filter(pk=objeto.pk).update(pausado=False)

    def test_un_programa_inactivo_en_siis_tambien_frena(self):
        self.guardar_los_dos()
        ProgramaSiis.objects.filter(pk=self.programa.pk).update(
            siis_programa_estado=ProgramaSiis.ESTADOS_SIIS_BLOQUEANTES[0]
        )

        sincronizar_tabla_intermedia(self.user)

        self.assertEqual(self.dnis_mandados(), [LIBRE])

    def test_al_reanudar_sale_solo(self):
        self.guardar_los_dos()
        self.pausar()
        sincronizar_tabla_intermedia(self.user)
        Convocatoria.objects.update(pausado=False)

        cuenta = sincronizar_tabla_intermedia(self.user)

        self.assertEqual(cuenta["altas"], 1)
        self.assertEqual(self.dnis_mandados(), [LIBRE, int(self.ciudadano.dni)])


class MateriasTests(_BaseReglasTest):
    def setUp(self):
        super().setUp()
        self.habilitar_materias(str(LIBRE))

    def test_enviar_casos_siis(self):
        salida = self.correr("enviar_casos_siis", "--aplicar")

        self.assertEqual(self.dnis_mandados(), [LIBRE])
        self.assertIn("1 caso(s) quedan afuera: su DNI no figura en aprobados_materias", salida)

    def test_reenviar_siis_pendientes(self):
        self.dar_error_tecnico()

        salida = self.correr("reenviar_siis_pendientes", "--aplicar")

        self.assertEqual(self.dnis_mandados(), [LIBRE])
        self.assertIn("1 caso(s) quedan afuera: su DNI no figura en aprobados_materias", salida)

    def test_reenviar_con_el_flag_reintenta_a_todos(self):
        self.dar_error_tecnico()

        salida = self.correr("reenviar_siis_pendientes", "--sin-filtro-materias", "--aplicar")

        self.assertCountEqual(self.dnis_mandados(), [int(self.ciudadano.dni), LIBRE])
        self.assertIn("SIN filtro por aprobados_materias", salida)

    def test_vaciado_de_la_tabla_intermedia(self):
        self.guardar_los_dos()

        cuenta = sincronizar_tabla_intermedia(self.user)

        self.assertEqual(self.dnis_mandados(), [LIBRE])
        self.assertEqual(cuenta["altas"], 1)
        self.assertFalse(AltaIntermediaSIIS.objects.get(formulario=self.formulario).sincronizado)

    def test_procesar_pasa_el_flag_al_vaciado(self):
        self.guardar_los_dos()

        self.drenar("--sin-filtro-materias", "--aplicar")

        self.assertCountEqual(self.dnis_mandados(), [int(self.ciudadano.dni), LIBRE])

    def test_un_dni_de_siete_digitos_con_cero_en_la_planilla_sale(self):
        self.guardar_los_dos()
        AltaIntermediaSIIS.objects.filter(formulario=self.formulario).update(dni=7654321)
        with connection.cursor() as cur:
            cur.execute("INSERT INTO aprobados_materias (dni) VALUES ('07654321')")

        altas, retenidas = proceso_masivo.altas_guardadas()

        self.assertEqual(altas.count(), 2)
        self.assertEqual(retenidas["sin_materias"], 0)


class SinLaTablaDeMateriasTests(_BaseReglasTest):
    """Falta la tabla que decide quién va: no se manda a nadie."""

    def test_reenviar_corta(self):
        self.dar_error_tecnico()

        with self.assertRaises(CommandError) as ctx:
            self.correr("reenviar_siis_pendientes", "--aplicar")

        self.assertIn("aprobados_materias", str(ctx.exception))
        self.api.assert_not_called()

    def test_el_vaciado_corta(self):
        self.guardar_los_dos()

        with self.assertRaises(proceso_masivo.TablaAprobadosMateriasFaltante):
            sincronizar_tabla_intermedia(self.user)

        self.api.assert_not_called()


class DrenajeConRetenidasTests(_BaseReglasTest):
    """Una fila retenida no frena la corrida ni le gasta el lote a las demás."""

    def setUp(self):
        super().setUp()
        self.habilitar_materias(self.ciudadano.dni, str(LIBRE))
        # La retenida va primera por pk: con el corte fila por fila gastaría el lote de 1.
        self.guardar_los_dos()
        self.pausar()

    def test_no_gasta_el_lote_ni_frena(self):
        salida = self.drenar("--total", "1", "--lote", "1", "--aplicar")

        self.assertEqual(self.dnis_mandados(), [LIBRE])
        self.assertNotIn("FRENO", salida)
        self.assertIn("1 alta(s) siguen guardadas y no se mandan: están pausadas", salida)

    def test_no_se_cuenta_en_la_pregunta_ni_en_el_ensayo(self):
        self.assertIn("1 alta(s) guardada(s) en la tabla intermedia", self.drenar("--aplicar"))
        AltaIntermediaSIIS.objects.filter(formulario=self.libre).update(sincronizado=False)

        self.assertIn("Tabla intermedia: 1 alta(s) guardada(s) sin informar", self.drenar())

    def test_un_programa_que_dejo_de_validar_con_siis_no_sale(self):
        Convocatoria.objects.update(pausado=False)
        ProgramaSiis.objects.filter(pk=self.programa.pk).update(siis_programa_id=None)

        salida = self.drenar("--aplicar")

        self.assertEqual(self.dnis_mandados(), [LIBRE])
        self.assertIn("su programa no valida con SIIS", salida)
