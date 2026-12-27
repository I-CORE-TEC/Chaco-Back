"""Apariencia del link público de Becas (análisis 011): qué se ve en cada link y qué cambia cada acción."""

import importlib
from unittest.mock import patch
from uuid import uuid4

from django.apps import apps
from django.core.cache import cache
from django.db import IntegrityError, transaction

from programas.models import AparienciaLinkPublico, Relevamiento
from programas.selectors.apariencia import (
    APARIENCIA_DATANACH,
    VALORES_DATANACH,
    apariencia_con_archivos_publicos,
    apariencia_efectiva,
    apariencias_elegibles,
    contar_links,
    links_abiertos,
    valores_efectivos,
)
from programas.services import apariencia as servicio
from programas.tests.base_apariencia import AparienciaTestCase, png


class QueSeVeTests(AparienciaTestCase):
    def _nombre(self, link):
        return apariencia_efectiva(Relevamiento.objects.get(pk=link.pk)).nombre

    def test_la_elegida_gana_a_la_predeterminada_y_esta_a_datanach(self):
        self.assertIs(apariencia_efectiva(self.link), APARIENCIA_DATANACH)
        verde, azul = self.crear_apariencia("Verde"), self.crear_apariencia("Azul")
        with self.captureOnCommitCallbacks(execute=True):
            servicio.marcar_predeterminada(verde, usuario=self.admin)
        self.assertEqual(self._nombre(self.link), "Verde")
        servicio.asignar(self.link, azul)
        self.assertEqual(self._nombre(self.link), "Azul")
        self.assertEqual(self._nombre(self.otro_link), "DATAÑACH")

    def test_elegir_datanach_gana_a_la_predeterminada(self):
        self.crear_apariencia("Verde", es_predeterminada=True)
        servicio.asignar(self.link, self.sistema)
        self.assertEqual(self._nombre(self.link), "DATAÑACH")

    def test_un_link_historico_sin_programa_se_ve_con_datanach(self):
        segmento = self.link.convocatoria.segmento
        segmento.programa = None
        segmento.save(update_fields=["programa"])
        self.assertEqual(self._nombre(self.link), "DATAÑACH")

    def test_lo_vacio_se_hereda_y_el_contacto_va_entero(self):
        propia = valores_efectivos(self.crear_apariencia(titulo="Ñachec", contacto_email="n@example.com"))
        self.assertEqual(propia.titulo, "Ñachec")
        self.assertEqual(propia.bajada, VALORES_DATANACH["bajada"])
        self.assertEqual((propia.contacto_email, propia.contacto_whatsapp), ("n@example.com", ""))
        sin_contacto = valores_efectivos(self.crear_apariencia("Otra"))
        self.assertEqual(sin_contacto.contacto_email, VALORES_DATANACH["contacto_email"])
        self.assertEqual(sin_contacto.contacto_whatsapp, VALORES_DATANACH["contacto_whatsapp"])

    def test_un_color_que_no_es_color_no_llega_a_la_pagina(self):
        """Aunque entre por el admin o por SQL: termina dentro de un ``style``."""
        rota = self.crear_apariencia(color_principal="red;}", color_secundario="x", color_pie="#12")
        efectiva = valores_efectivos(rota)
        self.assertEqual(efectiva.color_principal, VALORES_DATANACH["color_principal"])
        self.assertEqual(efectiva.color_pie, VALORES_DATANACH["color_pie"])
        self.assertEqual(efectiva.segundo_color, efectiva.color_principal)
        self.assertEqual(rota.paleta, [])

    def test_guardar_la_predeterminada_se_ve_enseguida(self):
        verde = self.crear_apariencia(es_predeterminada=True)
        self.assertEqual(apariencia_efectiva(self.link).titulo, "Título de Verde")
        with self.captureOnCommitCallbacks(execute=True):
            servicio.archivar(verde, usuario=self.admin)
        self.assertEqual(self._nombre(self.link), "DATAÑACH")

    def test_sin_cache_guardar_no_falla(self):
        verde = self.crear_apariencia()
        with patch.object(cache, "delete", side_effect=ConnectionError), self.assertLogs("django.test", "ERROR"):
            with self.captureOnCommitCallbacks(execute=True):
                servicio.marcar_predeterminada(verde, usuario=self.admin)
        verde.refresh_from_db()
        self.assertTrue(verde.es_predeterminada)


