"""Plazas por piezas: camas agrupadas en piezas que se comparten o no."""

from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from legajos.models import Ciudadano
from legajos.models.contactos import TipoVinculo, VinculoFamiliar
from legajos.services.grupos_familiares import NO_SON_FAMILIA
from programas.forms_dispositivos import CambioPlazaForm
from programas.models import Edificio, Estadia, Pieza, Plaza, ReservaPlaza, Sector
from programas.selectors.emergencia_alojar import camas_libres, plazas_para_caso, resumen_de_llegadas
from programas.services import emergencia_alojar as servicio
from programas.services.detalle_dispositivo import indicadores_de_plazas
from programas.services.estadias import cambiar_plaza, ingresar_persona, reservar_plaza
from programas.services.ingreso import confirmar_ingreso, plazas_para_ingresar
from programas.services.ocupacion import ESTADO_BLOQUEADA, estado_de_plazas, ocupacion_de_plazas
from programas.services.piezas import elegir_camas, exigir_pieza_para
from programas.services.plazas import agregar_plazas, cambiar_compartida
from programas.services.plazas_app import mapa_del_edificio
from programas.services.sectores_plazas import sectores_con_plazas
from programas.tests.test_dispositivos_movimientos import BaseMovimientos
from programas.tests.test_emergencia_alojar_base import BaseAlojar


