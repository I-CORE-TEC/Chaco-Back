"""La ficha del ciudadano con solapas por programa (rediseño del legajo).

La ficha mostraba todo en cero: leía inscripciones y legajos de un circuito que ninguna
pantalla vigente carga. Ahora cada programa aporta su solapa con lo que la persona tiene de
verdad. Reglas que fijan estos tests:

* una solapa de programa existe solo con **registros y permiso**;
* el servidor arma únicamente la solapa abierta (``?tab=``); una inválida cae en Resumen;
* Resumen e Historial no cuentan nada que la solapa del programa no mostraría;
* un dispositivo de ubicación reservada no se nombra a quien no lo tiene en su alcance.
"""

from datetime import date, timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.test import tag
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from legajos.models import Ciudadano, VinculoFamiliar
from programas.models import (
    CasoEmergencia,
    Convocatoria,
    Formulario,
    GrupoFamiliar,
    IntegranteGrupo,
    Programa,
    ProgramaSiis,
    Relevamiento,
    ReservaPlaza,
    Segmento,
    TipoDispositivo,
)
from programas.services.emergencia_confirmacion import VINCULO_DECLARADO_AL_ALOJAR
from programas.tests.test_solapa_dispositivos import BaseSolapa, _rol, _usuario


class BaseFicha(BaseSolapa):
    def setUp(self):
        super().setUp()
        self.emergencia, _ = Programa.objects.get_or_create(codigo="EMERGENCIA", defaults={"nombre": "Emergencia"})
        cache.clear()
        self.admin = User.objects.create_superuser("admin-ficha", password="x")
        self.solo_legajo = _usuario("solo-legajo-ficha", _rol("Solo legajo ficha", ["ciudadano.ver"]))

    def ficha(self, tab="", usuario=None, persona=None):
        self.client.force_login(usuario or self.admin)
        url = reverse("legajos:ciudadano_detalle", args=[(persona or self.persona).pk])
        respuesta = self.client.get(url, {"tab": tab} if tab else {})
        self.assertEqual(respuesta.status_code, 200)
        return respuesta

    def ids(self, respuesta):
        return [solapa["id"] for solapa in respuesta.context["solapas"]]

    def persona_nueva(self, dni, nombre="Lucas", apellido="Ramírez"):
        return Ciudadano.objects.create(dni=dni, nombre=nombre, apellido=apellido)

    def caso_becas(self, ciudadano, apoderado=None, tipo=None, estado=None):
        n = Segmento.objects.count() + 1
        programa = ProgramaSiis.objects.create(nombre=f"Programa ficha {n}", siis_programa_id=9700 + n)
        segmento = Segmento.objects.create(programa=programa, nombre=f"Segmento ficha {n}", cupo_maximo=10)
        convocatoria = Convocatoria.objects.create(
            nombre=f"Convocatoria ficha {n}",
            segmento=segmento,
            fecha_inicio=date(2026, 1, 1),
            fecha_fin=date(2026, 12, 31),
        )
        publico = tipo == Relevamiento.Tipo.PUBLICO
        extra = {"tipo": tipo} if publico else {"territorial": self.admin, "zona": "Zona"}
        relevamiento = Relevamiento.objects.create(
            convocatoria=convocatoria, fecha_asignada=date(2026, 6, 1), fecha_hasta=date(2026, 6, 30), **extra
        )
        return Formulario.objects.create(
            relevamiento=relevamiento,
            ciudadano=ciudadano,
            apoderado_ciudadano=apoderado,
            celular="3624000000",
            estado=estado or Formulario.Estado.ENVIADO,
        )

    def caso_emergencia(self, responsable, integrantes=(), numero="2026-0077", estado=CasoEmergencia.Estado.NUEVO):
        grupo = GrupoFamiliar.objects.create(
            responsable=responsable, traslado=GrupoFamiliar.Traslado.BOMBEROS, total_declarado=3
        )
        for orden, persona in enumerate(integrantes, start=1):
            IntegranteGrupo.objects.create(grupo=grupo, orden=orden, ciudadano=persona)
        return CasoEmergencia.objects.create(
            numero=numero,
            grupo=grupo,
            origen=CasoEmergencia.Origen.MESA,
            estado=estado,
            prioridad=CasoEmergencia.Prioridad.ALTA,
            direccion="Calle 1",
            relevado_por=self.admin,
            relevado_en=self.ahora,
        )

    def reservado(self):
        tipo = TipoDispositivo.objects.create(codigo="REFUGIO", nombre="Refugio protegido", ubicacion_reservada=True)
        self.parador.tipo = tipo
        self.parador.nombre = "Casa Secreta"
        self.parador.save()
        return self.parador


