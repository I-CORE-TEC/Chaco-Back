"""Vínculo familiar desde la app de campo.

**Mutaciones vistas en rojo**: ``puede_vincular`` sin ``ciudadano.ver``; el familiar buscado entre todas
las estadías activas (sin pieza ni edificio); la dirección del vínculo invertida.
"""

from django.core.cache import cache

from legajos.models import Ciudadano, VinculoFamiliar
from programas.models import Estadia, Pieza, Plaza
from programas.tests.base_emergencia_api import _url
from programas.tests.test_api_emergencia_plazas import ADMITIR, VER, VER_CIUDADANO, BasePlazasApp


class BaseVinculos(BasePlazasApp):
    def setUp(self):
        super().setUp()
        cache.clear()
        # Pabellón 1: piezas que no se comparten, 1 (camas 1 y 2 y 3) y 2 (cama 4).
        self.sector_a1.por_piezas = True
        self.sector_a1.save(update_fields=["por_piezas"])
        piezas = [Pieza.objects.create(sector=self.sector_a1, numero=n) for n in (1, 2)]
        for indice in range(4):
            Plaza.objects.filter(pk=self._plaza(self.sector_a1, indice).pk).update(pieza=piezas[indice // 3])
        self.guardia = self._guardia("vincula", [VER, ADMITIR, VER_CIUDADANO], [self.sede])
        self.elena = self._persona("Paz", "Elena")
        self.estadia_elena = self._alojar(self._plaza(self.sector_a1, 0), self.elena)

    def _cliente(self, usuario=None):
        return self._como(usuario or self.guardia)

    def _ingresar(self, persona, plaza, usuario=None, **cuerpo):
        cuerpo = {"plaza_id": plaza.pk, "misma_familia": True, **cuerpo}
        if persona is not None:
            cuerpo["ciudadano_id"] = persona.pk
        return self._cliente(usuario).post(_url("dispositivo-ingresar", self.sede.pk), cuerpo, format="json")

    def _vincular(self, estadia, familiar, tipo="HIJO", usuario=None):
        cuerpo = {"familiar_estadia_id": familiar.pk, "tipo_vinculo": tipo}
        return self._cliente(usuario).post(_url("estadia-vinculos", estadia.pk), cuerpo, format="json")

    def _vinculo(self, tipo="HIJO", familiar=None):
        return {"familiar_estadia_id": (familiar or self.estadia_elena).pk, "tipo_vinculo": tipo}


class ParentescosTests(BaseVinculos):
    def test_solo_los_que_cuentan_como_familia(self):
        filas = self._cliente().get(_url("parentescos")).json()

        valores = {fila["valor"] for fila in filas}
        self.assertIn("HIJO", valores)
        self.assertFalse(valores & {"AMIGO", "VECINO", "REFERENTE"})
        self.assertEqual(set(filas[0]), {"valor", "titulo"})


class VinculoAlIngresarTests(BaseVinculos):
    def test_quien_ingresa_es_hija_de_quien_se_eligio(self):
        rosa = self._persona()

        respuesta = self._ingresar(rosa, self._plaza(self.sector_a1, 1), vinculo=self._vinculo())

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        vinculo = VinculoFamiliar.objects.get()
        self.assertEqual(
            (vinculo.ciudadano_principal, vinculo.ciudadano_vinculado, vinculo.tipo_vinculo, vinculo.convive),
            (self.elena, rosa, "HIJO", False),
        )

    def test_sin_vinculo_no_se_crea_ninguno(self):
        respuesta = self._ingresar(self._persona(), self._plaza(self.sector_a1, 1))

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        self.assertFalse(VinculoFamiliar.objects.exists())

    def test_si_ya_eran_familia_entra_y_no_se_duplica(self):
        rosa = self._persona()
        VinculoFamiliar.objects.create(ciudadano_principal=rosa, ciudadano_vinculado=self.elena, tipo_vinculo="MADRE")

        respuesta = self._ingresar(rosa, self._plaza(self.sector_a1, 1), vinculo=self._vinculo())

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        self.assertEqual(VinculoFamiliar.objects.count(), 1)

    def test_parentesco_invalido_no_deja_ni_estadia_ni_legajo(self):
        legajos = Ciudadano.objects.count()
        nueva = {"dni": "41222333", "nombre": "Ana", "apellido": "Paz", "sexo": "F"}

        respuesta = self._ingresar(
            None, self._plaza(self.sector_a1, 1), persona_nueva=nueva, vinculo=self._vinculo("AMIGO")
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("tipo_vinculo", respuesta.json())
        self.assertEqual((Ciudadano.objects.count(), Estadia.objects.count()), (legajos, 1))

    def test_familiar_de_otra_pieza_no_queda_nada(self):
        otro = self._alojar(self._plaza(self.sector_a1, 3))

        respuesta = self._ingresar(
            self._persona(), self._plaza(self.sector_a1, 1), vinculo=self._vinculo(familiar=otro)
        )

        self.assertEqual(respuesta.status_code, 400, respuesta.content)
        self.assertIn("familiar_estadia_id", respuesta.json())
        self.assertEqual(Estadia.objects.count(), 2)

    def test_sin_el_permiso_de_vinculo_es_403_y_no_ingresa(self):
        operador = self._guardia("operador", [VER, ADMITIR], [self.sede])

        respuesta = self._ingresar(
            self._persona(), self._plaza(self.sector_a1, 1), usuario=operador, vinculo=self._vinculo()
        )

        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(Estadia.objects.count(), 1)


class VinculoDeAlojadosTests(BaseVinculos):
    def test_alcanza_con_admitir_y_ver_personas_sin_editar_el_legajo(self):
        operador = self._guardia("operador", [ADMITIR, VER_CIUDADANO], [self.sede])
        estadia = self._alojar(self._plaza(self.sector_a2, 0))

        self.assertEqual(self._vincular(estadia, self.estadia_elena, usuario=operador).status_code, 201)

    def test_sin_ver_personas_es_403(self):
        ciego = self._guardia("ciego", [VER, ADMITIR], [self.sede])
        estadia = self._alojar(self._plaza(self.sector_a2, 0))

        self.assertEqual(self._vincular(estadia, self.estadia_elena, usuario=ciego).status_code, 403)
        self.assertFalse(VinculoFamiliar.objects.exists())

    def test_guarda_y_devuelve_el_mapa(self):
        rosa = self._persona()
        estadia = self._alojar(self._plaza(self.sector_a2, 0), rosa)

        respuesta = self._vincular(estadia, self.estadia_elena)

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        self.assertTrue(respuesta.json()["mapa"]["puede"]["vincular"])
        self.assertTrue(
            VinculoFamiliar.objects.filter(ciudadano_principal=self.elena, ciudadano_vinculado=rosa).exists()
        )
        repetido = self._vincular(estadia, self.estadia_elena)
        self.assertEqual(repetido.status_code, 400)
        self.assertIn("familiar_estadia_id", repetido.json())

    def test_de_otro_edificio_la_misma_o_ya_egresada_es_400(self):
        estadia = self._alojar(self._plaza(self.sector_a2, 0))
        de_b = self._alojar(self._plaza(self.sector_b, 0))

        for familiar in (de_b, estadia):
            respuesta = self._vincular(estadia, familiar)
            self.assertEqual(respuesta.status_code, 400, respuesta.content)
            self.assertIn("familiar_estadia_id", respuesta.json())
        self.assertFalse(VinculoFamiliar.objects.exists())

    def test_estadia_de_otra_institucion_es_404(self):
        plaza = Plaza.objects.filter(sector__dispositivo=self.ajena).first()
        ajena = self._alojar(plaza, dispositivo=self.ajena)

        self.assertEqual(self._vincular(ajena, self.estadia_elena).status_code, 404)

    def test_solo_consulta_es_403_y_el_mapa_no_ofrece_el_boton(self):
        consulta = self._guardia("consulta", [VER, "emergencia.recibir_kit", VER_CIUDADANO], [self.sede])
        estadia = self._alojar(self._plaza(self.sector_a2, 0))

        self.assertEqual(self._vincular(estadia, self.estadia_elena, usuario=consulta).status_code, 403)
        mapa = self._mapa(consulta).json()
        self.assertFalse(mapa["puede"]["vincular"])
        self.assertFalse(any(p["puede_vincular"] for s in mapa["sectores"] for p in s["plazas"]))