class PiezasDelDispositivoTests(BaseMovimientos):
    def setUp(self):
        super().setUp()
        self.cis.tipo.tipos_plaza_admitidos = ["CAMA"]
        self.cis.tipo.save(update_fields=["tipos_plaza_admitidos"])
        self.zona = Sector.objects.create(dispositivo=self.cis, nombre="Familias", por_piezas=True)
        self.otra = self.persona.__class__.objects.create(dni="40000001", nombre="Ana", apellido="Ruiz")
        self.tercera = self.persona.__class__.objects.create(dni="40000002", nombre="Luis", apellido="Paz")
        self.admin = self.operador_cis.__class__.objects.create_superuser("root_piezas", "r@x.com", "x")

    def _piezas(self, compartidas=False, cantidad=2, camas=3):
        agregar_plazas(
            sector=self.zona,
            usuario=self.admin,
            cantidad_piezas=cantidad,
            camas_por_pieza=camas,
            compartidas=compartidas,
        )
        return list(Plaza.objects.filter(sector=self.zona).order_by("codigo"))

    def _ingresar(self, ciudadano, plaza, **extra):
        return ingresar_persona(
            ciudadano=ciudadano, dispositivo=self.cis, plaza=plaza, usuario=self.operador_cis, **extra
        )

    def _conteo(self):
        ocupacion = ocupacion_de_plazas(self.cis).de(self.cis)
        return next(s.conteo for s in ocupacion.sectores if s.sector_id == self.zona.pk)

    def test_el_lote_crea_piezas_y_sigue_la_numeracion(self):
        self._piezas()
        camas = self._piezas(cantidad=1, camas=2)

        self.assertEqual([p.numero for p in Pieza.objects.filter(sector=self.zona)], [1, 2, 3])
        self.assertEqual([c.codigo for c in camas][-3:], ["2-03", "3-01", "3-02"])

    def test_pieza_que_no_se_comparte_bloquea_las_camas_que_sobran(self):
        camas = self._piezas()
        persona = self.otra

        self._ingresar(persona, camas[0])

        estados = estado_de_plazas(list(Plaza.objects.filter(sector=self.zona)))
        self.assertEqual([estados[c.pk].estado for c in camas[1:3]], [ESTADO_BLOQUEADA] * 2)
        self.assertTrue(estados[camas[3].pk].disponible)
        conteo = self._conteo()
        self.assertEqual((conteo.ocupadas, conteo.bloqueadas, conteo.disponibles), (1, 2, 3))

    def test_otra_familia_no_entra_en_la_pieza_y_la_misma_si(self):
        camas = self._piezas()
        self._ingresar(self.otra, camas[0])

        with self.assertRaises(ValidationError):
            self._ingresar(self.tercera, camas[1])
        with self.assertRaises(ValidationError):
            reservar_plaza(plaza=camas[1], ciudadano=self.tercera, usuario=self.operador_cis)

        self._ingresar(self.tercera, camas[1], misma_familia=True)

    def test_el_vinculo_del_legajo_alcanza_para_entrar(self):
        camas = self._piezas()
        self._ingresar(self.otra, camas[0])
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.otra, ciudadano_vinculado=self.tercera, tipo_vinculo=TipoVinculo.values[0]
        )

        self._ingresar(self.tercera, camas[1])

    def test_con_vinculo_con_uno_de_los_ocupantes_alcanza(self):
        camas = self._piezas()
        self._ingresar(self.otra, camas[0])
        cuarta = self.persona.__class__.objects.create(dni="40000003", nombre="Eva", apellido="Sosa")
        self._ingresar(cuarta, camas[1], misma_familia=True)
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.otra, ciudadano_vinculado=self.tercera, tipo_vinculo=TipoVinculo.HIJO
        )

        _, elegibles = plazas_para_ingresar(self.cis, usuario=self.admin, ciudadano_id=self.tercera.pk)

        self.assertIn(camas[2].pk, elegibles)
        self._ingresar(self.tercera, camas[2])

    def test_quien_tiene_la_cama_reservada_ingresa_aunque_haya_otra_familia(self):
        camas = self._piezas()
        reserva = reservar_plaza(plaza=camas[0], ciudadano=self.otra, usuario=self.operador_cis)
        self._ingresar(self.tercera, camas[1], misma_familia=True)

        self._ingresar(self.otra, camas[0], reserva=reserva)

    def test_quien_ya_esta_en_la_pieza_puede_cambiar_de_cama_en_ella(self):
        camas = self._piezas()
        estadia = self._ingresar(self.otra, camas[0])
        self._ingresar(self.tercera, camas[1], misma_familia=True)

        sectores, _ = plazas_para_ingresar(self.cis, usuario=self.admin)
        opciones = dict(CambioPlazaForm(estadia=estadia, sectores=sectores).fields["plaza"].choices)
        self.assertIn(camas[2].pk, [pk for pk, _codigo in opciones["Familias"]])
        cambiar_plaza(estadia=estadia, plaza=camas[2], usuario=self.operador_cis, motivo="Pedido")

    def test_el_vinculo_del_legajo_habilita_la_cama_en_pantalla(self):
        camas = self._piezas()
        self._ingresar(self.otra, camas[0])
        _, sin_vinculo = plazas_para_ingresar(self.cis, usuario=self.admin, ciudadano_id=self.tercera.pk)
        VinculoFamiliar.objects.create(
            ciudadano_principal=self.otra, ciudadano_vinculado=self.tercera, tipo_vinculo=TipoVinculo.values[0]
        )
        _, con_vinculo = plazas_para_ingresar(self.cis, usuario=self.admin, ciudadano_id=self.tercera.pk)

        self.assertNotIn(camas[1].pk, sin_vinculo)
        self.assertIn(camas[1].pk, con_vinculo)

    def test_confirmar_como_misma_familia_entra_en_la_cama_bloqueada(self):
        camas = self._piezas()
        self._ingresar(self.otra, camas[0])

        estadia = confirmar_ingreso(
            dispositivo=self.cis,
            usuario=self.operador_cis,
            ciudadano_id=self.tercera.pk,
            datos_renaper=None,
            plaza_id=camas[1].pk,
            misma_familia=True,
        )

        self.assertEqual(estadia.plaza_id, camas[1].pk)

    def test_un_vinculo_quitado_o_de_quien_no_es_familia_no_abre_la_pieza(self):
        camas = self._piezas()
        self._ingresar(self.otra, camas[0])
        vinculo = VinculoFamiliar.objects.create(
            ciudadano_principal=self.otra, ciudadano_vinculado=self.tercera, tipo_vinculo=TipoVinculo.HIJO
        )
        casos = [(TipoVinculo.HIJO, False), *((tipo, True) for tipo in sorted(NO_SON_FAMILIA))]
        for tipo, activo in casos:
            with self.subTest(tipo=tipo, activo=activo):
                vinculo.tipo_vinculo, vinculo.activo = tipo, activo
                vinculo.save(update_fields=["tipo_vinculo", "activo"])

                _, elegibles = plazas_para_ingresar(self.cis, usuario=self.admin, ciudadano_id=self.tercera.pk)

                self.assertNotIn(camas[1].pk, elegibles)
                with self.assertRaises(ValidationError):
                    self._ingresar(self.tercera, camas[1])

    def test_la_app_no_ofrece_ingresar_en_una_cama_bloqueada(self):
        camas = self._piezas()
        self._ingresar(self.otra, camas[0])
        edificio = Edificio.objects.create(codigo="E-1", nombre="Central")
        edificio.dispositivos.add(self.cis)
        self.zona.edificio = edificio
        self.zona.save(update_fields=["edificio"])

        mapa = mapa_del_edificio(self.admin, self.cis, edificio)
        plazas = {p["id"]: p for s in mapa["sectores"] for p in s["plazas"]}

        self.assertNotIn("ingresar", plazas[camas[1].pk]["acciones"])
        self.assertTrue(plazas[camas[1].pk]["bloqueada"])
        self.assertTrue(plazas[camas[1].pk]["ingreso_familiar"])
        self.assertFalse(plazas[camas[3].pk]["ingreso_familiar"])
        sector = next(s for s in mapa["sectores"] if s["id"] == self.zona.pk)
        self.assertEqual([(p["numero"], p["compartida"]) for p in sector["piezas"]], [(1, False), (2, False)])
        self.assertEqual(plazas[camas[3].pk]["pieza_id"], camas[3].pieza_id)
        self.assertEqual(mapa["resumen"]["bloqueadas"], 2)
        self.assertIn("ingresar", plazas[camas[3].pk]["acciones"])

    def test_la_app_cuenta_las_bloqueadas_entre_las_reservadas(self):
        camas = self._piezas()
        edificio = Edificio.objects.create(codigo="E-2", nombre="Anexo")
        edificio.dispositivos.add(self.cis)
        self.zona.edificio = edificio
        self.zona.save(update_fields=["edificio"])
        self._ingresar(self.otra, camas[0])

        mapa = mapa_del_edificio(self.admin, self.cis, edificio)

        for resumen in [mapa["resumen"], *(s["resumen"] for s in mapa["sectores"])]:
            partes = ("libres", "ocupadas", "reservadas", "prestadas", "fuera_servicio")
            self.assertEqual(sum(resumen[k] for k in partes), resumen["total"])
        dibujadas = [p["estado"] for s in mapa["sectores"] for p in s["plazas"]]
        self.assertEqual(mapa["resumen"]["reservadas"], dibujadas.count("reservada"))

    def test_los_indicadores_dicen_cuantas_estan_bloqueadas(self):
        camas = self._piezas()
        self.assertNotIn("bloqueada", indicadores_de_plazas(self._conteo())[-1]["nota"])

        self._ingresar(self.otra, camas[0])

        self.assertIn("2 bloqueadas por pieza", indicadores_de_plazas(self._conteo())[-1]["nota"])

    def test_pieza_compartida_no_bloquea(self):
        camas = self._piezas(compartidas=True)
        self._ingresar(self.otra, camas[0])

        self._ingresar(self.tercera, camas[1])
        self.assertEqual(self._conteo().bloqueadas, 0)

    def test_cambiar_compartida_libera_las_bloqueadas(self):
        camas = self._piezas()
        self._ingresar(self.otra, camas[0])

        cambiar_compartida(pieza=camas[0].pieza, usuario=self.admin, compartida=True)

        self.assertEqual(self._conteo().bloqueadas, 0)

    def test_la_pantalla_agrupa_por_pieza_y_deja_cambiarla(self):
        camas = self._piezas()
        self.client.force_login(self.admin)

        datos = sectores_con_plazas(self.cis, puede_configurar_plazas=True, usuario=self.admin)
        zona = next(i for i in datos["sectores"] if i["sector"].pk == self.zona.pk)
        self.assertEqual([(g["pieza"].numero, len(g["plazas"])) for g in zona["piezas"]], [(1, 3), (2, 3)])

        pagina = self.client.get(reverse("dispositivos:sectores", args=[self.cis.pk]))
        self.assertContains(pagina, "Pieza 1 · 3 camas · No se comparte")

        url = reverse("dispositivos:pieza_compartida", args=[self.cis.pk, camas[0].pieza_id])
        self.client.post(f"{url}?compartida=1")
        self.assertTrue(Pieza.objects.get(pk=camas[0].pieza_id).compartida)