class QueSolapasHayTests(BaseFicha):
    def test_sin_registros_quedan_solo_las_fijas(self):
        self.assertEqual(self.ids(self.ficha()), ["resumen", "historial", "archivos"])

    def test_cada_programa_con_registros_suma_su_solapa_en_orden(self):
        self.estadia_activa(self.cis, self.plaza)
        self.caso_becas(self.persona)
        self.caso_emergencia(self.persona)
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.persona, ciudadano_vinculado=self.persona_nueva("52000001"), tipo_vinculo="HIJO"
        )

        self.assertEqual(
            self.ids(self.ficha()),
            ["resumen", "dispositivos", "becas", "emergencia", "familia", "historial", "archivos"],
        )

    def test_una_solapa_desconocida_o_no_ofrecida_cae_en_resumen(self):
        self.estadia_activa(self.cis)
        for tab in ("cualquiera", "alertas", "dispositivos", "emergencia"):
            with self.subTest(tab):
                self.assertEqual(self.ficha(tab, self.solo_legajo).context["tab"], "resumen")

    def test_lo_que_se_retiro_ya_no_se_dibuja(self):
        html = self.ficha().content.decode()
        for resto in (
            "Predicción de Riesgo",
            "Actividad reciente",
            "Acompañamientos",
            "Derivaciones",
            "Alertas activas",
        ):
            self.assertNotIn(resto, html)

    def test_el_servidor_arma_solo_la_solapa_abierta(self):
        self.estadia_activa(self.cis, self.plaza)
        self.assertNotContains(self.ficha(), "trayectoria-titulo")
        self.assertContains(self.ficha("dispositivos"), "trayectoria-titulo")

    def test_cada_solapa_apunta_a_un_panel_que_existe(self):
        self.caso_becas(self.persona)
        html = self.ficha("historial").content.decode()
        for solapa in ("resumen", "becas", "historial", "archivos"):
            with self.subTest(solapa):
                self.assertEqual(html.count(f'id="panel-{solapa}"'), 1)


class ResumenTests(BaseFicha):
    def test_lista_lo_que_la_persona_tiene_en_cada_programa(self):
        self.estadia_activa(self.cis, self.plaza)
        self.caso_becas(self.persona, estado=Formulario.Estado.APROBADO)
        self.caso_emergencia(self.persona)

        respuesta = self.ficha()

        self.assertEqual(
            [(fila["programa"], fila["detalle"]) for fila in respuesta.context["filas"]],
            [
                ("Dispositivos", "CIS N.º 3 · Albergue"),
                ("Becas", "Convocatoria ficha 1"),
                ("Emergencia", "Caso N.º 2026-0077"),
            ],
        )
        self.assertContains(respuesta, "Alojada")
        self.assertContains(respuesta, "Aprobado")
        self.assertContains(respuesta, "?tab=dispositivos")

    def test_avisa_cuando_recorta(self):
        for _ in range(5):
            self.caso_becas(self.persona)
        self.assertNotContains(self.ficha(), "Se muestran los últimos")

        self.caso_becas(self.persona)
        respuesta = self.ficha()
        self.assertEqual(len(respuesta.context["filas"]), 5)
        self.assertContains(respuesta, "Se muestran los últimos 5 registros de cada programa")

    def test_sin_registros_lo_dice(self):
        self.assertContains(self.ficha(), "Sin registros en programas")

    def test_quien_no_ve_un_programa_no_lo_lee_en_el_resumen_ni_en_el_historial(self):
        self.estadia_activa(self.cis, self.plaza)
        self.caso_emergencia(self.persona)

        for tab in ("", "historial"):
            respuesta = self.ficha(tab, self.solo_legajo)
            with self.subTest(tab or "resumen"):
                self.assertNotContains(respuesta, "CIS N.º 3")
                self.assertNotContains(respuesta, "2026-0077")

    def test_los_datos_sensibles_piden_su_capacidad(self):
        Ciudadano.objects.filter(pk=self.persona.pk).update(medicacion_habitual="Insulina-qwz")

        self.assertNotContains(self.ficha(usuario=self.solo_legajo), "Insulina-qwz")
        self.assertContains(self.ficha(), "Insulina-qwz")


