"""La apariencia en las pantallas del link y en el correo: la propia en todas, y sin propia, lo de siempre."""

import re
from unittest.mock import patch
from uuid import uuid4

from django.core import mail
from django.test import Client
from django.urls import reverse

from core.colores import CONTRASTE_MINIMO, contraste_con_blanco
from programas.models import AparienciaLinkPublico, Formulario
from programas.services import apariencia as servicio
from programas.services.inscripcion_publica import enviar_confirmacion_inscripcion
from programas.tests.base_apariencia import AparienciaTestCase, png


class PantallasDelLinkTests(AparienciaTestCase):
    def setUp(self):
        super().setUp()
        self.verde = self.crear_apariencia(
            texto_no_disponible="Cerramos la inscripción.", contacto_email="nachec@example.com", logo=png()
        )
        servicio.asignar(self.link, self.verde)

    def _paso1(self, link):
        return reverse("portal:inscripcion_paso1", args=[link.token_publico])

    def test_el_paso_1_muestra_la_propia(self):
        resp = self.client.get(self._paso1(self.link))
        self.assertContains(resp, "Título de Verde")
        self.assertContains(resp, "--di-color-1: #1e6e46")
        self.assertContains(resp, "nachec@example.com")
        self.assertContains(resp, f"/portal/inscripcion/apariencia/{self.verde.clave_publica}/logo/")
        self.assertNotContains(resp, "data-vista-imagen")

    def test_sin_propia_muestra_lo_de_siempre(self):
        resp = self.client.get(self._paso1(self.otro_link))
        self.assertContains(resp, "Preinscripción alumnos del último año")
        self.assertContains(resp, "--di-color-1: #5059bc; --di-color-2: #f98dff; --di-color-pie: #252f40")
        self.assertContains(resp, "mini-logo")

    def test_la_imagen_de_fondo_reemplaza_el_degrade_y_el_texto_se_lee(self):
        sin_imagen = self.client.get(self._paso1(self.link))
        self.assertNotContains(sin_imagen, '<div class="di-panel-fondo"')
        con_imagen = self.crear_apariencia(nombre="Con foto", imagen_fondo=png())
        servicio.asignar(self.link, con_imagen)
        resp = self.client.get(self._paso1(self.link))
        self.assertContains(resp, 'class="di-panel-head di-panel-head--fondo"')
        self.assertContains(resp, f"/portal/inscripcion/apariencia/{con_imagen.clave_publica}/fondo/")
        # El velo es negro: el peor caso es una foto blanca.
        velo = re.search(r"\.di-panel-fondo::after \{[^}]*background: rgb\(0 0 0 / (\.\d+)\)", resp.content.decode())
        gris = round(255 * (1 - float(velo[1])))
        self.assertGreaterEqual(contraste_con_blanco(f"#{gris:02x}{gris:02x}{gris:02x}"), CONTRASTE_MINIMO)

    def test_no_disponible_y_demasiados_intentos_tambien_la_llevan(self):
        with patch("portal.views.inscripcion.paso1_excedido", return_value=True):
            resp = self.client.post(self._paso1(self.link), {"dni": "30123456", "sexo": "F", "captcha": "1"})
        self.assertContains(resp, "Título de Verde")
        self.link.pausado = True
        self.link.save(update_fields=["pausado"])
        resp = self.client.get(self._paso1(self.link))
        self.assertContains(resp, "Título de Verde", status_code=resp.status_code)
        self.assertContains(resp, "Cerramos la inscripción.", status_code=resp.status_code)

    def test_la_pagina_vencida_conserva_la_del_link(self):
        cliente = Client(enforce_csrf_checks=True)
        resp = cliente.post(self._paso1(self.link), {"dni": "1"})
        self.assertContains(resp, "--di-color-1: #1e6e46", status_code=403)
        inventado = reverse("portal:inscripcion_paso1", args=[uuid4()])
        self.assertContains(cliente.post(inventado, {}), "--di-color-1: #5059bc", status_code=403)

    def test_el_link_no_suma_consultas_por_la_apariencia_elegida(self):
        self.client.get(self._paso1(self.link))
        with self.assertNumQueries(self._consultas(self.otro_link)):
            self.client.get(self._paso1(self.link))

    def _consultas(self, link):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.client.get(self._paso1(link))
        with CaptureQueriesContext(connection) as capturadas:
            self.client.get(self._paso1(link))
        return len(capturadas)


class ArchivoPublicoTests(AparienciaTestCase):
    def setUp(self):
        super().setUp()
        self.verde = self.crear_apariencia(logo=png())

    def _pedir(self, pieza="logo", clave=None, metodo="get"):
        url = reverse("portal:apariencia_archivo", args=[clave or self.verde.clave_publica, pieza])
        return getattr(self.client, metodo)(url)

    def test_entrega_la_imagen_sin_sesion(self):
        resp = self._pedir()
        self.assertEqual((resp.status_code, resp["Content-Type"]), (200, "image/png"))
        self.assertEqual(resp["X-Content-Type-Options"], "nosniff")
        self.assertIn("public", resp["Cache-Control"])
        self.assertNotIn("Set-Cookie", resp)
        self.assertTrue(b"".join(resp.streaming_content).startswith(b"\x89PNG"))
        self.assertEqual(self._pedir(metodo="head").status_code, 200)
        self.assertEqual(self._pedir(metodo="post").status_code, 405)

    def test_404_si_no_hay_nada_publico_que_mostrar(self):
        for pieza, clave in (("logo2", None), ("nombre", None), ("clave_publica", None), ("logo", uuid4())):
            with self.subTest(pieza=pieza):
                self.assertEqual(self._pedir(pieza, clave).status_code, 404)
        servicio.archivar(self.verde, usuario=self.admin)
        self.assertEqual(self._pedir().status_code, 404)

    def test_un_archivo_que_no_es_imagen_no_se_sirve(self):
        AparienciaLinkPublico.objects.filter(pk=self.verde.pk).update(logo="becas/apariencias/x/pagina.html")
        self.assertEqual(self._pedir().status_code, 404)


class CorreoTests(AparienciaTestCase):
    def _html(self, link):
        link.confirmar_por_email = True
        link.save(update_fields=["confirmar_por_email"])
        formulario = Formulario.objects.create(
            relevamiento=link, celular="1", email_contacto="p@example.com", datos_identificacion={"dni": "30123456"}
        )
        self.assertTrue(enviar_confirmacion_inscripcion(formulario, domain="datanach.example"))
        return mail.outbox[-1].alternatives[0][0], mail.outbox[-1].body

    def test_la_propia_cambia_colores_logo_y_contacto(self):
        verde = self.crear_apariencia(logo=png(), marca_nombre="ÑACHEC", contacto_email="nachec@example.com")
        servicio.asignar(self.link, verde)
        html, texto = self._html(self.link)
        self.assertIn("#1e6e46", html)
        self.assertIn(f"https://datanach.example/portal/inscripcion/apariencia/{verde.clave_publica}/logo/", html)
        self.assertIn("ÑACHEC", html)
        self.assertIn("nachec@example.com", html)
        self.assertNotIn("#5059bc", html)
        self.assertIn("nachec@example.com", texto)

    def test_sin_propia_es_el_de_siempre(self):
        html, _ = self._html(self.otro_link)
        self.assertIn("#5059bc", html)
        self.assertIn("https://datanach.example/static/", html)
        self.assertNotIn("/portal/inscripcion/apariencia/", html)
