"""Pantallas de la apariencia del link público: quién entra, qué valida el editor y qué dibuja la vista previa."""

import re
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from core.tests.test_media_protegida import usuario_con
from programas.forms import RelevamientoForm
from programas.forms_apariencia import AparienciaForm
from programas.models import AparienciaLinkPublico, Convocatoria, Programa, Relevamiento
from programas.selectors.apariencia import VALORES_DATANACH
from programas.services import apariencia as servicio
from programas.tests.base_apariencia import AparienciaTestCase, png

GESTIONAR = "becas.apariencia.gestionar"


class PantallaTestCase(AparienciaTestCase):
    def setUp(self):
        super().setUp()
        self.verde = self.crear_apariencia()
        self.client.force_login(self.admin)

    def datos(self, **extra):
        return {
            "programa": self.programa.pk,
            "nombre": "Nueva",
            "color_principal": "#1E6E46",
            "color_secundario": "",
            "color_pie": "#0f3322",
            "titulo": "Inscribite",
            **extra,
        }

    def url(self, nombre, *args):
        return reverse(f"becas:{nombre}", args=args)


class PermisosTests(PantallaTestCase):
    def _rutas(self):
        pk = self.verde.pk
        return [
            ("get", self.url("apariencias")),
            ("get", self.url("apariencia_crear")),
            ("get", self.url("apariencia_detalle", pk)),
            ("get", self.url("apariencia_editar", pk)),
            ("get", self.url("apariencia_vista_previa", pk)),
            ("post", self.url("apariencia_vista_previa_nueva")),
            ("post", self.url("apariencia_vista_previa_edicion", pk)),
            ("post", self.url("apariencia_duplicar", pk)),
            ("post", self.url("apariencia_archivar", pk)),
            ("post", self.url("apariencia_reactivar", pk)),
            ("post", self.url("apariencia_predeterminada", pk)),
        ]

    def _codigos(self, usuario):
        self.client.force_login(usuario)
        return {ruta: getattr(self.client, metodo)(ruta).status_code for metodo, ruta in self._rutas()}

    def test_sin_la_capacidad_no_entra_a_ninguna(self):
        usuario = usuario_con("becas.relevamiento.ver", "becas.segmento.ver", programa=self._becas())
        self.assertTrue(all(codigo in (302, 403) for codigo in self._codigos(usuario).values()))
        self.assertEqual(AparienciaLinkPublico.objects.count(), 2)

    def test_la_capacidad_de_otro_programa_no_alcanza(self):
        dispositivos, _ = Programa.objects.get_or_create(codigo="DISPOSITIVOS", defaults={"nombre": "Dispositivos"})
        self.assertEqual(set(self._codigos(usuario_con(GESTIONAR, programa=dispositivos)).values()), {403})

    def test_con_la_capacidad_pero_sin_ver_ese_programa_es_404(self):
        usuario = usuario_con(GESTIONAR, programa=self._becas())
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(self.url("apariencias")).status_code, 200)
        self.assertEqual(self.client.get(self.url("apariencia_editar", self.verde.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url("apariencia_archivar", self.verde.pk)).status_code, 404)

    def test_el_admin_de_becas_la_recibe_del_seed_y_los_demas_roles_no(self):
        call_command("seed_becas", verbosity=0)
        from django.contrib.auth.models import Group

        con_permiso = Group.objects.filter(
            permissions__codename="becas_apariencia_gestionar", meta__programa__codigo="BECAS"
        )
        self.assertEqual([g.name for g in con_permiso], ["Becas — Administrador"])

    def test_el_menu_la_muestra_solo_a_quien_puede(self):
        ruta = self.url("apariencias")
        self.assertContains(self.client.get(self.url("relevamientos")), ruta)
        self.client.force_login(usuario_con("becas.relevamiento.ver", programa=self._becas()))
        self.assertNotContains(self.client.get(self.url("relevamientos")), ruta)

    def _becas(self):
        return Programa.objects.get(codigo="BECAS")


class ListadoTests(PantallaTestCase):
    def test_filtra_y_cuenta_los_links(self):
        servicio.asignar(self.link, self.verde)
        servicio.archivar(self.crear_apariencia("Vieja"), usuario=self.admin)
        resp = self.client.get(self.url("apariencias"))
        self.assertContains(resp, "1 abierto")
        self.assertNotContains(resp, "Vieja")
        self.assertContains(self.client.get(self.url("apariencias"), {"estado": "ARCHIVADA"}), "Vieja")
        filtrada = self.client.get(self.url("apariencias"), {"estado": "", "programa": self.otro_programa.pk})
        self.assertNotContains(filtrada, "Verde")

    def test_la_del_sistema_no_ofrece_editar_ni_archivar(self):
        html = self.client.get(self.url("apariencias")).content.decode()
        self.assertNotIn(self.url("apariencia_editar", self.sistema.pk), html)
        self.assertNotIn(self.url("apariencia_archivar", self.sistema.pk), html)
        self.assertEqual(self.client.get(self.url("apariencia_editar", self.sistema.pk)).status_code, 302)
        self.client.post(self.url("apariencia_archivar", self.sistema.pk))
        self.sistema.refresh_from_db()
        self.assertFalse(self.sistema.archivada)

    def test_no_consulta_por_fila(self):
        def consultas():
            from django.db import connection
            from django.test.utils import CaptureQueriesContext

            with CaptureQueriesContext(
                connection,
            ) as capturadas:
                self.client.get(self.url("apariencias"))
            return len(capturadas)

        consultas()
        una = consultas()
        for numero in range(6):
            self.crear_apariencia(f"Otra {numero}", modificado_por=self.admin)
        self.assertLessEqual(consultas(), una + 1)


class EditorTests(PantallaTestCase):
    def _form(self, resp):
        """El del editor: la vista previa dibuja además el del paso 1 del link."""
        formularios = [contexto["form"] for contexto in resp.context if "form" in contexto]
        return next(form for form in formularios if isinstance(form, AparienciaForm))

    def _errores(self, **datos):
        resp = self.client.post(self.url("apariencia_crear"), self.datos(**datos))
        self.assertEqual(resp.status_code, 200)
        return self._form(resp).errors

    def test_el_alta_arranca_con_datanach_y_guarda(self):
        inicial = self.client.get(self.url("apariencia_crear"))
        self.assertEqual(self._form(inicial)["titulo"].value(), VALORES_DATANACH["titulo"])
        self.assertContains(inicial, "Fondo del panel")
        self.assertContains(inicial, "Imagen que reemplaza el degradé")
        resp = self.client.post(self.url("apariencia_crear"), self.datos(logo=png(), imagen_fondo=png("f.png")))
        self.assertRedirects(resp, self.url("apariencias"))
        nueva = AparienciaLinkPublico.objects.get(nombre="Nueva")
        self.assertEqual((nueva.programa, nueva.modificado_por), (self.programa, self.admin))
        self.assertEqual(nueva.color_principal, "#1e6e46")
        # El nombre original del archivo no llega al disco.
        self.assertNotIn("logo.png", nueva.logo.name)
        self.assertTrue(nueva.imagen_fondo)
        self.assertTrue(nueva.logo.name.startswith("becas/apariencias/"))

    def test_los_rechazos_van_en_su_campo(self):
        self.assertIn("mínimo 4,5:1", self._errores(color_principal="#f98dff")["color_principal"][0])
        self.assertIn("mínimo 4,5:1", self._errores(color_pie="#ffffff")["color_pie"][0])
        self.assertIn("color_secundario", self._errores(color_secundario="rosa"))
        self.assertIn("logo", self._errores(logo=png("logo.gif")))
        self.assertIn("titulo", self._errores(titulo="x" * 91))
        self.assertIn("contacto_email", self._errores(contacto_whatsapp="3624111222"))
        self.assertIn("contacto_whatsapp", self._errores(contacto_email="a@example.com", contacto_whatsapp="llamame"))
        self.assertIn("nombre", self._errores(nombre="vERDE"))
        self.assertFalse(AparienciaLinkPublico.objects.filter(nombre="Nueva").exists())

    def test_el_segundo_color_no_exige_contraste(self):
        self.assertEqual(
            self.client.post(self.url("apariencia_crear"), self.datos(color_secundario="#f98dff")).status_code, 302
        )

    def test_editar_nombra_los_links_que_cambian_y_no_mueve_de_programa(self):
        servicio.asignar(self.link, self.verde)
        ruta = self.url("apariencia_editar", self.verde.pk)
        self.assertContains(self.client.get(ruta), "La usa 1 link abierto")
        self.client.post(ruta, self.datos(nombre="Verde", programa=self.otro_programa.pk))
        self.verde.refresh_from_db()
        self.assertEqual((self.verde.programa, self.verde.titulo), (self.programa, "Inscribite"))

    def test_el_aviso_cuenta_todos_los_links_y_nombra_solo_los_del_alcance(self):
        servicio.asignar(self.link, self.verde)
        ruta = self.url("apariencia_editar", self.verde.pk)
        self.assertContains(self.client.get(ruta), "Convocatoria Ñachec")
        with patch("programas.views.apariencias.convocatorias_visibles", return_value=Convocatoria.objects.none()):
            resp = self.client.get(ruta)
        self.assertContains(resp, "La usa 1 link abierto")
        self.assertContains(resp, "1 más, fuera de tu alcance")
        self.assertNotContains(resp, "Convocatoria Ñachec")

    def test_el_aviso_nombra_cinco_y_no_suma_consultas(self):
        servicio.marcar_predeterminada(self.verde, usuario=self.admin)
        ruta = self.url("apariencia_editar", self.verde.pk)
        self.client.get(ruta)
        with CaptureQueriesContext(connection) as uno:
            self.client.get(ruta)
        for _ in range(7):
            self.crear_link("Ñachec")
        with CaptureQueriesContext(connection) as ocho:
            resp = self.client.get(ruta)
        self.assertContains(resp, "La usan 8 links abiertos")
        self.assertContains(resp, "y 3 más")
        self.assertEqual(len(ocho), len(uno))

    def test_quitar_y_reemplazar_el_logo_borra_el_anterior(self):
        ruta = self.url("apariencia_editar", self.verde.pk)
        self.client.post(ruta, self.datos(nombre="Verde", logo=png()))
        self.verde.refresh_from_db()
        primero, disco = self.verde.logo.name, self.verde.logo.storage
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(ruta, self.datos(nombre="Verde", logo=png(color="red")))
        self.verde.refresh_from_db()
        self.assertNotEqual(self.verde.logo.name, primero)
        self.assertFalse(disco.exists(primero))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(ruta, {**self.datos(nombre="Verde"), "logo-clear": "on"})
        self.verde.refresh_from_db()
        self.assertFalse(self.verde.logo)


class VistaPreviaTests(PantallaTestCase):
    def test_una_archivada_sin_uso_muestra_su_logo(self):
        self.verde.logo = png()
        self.verde.save()
        servicio.archivar(self.verde, usuario=self.admin)
        html = self._html(self.url("apariencia_vista_previa", self.verde.pk))
        self.assertIn(self.verde.logo.url, html)
        self.assertEqual(self.client.get(self.verde.logo.url).status_code, 200)

    def _html(self, ruta, metodo="get", **datos):
        resp = getattr(self.client, metodo)(ruta, datos)
        self.assertEqual(resp.status_code, 200)
        return resp.json()["html"]

    def test_dibuja_lo_que_hay_en_pantalla_sin_guardar(self):
        antes = AparienciaLinkPublico.objects.count()
        html = self._html(
            self.url("apariencia_vista_previa_nueva"), "post", titulo="Sin guardar", color_principal="#112233"
        )
        self.assertIn("Sin guardar", html)
        self.assertIn("--di-color-1: #112233", html)
        self.assertEqual(AparienciaLinkPublico.objects.count(), antes)

    def test_un_dato_malicioso_sale_escapado_y_un_color_malo_no_sale(self):
        html = self._html(
            self.url("apariencia_vista_previa_nueva"), "post", titulo="<script>x</script>", color_pie="red;}"
        )
        self.assertNotIn("<script>x", html)
        self.assertNotIn("red;}", html)

    def test_al_editar_conserva_los_archivos_guardados_y_no_escribe(self):
        self.verde.logo = png()
        self.verde.save()
        ruta = self.url("apariencia_vista_previa_edicion", self.verde.pk)
        self.assertIn(self.verde.logo.url, self._html(ruta, "post", titulo="Otro"))
        self.assertNotIn(self.verde.logo.url, self._html(ruta, "post", **{"titulo": "Otro", "logo-clear": "on"}))
        self.verde.refresh_from_db()
        self.assertEqual(self.verde.titulo, "Título de Verde")

    def test_las_cuatro_pantallas_sin_scripts_de_analitica_ni_interaccion(self):
        for pantalla in ("paso1", "paso2", "enviada", "no_disponible", "inventada"):
            with self.subTest(pantalla=pantalla), self.settings(GTM_CONTAINER_ID="GTM-ABC123"):
                html = self._html(self.url("apariencia_vista_previa", self.verde.pk), pantalla=pantalla)
                self.assertIn("Título de Verde", html)
                self.assertIn("<body inert>", html)
                self.assertNotIn("GTM-", html)

    def test_el_paso_2_muestra_el_nacimiento_como_en_la_inscripcion(self):
        html = self._html(self.url("apariencia_vista_previa", self.verde.pk), pantalla="paso2")
        self.assertIn("Nacimiento 10/05/2008", html)

    def test_la_pagina_viaja_escapada_en_el_iframe_sin_permiso_para_scripts(self):
        html = self.client.get(self.url("apariencia_editar", self.verde.pk)).content.decode()
        iframe = re.search(r"<iframe[^>]*>", html).group(0)
        self.assertIn('sandbox="allow-same-origin"', iframe)
        self.assertIn("&lt;body", iframe)

    def test_ver_el_link_usa_su_apariencia_y_no_inscribe(self):
        servicio.asignar(self.link, self.verde)
        self.assertContains(self.client.get(self.url("relevamiento_ver_link", self.link.pk)), "Título de Verde")
        self.assertIn(
            "Título de Verde", self._html(self.url("relevamiento_vista_previa", self.link.pk), pantalla="paso2")
        )
        self.assertEqual(self.link.formularios.count(), 0)


class RelevamientoTests(PantallaTestCase):
    def _form(self, **extra):
        ahora = timezone.localtime()
        datos = {
            "tipo": "PUBLICO",
            "convocatoria": self.link.convocatoria_id,
            "fecha_asignada": ahora.strftime("%Y-%m-%dT%H:%M"),
            "fecha_hasta": (ahora + timezone.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M"),
            "cupo_maximo": 10,
            **extra,
        }
        return RelevamientoForm(datos, operador=self.admin, puede_publico=True)

    def test_el_alta_guarda_la_elegida_y_vacio_es_la_predeterminada(self):
        form = self._form(apariencia=self.verde.pk)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().apariencia, self.verde)
        self.assertIsNone(self._form().save().apariencia)
        self.assertContains(self.client.get(self.url("relevamiento_crear")), "La predeterminada del programa")

    def test_el_alta_rechaza_la_de_otro_programa(self):
        ajena = self.crear_apariencia("Ajena", programa=self.otro_programa)
        self.assertIn("apariencia", self._form(apariencia=ajena.pk).errors)

    def test_un_territorial_no_lleva_apariencia(self):
        form = self._form(tipo="TERRITORIAL", apariencia=self.verde.pk)
        form.is_valid()
        self.assertIsNone(form.cleaned_data.get("apariencia"))
        self.assertNotIn("apariencia", RelevamientoForm(operador=self.admin).fields)

    def test_se_cambia_desde_el_detalle(self):
        detalle = self.url("relevamiento_detalle", self.link.pk)
        self.assertContains(self.client.get(detalle), "Ver cómo se ve")
        cambiar = self.url("relevamiento_cambiar_apariencia", self.link.pk)
        self.assertRedirects(self.client.post(cambiar, {"apariencia": self.verde.pk}), detalle)
        self.link.refresh_from_db()
        self.assertEqual(self.link.apariencia, self.verde)
        ajena = self.crear_apariencia("Ajena", programa=self.otro_programa)
        self.client.post(cambiar, {"apariencia": ajena.pk})
        self.link.refresh_from_db()
        self.assertEqual(self.link.apariencia, self.verde)
        self.client.post(cambiar, {"apariencia": ""})
        self.link.refresh_from_db()
        self.assertIsNone(self.link.apariencia)

    def test_cambiarla_pide_poder_editar_y_alcance(self):
        cambiar = self.url("relevamiento_cambiar_apariencia", self.link.pk)
        becas = Programa.objects.get(codigo="BECAS")
        for codigos in (("becas.relevamiento.ver",), ("becas.relevamiento.ver", "becas.relevamiento.editar")):
            with self.subTest(codigos=codigos):
                self.client.force_login(usuario_con(*codigos, programa=becas))
                self.assertIn(self.client.post(cambiar, {"apariencia": self.verde.pk}).status_code, (302, 403))
                self.link.refresh_from_db()
                self.assertIsNone(self.link.apariencia)

    def test_un_territorial_no_tiene_link_que_mirar(self):
        _, campo = self.crear_link("Ñachec", tipo=Relevamiento.Tipo.TERRITORIAL, territorial=self.admin)
        self.assertEqual(self.client.get(self.url("relevamiento_ver_link", campo.pk)).status_code, 404)
        self.assertNotContains(self.client.get(self.url("relevamiento_detalle", campo.pk)), "Ver cómo se ve")


class MediaTests(PantallaTestCase):
    def test_por_media_solo_la_ve_quien_ve_el_programa(self):
        self.verde.logo = png()
        self.verde.save()
        ruta = f"/media/{self.verde.logo.name}"
        self.assertEqual(self.client.get(ruta).status_code, 200)
        self.client.force_login(User.objects.create_user("sin-rol", password="x"))
        self.assertIn(self.client.get(ruta).status_code, (403, 404))
        self.client.logout()
        self.assertEqual(self.client.get(ruta).status_code, 302)