class DispositivosTests(BaseFicha):
    def test_la_reserva_vigente_aparece_aunque_no_haya_estadias(self):
        ReservaPlaza.objects.create(
            plaza=self.plaza, ciudadano=self.persona, desde=self.ahora, hasta=self.ahora + timedelta(days=2)
        )

        respuesta = self.ficha("dispositivos")

        self.assertEqual(respuesta.context["tab"], "dispositivos")
        self.assertContains(respuesta, "Plaza reservada")
        self.assertContains(respuesta, "CIS N.º 3")

    def test_una_reserva_vencida_o_liberada_no_cuenta(self):
        ReservaPlaza.objects.create(
            plaza=self.plaza,
            ciudadano=self.persona,
            desde=self.ahora - timedelta(days=4),
            hasta=self.ahora - timedelta(days=2),
        )
        ReservaPlaza.objects.create(
            plaza=self.plaza, ciudadano=self.persona, desde=self.ahora, estado=ReservaPlaza.Estado.LIBERADA
        )

        self.assertNotIn("dispositivos", self.ids(self.ficha()))

    def test_la_ubicacion_reservada_no_se_nombra_fuera_del_alcance(self):
        self.estadia_activa(self.reservado())
        usuario = self.del_programa()

        for tab in ("", "dispositivos", "historial"):
            respuesta = self.ficha(tab, usuario)
            with self.subTest(tab or "resumen"):
                self.assertContains(respuesta, "Ubicación reservada")
                self.assertNotContains(respuesta, "Casa Secreta")
                self.assertNotContains(respuesta, "Refugio protegido")

    def test_la_url_vieja_lleva_a_la_solapa(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(self.url_vieja(), {"estadias_page": 2})

        self.assertRedirects(
            respuesta,
            reverse("legajos:ciudadano_detalle", args=[self.persona.pk]) + "?tab=dispositivos&estadias_page=2",
            fetch_redirect_response=False,
        )

    def url_vieja(self):
        return reverse("legajos:dispositivos_ciudadano", args=[self.persona.pk])


class BecasTests(BaseFicha):
    def test_el_apoderado_ve_el_caso_que_presento_por_otra_persona(self):
        hijo = self.persona_nueva("52000002")
        self.caso_becas(hijo, apoderado=self.persona)

        respuesta = self.ficha("becas")

        self.assertContains(respuesta, "Apoderado/a de Ramírez, Lucas")

    def test_los_casos_del_link_publico_siguen_ocultos_sin_la_capacidad(self):
        """BEC-23: vale también para el caso en el que la persona es apoderada."""
        hijo = self.persona_nueva("52000003")
        self.caso_becas(self.persona, tipo=Relevamiento.Tipo.PUBLICO)
        self.caso_becas(hijo, apoderado=self.persona, tipo=Relevamiento.Tipo.PUBLICO)

        self.assertEqual(self.ids(self.ficha(usuario=self.solo_legajo)), ["resumen", "historial", "archivos"])
        self.assertIn("becas", self.ids(self.ficha()))

    def test_la_pagina_suelta_lleva_a_la_solapa(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(reverse("becas:becas_ciudadano_detalle", args=[self.persona.pk]))

        self.assertRedirects(
            respuesta,
            reverse("legajos:ciudadano_detalle", args=[self.persona.pk]) + "?tab=becas",
            fetch_redirect_response=False,
        )


class EmergenciaTests(BaseFicha):
    def test_la_ve_quien_opera_o_supervisa_y_nadie_mas(self):
        self.caso_emergencia(self.persona)
        for capacidad, esperado in (
            ("emergencia.operar", True),
            ("emergencia.supervisar", True),
            ("emergencia.relevar", False),
            ("emergencia.ver_situacion", False),
        ):
            rol = _rol(f"Rol {capacidad}", ["ciudadano.ver", capacidad], self.emergencia)
            usuario = _usuario(f"u-{capacidad}", rol)
            with self.subTest(capacidad):
                self.assertEqual("emergencia" in self.ids(self.ficha(usuario=usuario)), esperado)

    def test_distingue_responsable_de_integrante(self):
        hijo = self.persona_nueva("52000004")
        caso = self.caso_emergencia(self.persona, [self.persona, hijo])

        de_responsable = self.ficha("emergencia")
        self.assertContains(de_responsable, "Responsable del grupo")
        self.assertContains(de_responsable, reverse("emergencia:caso_detalle", args=[caso.pk]))
        self.assertEqual(len(de_responsable.context["casos_emergencia"]), 1)
        self.assertContains(self.ficha("emergencia", persona=hijo), "Integrante del grupo")


class GrupoFamiliarTests(BaseFicha):
    def test_el_vinculo_se_lee_desde_los_dos_lados(self):
        hijo = self.persona_nueva("52000005")
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.persona, ciudadano_vinculado=hijo, tipo_vinculo="HIJO", convive=True
        )

        desde_el_padre = self.ficha("familia").context["familiares"]
        desde_el_hijo = self.ficha("familia", persona=hijo).context["familiares"]

        self.assertEqual([(f["persona"], f["vinculo"]) for f in desde_el_padre], [(hijo, "Hijo/a")])
        self.assertEqual([(f["persona"], f["vinculo"]) for f in desde_el_hijo], [(self.persona, "Padre/Madre")])

    def test_un_vinculo_inactivo_no_se_muestra(self):
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.persona,
            ciudadano_vinculado=self.persona_nueva("52000006"),
            tipo_vinculo="HERMANO",
            activo=False,
        )

        self.assertNotIn("familia", self.ids(self.ficha()))

    def test_las_observaciones_y_el_caso_de_emergencia_no_se_filtran(self):
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.persona,
            ciudadano_vinculado=self.persona_nueva("52000007"),
            tipo_vinculo="HIJO",
            observaciones=f"{VINCULO_DECLARADO_AL_ALOJAR}2026-0099",
        )

        sin_permiso = self.ficha("familia", self.solo_legajo)

        self.assertNotContains(sin_permiso, "2026-0099")
        self.assertEqual([f["origen"] for f in sin_permiso.context["familiares"]], ["Legajo"])
        self.assertEqual([f["origen"] for f in self.ficha("familia").context["familiares"]], ["Emergencia"])

    def test_una_nota_que_solo_menciona_emergencia_no_cambia_el_origen(self):
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.persona,
            ciudadano_vinculado=self.persona_nueva("52000013"),
            tipo_vinculo="HIJO",
            observaciones="Contacto en caso de Emergencia",
        )

        self.assertEqual([f["origen"] for f in self.ficha("familia").context["familiares"]], ["Legajo"])

    def test_suma_al_apoderado_de_becas_una_sola_vez(self):
        hijo = self.persona_nueva("52000008")
        VinculoFamiliar.objects.create(ciudadano_principal=self.persona, ciudadano_vinculado=hijo, tipo_vinculo="HIJO")
        self.caso_becas(hijo, apoderado=self.persona)
        self.caso_becas(hijo, apoderado=self.persona)

        familiares = self.ficha("familia").context["familiares"]

        self.assertEqual(
            [(f["persona"], f["vinculo"], f["origen"]) for f in familiares], [(hijo, "Hijo/a", "Legajo, Becas")]
        )
        self.assertEqual(familiares[0]["programas"], ["Becas"])


