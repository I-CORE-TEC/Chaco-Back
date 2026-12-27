"""Las transiciones de un relevamiento son las mismas desde la app y desde la web (Cambio 690)."""

from datetime import timedelta
from unittest.mock import patch

from django.urls import reverse
from django.utils import timezone

from programas.models import Convocatoria, Relevamiento
from programas.services import estados_relevamiento
from programas.tests.test_becas_api import _BaseApiTest

Estado = Relevamiento.Estado


class EstadosRelevamientoTests(_BaseApiTest):
    def setUp(self):
        super().setUp()
        Convocatoria.objects.filter(pk=self.rel.convocatoria_id).update(
            fecha_fin=timezone.localdate() + timedelta(days=60)
        )

    def _poner(self, **campos):
        Relevamiento.objects.filter(pk=self.rel.pk).update(**campos)
        self.rel.refresh_from_db()

    def test_no_pisa_un_cambio_de_estado_hecho_por_otro(self):
        self._poner(estado=Estado.EN_CURSO)
        leido = Relevamiento.objects.get(pk=self.rel.pk)
        self._poner(estado=Estado.TERMINADO)  # otro usuario, después de la lectura

        self.assertFalse(estados_relevamiento.finalizar(leido, desde=(Estado.EN_CURSO,)))

        self.rel.refresh_from_db()
        self.assertEqual(self.rel.estado, Estado.TERMINADO)
        self.assertIsNone(self.rel.fecha_finalizado)

    def test_si_otro_llego_primero_la_app_recibe_ok_por_lo_que_ya_esta_hecho(self):
        """Un 400 acá la app lo guarda como falla permanente (G1-04)."""
        self.autenticar(self.terri)
        for accion, leido, en_la_base in (
            ("iniciar", Estado.ASIGNADO, Estado.EN_CURSO),
            ("finalizar", Estado.EN_CURSO, Estado.FINALIZADO),
            ("finalizar", Estado.EN_CURSO, Estado.EN_REVISION),
        ):
            with self.subTest(accion=accion, en_la_base=en_la_base):
                self._poner(estado=leido)
                mover = estados_relevamiento._mover

                def con_carrera(*args, **kwargs):
                    Relevamiento.objects.filter(pk=self.rel.pk).update(
                        estado=en_la_base, fecha_finalizado=timezone.now()
                    )
                    return mover(*args, **kwargs)

                with patch.object(estados_relevamiento, "_mover", con_carrera):
                    resp = self.client.post(reverse(f"becas_api:relevamiento-{accion}", args=[self.rel.pk]))

                self.assertEqual(resp.status_code, 200, resp.content)
                self.assertEqual(resp.json()["estado"], en_la_base)

    def test_volver_a_campo_limpia_las_dos_marcas_de_cierre(self):
        ahora = timezone.now()
        self._poner(estado=Estado.FINALIZADO, fecha_finalizado=ahora, cerrado_automaticamente_en=ahora)

        self.assertTrue(estados_relevamiento.volver_a_campo(self.rel, desde=(Estado.FINALIZADO,)))

        for relevamiento in (self.rel, Relevamiento.objects.get(pk=self.rel.pk)):
            self.assertEqual(relevamiento.estado, Estado.EN_CURSO)
            self.assertIsNone(relevamiento.fecha_finalizado)
            self.assertIsNone(relevamiento.cerrado_automaticamente_en)

    def test_la_app_no_reabre_si_la_convocatoria_vencio_o_esta_cerrada(self):
        """Como la web desde el Cambio 54: el cierre nocturno desharía la reapertura."""
        self.autenticar(self.terri)
        url = reverse("becas_api:relevamiento-reabrir", args=[self.rel.pk])
        ayer = timezone.localdate() - timedelta(days=1)
        for caso in ({"fecha_fin": ayer}, {"fecha_fin": timezone.localdate(), "activo": False}):
            with self.subTest(caso=caso):
                Convocatoria.objects.filter(pk=self.rel.convocatoria_id).update(**caso)
                self._poner(estado=Estado.FINALIZADO)

                resp = self.client.post(url)

                self.assertEqual(resp.status_code, 400)
                self.assertEqual(resp.json()["code"], "FUERA_DE_PERIODO")
                self.assertEqual(resp.json()["detail"], "Solo se puede relevar dentro del período asignado.")
                self.rel.refresh_from_db()
                self.assertEqual(self.rel.estado, Estado.FINALIZADO)
