"""El alta de una persona sin documento, su búsqueda por código y la carga del DNI después (Cambio 701)."""

from datetime import date

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from core.dni import inicio_de_codigo_sin_documento
from core.models import Localidad, Municipio, Provincia
from legajos.models import Ciudadano, LegajoAtencion
from legajos.selectors.ciudadanos import buscar_ciudadanos_rapido, get_ciudadanos_queryset
from legajos.services.sin_documento import crear_sin_documento, legajos_parecidos
from legajos.tests.test_adjuntos_rbac import usuario_con
from programas.models import InscripcionPrograma, Programa

URL_ALTA = "legajos:ciudadano_sin_documento"


class BaseAlta(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.chaco = Provincia.objects.create(nombre="Chaco")
        cls.salta = Provincia.objects.create(nombre="Salta")
        municipio = Municipio.objects.create(nombre="San Fernando", provincia=cls.chaco)
        cls.resistencia = Localidad.objects.create(nombre="Resistencia", municipio=municipio)
        cls.operador = usuario_con("ciudadano.ver", "ciudadano.crear", "ciudadano.editar")

    def setUp(self):
        cache.clear()
        self.client.force_login(self.operador)

    def datos(self, **cambios):
        return {
            "nombre": "Ana",
            "apellido": "Paz",
            "genero": "F",
            "fecha_nacimiento": "1980-01-01",
            "nacio_en": "argentina",
            "provincia": "Chaco",
            "localidad": "Resistencia",
            "pais": "",
            **cambios,
        }

    def alta(self, **cambios):
        return self.client.post(reverse(URL_ALTA), self.datos(**cambios))

    def crear(self, **cambios):
        return crear_sin_documento(
            {
                "nombre": "Ana",
                "apellido": "Paz",
                "genero": "F",
                "fecha_nacimiento": date(1980, 1, 1),
                "provincia": self.chaco,
                "localidad": self.resistencia,
                **cambios,
            }
        )


class AltaTests(BaseAlta):
    def test_se_llega_desde_nuevo_ciudadano(self):
        self.assertContains(self.client.get(reverse("legajos:ciudadano_nuevo")), reverse(URL_ALTA))

    def test_sin_el_permiso_de_crear_no_se_entra(self):
        self.client.force_login(usuario_con("ciudadano.ver"))
        self.assertRedirects(self.client.get(reverse(URL_ALTA)), reverse("core:inicio"))
        self.assertRedirects(self.alta(), reverse("core:inicio"))
        self.assertFalse(Ciudadano.objects.exists())

    def test_crea_el_legajo_y_abre_la_ficha_con_el_codigo(self):
        respuesta = self.client.post(reverse(URL_ALTA), self.datos(), follow=True)
        persona = Ciudadano.objects.get()
        self.assertRedirects(respuesta, reverse("legajos:ciudadano_detalle", args=[persona.pk]))
        self.assertEqual(persona.codigo_sin_documento, "AP80CH-1")
        self.assertIsNone(persona.dni)
        self.assertEqual(persona.localidad_nacimiento, self.resistencia)
        self.assertContains(respuesta, "Legajo creado con el código AP80CH-1")
        self.assertContains(respuesta, "Resistencia, Chaco")

    def test_nacido_en_otro_pais_ignora_la_provincia(self):
        self.alta(nacio_en="otro_pais", pais="Paraguay")
        persona = Ciudadano.objects.get()
        self.assertEqual((persona.codigo_sin_documento, persona.pais_nacimiento), ("AP80EX-1", "Paraguay"))
        self.assertIsNone(persona.provincia_nacimiento)

    def test_nacido_en_argentina_ignora_el_pais(self):
        self.alta(pais="Paraguay")
        self.assertEqual(Ciudadano.objects.get().codigo_sin_documento, "AP80CH-1")

    def test_la_localidad_que_no_figura_queda_vacia(self):
        self.alta(localidad="")
        persona = Ciudadano.objects.get()
        self.assertEqual((persona.codigo_sin_documento, persona.localidad_nacimiento), ("AP80CH-1", None))

    def test_los_errores_salen_en_su_campo(self):
        casos = {
            "nombre": {"nombre": ""},
            "apellido": {"apellido": "123"},
            "genero": {"genero": ""},
            "fecha_nacimiento": {"fecha_nacimiento": "2999-01-01"},
            "provincia": {"provincia": ""},
            "localidad": {"provincia": "Salta"},
            "pais": {"nacio_en": "otro_pais"},
        }
        for campo, cambios in casos.items():
            with self.subTest(campo=campo):
                respuesta = self.alta(**cambios)
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual(list(respuesta.context["form"].errors), [campo])
        self.assertFalse(Ciudadano.objects.exists())


class ParecidosTests(BaseAlta):
    def test_mismo_apellido_y_fecha_sin_mirar_tildes(self):
        ana = self.crear()
        con_dni = Ciudadano.objects.create(
            dni="30111222", nombre="Luz", apellido="PÁZ", fecha_nacimiento=date(1980, 1, 1)
        )
        Ciudadano.objects.create(dni="30111223", nombre="Ana", apellido="Paz", fecha_nacimiento=date(1981, 1, 1))
        Ciudadano.objects.create(dni="30111224", nombre="Ana", apellido="Sosa", fecha_nacimiento=date(1980, 1, 1))
        self.assertEqual({p.pk for p in legajos_parecidos("paz", date(1980, 1, 1))}, {ana.pk, con_dni.pk})

    def test_un_espacio_de_mas_no_lo_esconde(self):
        persona = self.crear(apellido="De la Cruz")
        self.assertEqual(legajos_parecidos("De  la  cruz", date(1980, 1, 1)), [persona])

    def test_avisa_antes_de_crear_y_deja_seguir(self):
        previa = self.crear()
        respuesta = self.alta()
        self.assertEqual(Ciudadano.objects.count(), 1)
        self.assertContains(respuesta, "Sin documento · AP80CH-1")
        self.assertContains(respuesta, reverse("legajos:ciudadano_detalle", args=[previa.pk]))
        self.alta(parecidos_vistos=respuesta.context["parecidos_vistos"])
        self.assertTrue(Ciudadano.objects.filter(codigo_sin_documento="AP80CH-2").exists())

    def test_haber_visto_a_uno_no_tapa_a_otro(self):
        previa = self.crear()
        self.crear(nombre="Luz")
        self.alta(parecidos_vistos=str(previa.pk))
        self.assertEqual(Ciudadano.objects.count(), 2)

    def test_sin_permiso_de_ver_avisa_sin_decir_quien(self):
        self.crear(nombre="Zulema")
        self.client.force_login(usuario_con("ciudadano.crear"))
        respuesta = self.alta()
        self.assertContains(respuesta, "Puede que ya tenga legajo")
        self.assertNotContains(respuesta, "Zulema")
        final = self.client.post(
            reverse(URL_ALTA), self.datos(parecidos_vistos=respuesta.context["parecidos_vistos"]), follow=True
        )
        self.assertRedirects(final, reverse(URL_ALTA))
        self.assertContains(final, "Legajo creado con el código AP80CH-1")


class InicioDeCodigoTests(SimpleTestCase):
    def test_reconoce_un_codigo_entero_o_empezado(self):
        for texto in ("MF97", "mf97b", " MF97BA ", "MF97BA-", "MF97BA-12"):
            with self.subTest(texto=texto):
                self.assertEqual(inicio_de_codigo_sin_documento(texto), texto.strip().upper())

    def test_lo_demas_no_es_un_codigo(self):
        for texto in ("", None, "MF", "MF9", "30111222", "Paz", "MF97BA-1x", "M%97BA"):
            with self.subTest(texto=texto):
                self.assertEqual(inicio_de_codigo_sin_documento(texto), "")


class BuscarPorCodigoTests(BaseAlta):
    def test_el_listado_abre_la_ficha_del_unico(self):
        persona = self.crear()
        respuesta = self.client.get(reverse("legajos:ciudadanos"), {"search": "ap80ch-1"})
        self.assertRedirects(respuesta, reverse("legajos:ciudadano_detalle", args=[persona.pk]))

    def test_sin_el_numero_trae_a_todos(self):
        self.crear()
        self.crear(nombre="Alba")
        self.crear(nombre="Luz")
        self.assertEqual(get_ciudadanos_queryset("AP80CH").count(), 2)

    def test_el_buscador_rapido_separa_dni_y_documento(self):
        self.crear()
        fila = buscar_ciudadanos_rapido("ap80ch")[0]
        self.assertEqual((fila["dni"], fila["documento"]), ("", "Sin documento · AP80CH-1"))

    def test_el_buscador_del_inicio(self):
        self.crear()
        respuesta = self.client.get(reverse("dashboard:api_buscar_ciudadanos"), {"q": "ap80ch-1"})
        self.assertEqual([fila["documento"] for fila in respuesta.json()["results"]], ["Sin documento · AP80CH-1"])


class ReporteDeLegajosTests(BaseAlta):
    def test_la_exportacion_lleva_el_codigo(self):
        legajo = LegajoAtencion.objects.create(responsable=self.operador)
        programa = Programa.objects.create(codigo="sin-doc", nombre="Sin doc", tipo="OTRO")
        InscripcionPrograma.objects.create(ciudadano=self.crear(), programa=programa, legajo_id=legajo.id)
        self.client.force_login(User.objects.create_superuser("admin-alta", "a@example.com", "x"))
        self.assertContains(self.client.get(reverse("legajos:exportar_csv")), "Paz,Ana,AP80CH-1,")


class EditarSinDniTests(BaseAlta):
    def editar(self, persona, **cambios):
        datos = {
            "nombre": persona.nombre,
            "apellido": persona.apellido,
            "genero": "F",
            "fecha_nacimiento": "1980-01-01",
        }
        return self.client.post(reverse("legajos:ciudadano_editar", args=[persona.pk]), {**datos, **cambios})

    def test_la_fecha_de_nacimiento_llega_como_la_lee_el_navegador(self):
        """Con «01/01/1980» el `type="date"` quedaba vacío, y guardar la borraba."""
        respuesta = self.client.get(reverse("legajos:ciudadano_editar", args=[self.crear().pk]))
        self.assertContains(respuesta, 'value="1980-01-01"')

    def test_se_guarda_sin_dni(self):
        persona = self.crear()
        self.assertEqual(self.editar(persona, telefono="3624000000").status_code, 302)
        persona.refresh_from_db()
        self.assertEqual((persona.telefono, persona.dni), ("3624000000", None))

    def test_quien_edita_carga_el_dni_y_el_codigo_queda(self):
        persona = self.crear()
        self.assertEqual(self.editar(persona, dni="30.111.222").status_code, 302)
        persona.refresh_from_db()
        self.assertEqual((persona.dni, persona.codigo_sin_documento), ("30111222", "AP80CH-1"))

    def test_una_vez_cargado_no_lo_cambia_quien_solo_edita(self):
        persona = self.crear()
        self.editar(persona, dni="30111222")
        self.editar(persona, dni="30111333")
        persona.refresh_from_db()
        self.assertEqual(persona.dni, "30111222")

    def test_una_vez_cargado_no_se_puede_vaciar(self):
        persona = self.crear()
        self.editar(persona, dni="30111222")
        self.client.force_login(User.objects.create_superuser("admin-alta", "a@example.com", "x"))
        respuesta = self.editar(persona, dni="")
        self.assertIn("dni", respuesta.context["form"].errors)

    def test_un_dni_de_otro_legajo_se_rechaza_aunque_este_con_puntos(self):
        persona = self.crear()
        otra = Ciudadano.objects.create(dni="30111222", nombre="Eva", apellido="Sosa")
        Ciudadano.objects.filter(pk=otra.pk).update(dni="30.111.222")
        respuesta = self.editar(persona, dni="30111222")
        self.assertIn("Ya hay otro legajo con ese DNI", respuesta.context["form"].errors["dni"][0])

    def test_un_legajo_con_dni_lo_sigue_exigiendo(self):
        otra = Ciudadano.objects.create(dni="30111222", nombre="Eva", apellido="Sosa")
        self.client.force_login(User.objects.create_superuser("admin-alta", "a@example.com", "x"))
        self.assertIn("dni", self.editar(otra, dni="").context["form"].errors)