class HistorialTests(BaseFicha):
    def test_ordena_los_hechos_de_todos_los_programas(self):
        self.estadia_cerrada(self.cis, 30, 10, motivo="Alta")
        self.caso_emergencia(self.persona)

        titulos = [evento["titulo"] for evento in self.ficha("historial").context["eventos"]]

        self.assertLess(titulos.index("Egreso de CIS N.º 3"), titulos.index("Ingreso a CIS N.º 3"))
        self.assertIn("Caso de emergencia abierto", titulos)
        self.assertIn("Alta del legajo", titulos)


class ListadoTests(BaseFicha):
    def listado(self, usuario):
        self.client.force_login(usuario)
        return self.client.get(reverse("legajos:ciudadanos"))

    def programas(self, respuesta):
        return {fila.pk: fila.programas for fila in respuesta.context["ciudadanos"]}

    def test_muestra_los_programas_de_cada_persona_segun_quien_mira(self):
        otra = self.persona_nueva("52000009")
        self.estadia_cerrada(self.cis)
        self.caso_becas(self.persona)
        self.caso_emergencia(self.persona, [otra])

        completo = self.programas(self.listado(self.admin))
        self.assertEqual(completo[self.persona.pk], ["Dispositivos", "Becas", "Emergencia"])
        self.assertEqual(completo[otra.pk], ["Emergencia"])
        self.assertEqual(self.programas(self.listado(self.solo_legajo))[self.persona.pk], ["Becas"])

    def test_dice_los_mismos_programas_que_las_solapas_de_la_ficha(self):
        apoderado = self.persona_nueva("52000010")
        self.caso_becas(self.persona_nueva("52000011"), apoderado=apoderado)
        con_reserva = self.persona_nueva("52000012")
        ReservaPlaza.objects.create(
            plaza=self.plaza, ciudadano=con_reserva, desde=self.ahora, hasta=self.ahora + timedelta(days=2)
        )

        programas = self.programas(self.listado(self.admin))

        for persona, nombre, solapa in ((apoderado, "Becas", "becas"), (con_reserva, "Dispositivos", "dispositivos")):
            with self.subTest(nombre):
                self.assertEqual(programas[persona.pk], [nombre])
                self.assertIn(solapa, self.ids(self.ficha(persona=persona)))

    def test_en_el_celular_los_programas_van_en_la_tarjeta(self):
        self.caso_becas(self.persona)

        tarjeta = next(t for t in self.listado(self.admin).context["tarjetas"] if t["titulo"] == "Ramírez, Jorge")

        self.assertEqual([b["texto"] for b in tarjeta["badges"]], ["Becas"])
        self.assertEqual(tarjeta["accion"]["url"], reverse("legajos:ciudadano_detalle", args=[self.persona.pk]))

    def test_ya_no_muestra_las_metricas(self):
        respuesta = self.listado(self.admin)
        for etiqueta in ("Participación activa", "Derivaciones altas", "Alertas activas"):
            self.assertNotContains(respuesta, etiqueta)


@tag("performance")
class ConsultasFijasTests(BaseFicha):
    def _medir(self, pedir):
        pedir()
        with CaptureQueriesContext(connection) as consultas:
            pedir()
        return len(consultas)

    def test_no_crecen_con_los_registros(self):
        def cargar(n):
            persona = self.persona_nueva(f"5300000{n}", nombre=f"Hija {n}")
            self.estadia_cerrada(self.cis, 100 - n * 5, 98 - n * 5)
            self.caso_becas(self.persona)
            self.caso_becas(persona, apoderado=self.persona)
            self.caso_emergencia(self.persona, [persona], numero=f"2026-10{n}")
            VinculoFamiliar.objects.create(
                ciudadano_principal=self.persona, ciudadano_vinculado=persona, tipo_vinculo="HIJO"
            )

        tabs = ("", "dispositivos", "becas", "emergencia", "familia", "historial")
        cargar(1)
        antes = {tab: self._medir(lambda tab=tab: self.ficha(tab)) for tab in tabs}
        for n in range(2, 6):
            cargar(n)
        despues = {tab: self._medir(lambda tab=tab: self.ficha(tab)) for tab in tabs}
        self.assertEqual(antes, despues)