class AccionesTests(AparienciaTestCase):
    def test_hay_una_sola_predeterminada_por_programa(self):
        verde, azul = self.crear_apariencia("Verde"), self.crear_apariencia("Azul")
        ajena = self.crear_apariencia("Ajena", programa=self.otro_programa, es_predeterminada=True)
        for apariencia in (verde, azul):
            servicio.marcar_predeterminada(apariencia, usuario=self.admin)
        self.assertCountEqual(AparienciaLinkPublico.objects.filter(es_predeterminada=True), [azul, ajena])

    def test_archivar_conserva_los_links_que_la_eligieron_y_deja_de_ofrecerse(self):
        verde = self.crear_apariencia(es_predeterminada=True)
        servicio.asignar(self.link, verde)
        servicio.archivar(verde, usuario=self.admin)
        verde.refresh_from_db()
        self.link.refresh_from_db()
        self.assertTrue(verde.archivada)
        self.assertFalse(verde.es_predeterminada)
        self.assertEqual(apariencia_efectiva(self.link).nombre, "Verde")
        self.assertNotIn(verde, apariencias_elegibles([self.programa.pk]))
        self.assertIn(verde, apariencias_elegibles([self.programa.pk], actual_id=verde.pk))
        with self.assertRaises(servicio.AparienciaError):
            servicio.marcar_predeterminada(verde, usuario=self.admin)
        servicio.reactivar(verde, usuario=self.admin)
        self.assertIn(verde, apariencias_elegibles([self.programa.pk]))

    def test_la_del_sistema_no_se_toca(self):
        for accion in (servicio.archivar, servicio.reactivar, servicio.marcar_predeterminada):
            with self.subTest(accion=accion.__name__), self.assertRaises(servicio.AparienciaError):
                accion(self.sistema, usuario=self.admin)

    def test_duplicar_copia_los_archivos_y_no_los_comparte(self):
        original = self.crear_apariencia(logo=png(), es_predeterminada=True)
        copia = servicio.duplicar(original, programa=self.programa, usuario=self.admin)
        otra = servicio.duplicar(original, programa=self.programa, usuario=self.admin)
        self.assertEqual([copia.nombre, otra.nombre], ["Verde (copia)", "Verde (copia 2)"])
        self.assertFalse(copia.es_predeterminada)
        self.assertNotEqual(copia.clave_publica, original.clave_publica)
        self.assertNotEqual(copia.logo.name, original.logo.name)
        original.logo.storage.delete(original.logo.name)
        self.assertTrue(copia.logo.read())

    def test_duplicar_una_sin_archivo_en_disco_no_falla(self):
        original = self.crear_apariencia(logo=png())
        original.logo.storage.delete(original.logo.name)
        self.assertFalse(servicio.duplicar(original, programa=self.programa, usuario=self.admin).logo)

    def test_duplicar_un_nombre_al_limite_entra_en_la_columna(self):
        original = self.crear_apariencia("x" * 80)
        copia = servicio.duplicar(original, programa=self.programa, usuario=self.admin)
        self.assertEqual(len(copia.nombre), 80)

    def test_asignar_solo_acepta_las_del_programa_del_link(self):
        ajena = self.crear_apariencia("Ajena", programa=self.otro_programa)
        archivada = self.crear_apariencia("Vieja", estado=AparienciaLinkPublico.Estado.ARCHIVADA)
        for apariencia in (ajena, archivada):
            with self.subTest(apariencia=apariencia.nombre), self.assertRaises(servicio.AparienciaError):
                servicio.asignar(self.link, apariencia)
        _, campo = self.crear_link("Ñachec", tipo=Relevamiento.Tipo.TERRITORIAL, territorial=self.admin)
        with self.assertRaises(servicio.AparienciaError):
            servicio.asignar(campo, self.sistema)

    def test_el_nombre_no_se_repite_en_el_programa(self):
        self.crear_apariencia("Verde")
        self.crear_apariencia("Verde", programa=self.otro_programa)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.crear_apariencia("Verde")


class LinksQueLaUsanTests(AparienciaTestCase):
    def setUp(self):
        super().setUp()
        self.verde = self.crear_apariencia(es_predeterminada=True)
        self.azul = self.crear_apariencia("Azul")
        _, self.elegido = self.crear_link("Ñachec", apariencia=self.azul)
        _, self.cerrado = self.crear_link("Ñachec", estado=Relevamiento.Estado.FINALIZADO)

    def test_la_predeterminada_suma_los_que_no_eligieron(self):
        self.assertCountEqual(links_abiertos(self.verde), [self.link])
        self.assertCountEqual(links_abiertos(self.azul), [self.elegido])
        with self.assertNumQueries(2):
            verde, azul = contar_links([self.verde, self.azul])
        self.assertEqual((verde.links_en_curso, verde.links_cerrados), (1, 1))
        self.assertEqual((azul.links_en_curso, azul.links_cerrados), (1, 0))

    def test_los_archivos_se_publican_mientras_este_activa_o_en_uso(self):
        self.assertEqual(apariencia_con_archivos_publicos(self.azul.clave_publica), self.azul)
        servicio.archivar(self.azul, usuario=self.admin)
        self.assertEqual(apariencia_con_archivos_publicos(self.azul.clave_publica), self.azul)
        servicio.asignar(self.elegido, None)
        self.assertIsNone(apariencia_con_archivos_publicos(self.azul.clave_publica))
        self.assertIsNone(apariencia_con_archivos_publicos(uuid4()))


class MigracionTests(AparienciaTestCase):
    def test_la_fila_de_datanach_es_la_del_codigo_y_se_crea_una_vez(self):
        """El código manda; la fila es para listarla y elegirla. Si se separan, la vista previa mentiría."""
        migracion = importlib.import_module("programas.migrations.0153_apariencia_datanach")
        AparienciaLinkPublico.objects.filter(es_sistema=True).delete()
        migracion.crear(apps, None)
        migracion.crear(apps, None)
        fila = AparienciaLinkPublico.objects.get(es_sistema=True)
        self.assertEqual({campo: getattr(fila, campo) for campo in VALORES_DATANACH}, VALORES_DATANACH)
        self.assertEqual(fila.nombre, APARIENCIA_DATANACH.nombre)
        self.assertIsNone(fila.programa)

    def test_la_reversa_suelta_los_links_que_la_eligieron(self):
        migracion = importlib.import_module("programas.migrations.0153_apariencia_datanach")
        propia = self.crear_apariencia()
        servicio.asignar(self.link, self.sistema)
        servicio.asignar(self.otro_link, None)
        migracion.borrar(apps, None)
        self.link.refresh_from_db()
        self.assertIsNone(self.link.apariencia)
        self.assertCountEqual(AparienciaLinkPublico.objects.all(), [propia])