class ElegirCamasTests(BaseMovimientos):
    def _cama(self, pk, pieza, sector=1):
        return Plaza(pk=pk, sector_id=sector, pieza_id=pieza, codigo=str(pk))

    def test_familia_de_cinco_en_piezas_de_cuatro_usa_dos_piezas(self):
        libres = [self._cama(pieza * 10 + n, pieza) for pieza in (1, 2, 3) for n in range(4)]

        elegidas = elegir_camas(libres, 5)

        self.assertEqual(len(elegidas), 5)
        self.assertEqual(len({c.pieza_id for c in elegidas}), 2)

    def test_si_entra_en_una_usa_la_mas_chica(self):
        libres = [self._cama(n, 1) for n in range(6)] + [self._cama(10 + n, 2) for n in range(3)]

        self.assertEqual({c.pieza_id for c in elegir_camas(libres, 2)}, {2})


class PiezasEnEmergenciaTests(BaseAlojar):
    def setUp(self):
        super().setUp()
        # Las 9 camas del club, en 3 piezas de 3 que no se comparten.
        camas = list(Plaza.objects.filter(sector__dispositivo=self.club).order_by("pk"))
        sector = camas[0].sector
        sector.por_piezas = True
        sector.save(update_fields=["por_piezas"])
        piezas = [Pieza.objects.create(sector=sector, numero=n) for n in (1, 2, 3)]
        for indice, cama in enumerate(camas):
            cama.pieza = piezas[indice // 3]
            cama.save(update_fields=["pieza"])

    def test_la_familia_reserva_piezas_enteras_y_se_aloja(self):
        caso, derivacion = self._aceptado(menores_f=0, menores_m=0, adultos_f=1, adultos_m=4)
        reservas = list(ReservaPlaza.objects.filter(derivacion=derivacion).select_related("plaza"))

        self.assertEqual(len(reservas), 5)
        self.assertEqual(len({r.plaza.pieza_id for r in reservas}), 2)
        # La cama que sobra de la segunda pieza no es para nadie más…
        self.assertEqual(len(camas_libres(self.club)), 3)
        self.assertEqual(resumen_de_llegadas([self.club.pk])[self.club.pk]["plazas_libres"], 3)
        # …pero la familia la puede elegir.
        mapa = plazas_para_caso(self.club, caso, self.guardia)
        self.assertEqual(sum(s["libres"] for s in mapa), 4)

        for orden, reserva in enumerate(reservas, start=1):
            self._confirmar(caso, orden, str(45_000_100 + orden), plaza=reserva.plaza)
        servicio.alojar_familia(caso=caso, usuario=self.guardia)
        self.assertEqual(len(camas_libres(self.club)), 3)

    def test_con_alguien_de_la_familia_derivada_adentro_se_entra_aunque_haya_un_pariente_de_fuera(self):
        caso, derivacion = self._aceptado(menores_f=0, menores_m=0, adultos_f=1, adultos_m=1)
        reservas = list(ReservaPlaza.objects.filter(derivacion=derivacion).select_related("plaza"))
        for orden, reserva in enumerate(reservas, start=1):
            self._confirmar(caso, orden, str(45_000_200 + orden), plaza=reserva.plaza)
        servicio.alojar_familia(caso=caso, usuario=self.guardia)
        pieza_id = reservas[0].plaza.pieza_id
        sobrante = Plaza.objects.filter(pieza_id=pieza_id).exclude(pk__in=[r.plaza_id for r in reservas]).first()
        ajeno = Ciudadano.objects.create(dni="45000299", nombre="Hugo", apellido="Sosa")
        Estadia.objects.create(
            ciudadano=ajeno,
            dispositivo=self.club,
            plaza=sobrante,
            fecha_ingreso=timezone.now(),
            clave_alojamiento=Estadia.clave_para(ajeno),
        )
        # Quien se mueve dentro de la pieza: adentro quedan alguien de su familia y la persona de fuera.
        exigir_pieza_para(reservas[1].plaza, momento=timezone.now(), derivacion_id=derivacion.pk)
