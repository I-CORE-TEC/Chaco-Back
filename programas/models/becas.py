"""Catálogos y estructura de Becas: tipos de campo, catálogos de SIIS, programa, segmento y cupo."""

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import models

from core.models import TimeStamped
from programas.models.comunes import EliminableMixin, PausableMixin

# ===========================================================================
# Programa Becas (épica #69 / análisis #70)
# ---------------------------------------------------------------------------
# Modelos propios del Programa Becas. Viven junto a los modelos genéricos de
# programas (`Programa`, `InscripcionPrograma`, `DerivacionPrograma`) pero son
# independientes: NO tienen FK al modelo genérico `Programa`. La instancia
# genérica `Programa(codigo="BECAS")` solo se usa para anclar el alcance del
# RBAC (roles de categoría "Programa") y la futura solapa del legajo.
# ===========================================================================


class TipoCampo(models.TextChoices):
    """Tipo de campo de una pregunta global o requisito nativo."""

    STRING = "STRING", "Texto"
    INT = "INT", "Número entero"
    SELECTOR = "SELECTOR", "Selector (una opción)"
    SELECTOR_MULTIPLE = "SELECTOR_MULTIPLE", "Selector múltiple"
    DATE = "DATE", "Fecha"
    ARCHIVO = "ARCHIVO", "Archivo adjunto"
    FIRMA = "FIRMA", "Firma"

    @classmethod
    def selectores(cls):
        """Los tipos que ofrecen opciones para elegir."""
        return (cls.SELECTOR, cls.SELECTOR_MULTIPLE)

    @classmethod
    def con_adjunto(cls):
        """Los tipos cuya respuesta es un archivo que viaja aparte de los datos (Cambio 480).

        La firma es una imagen PNG del trazo: se sube, guarda, reemplaza y muestra como un
        archivo adjunto. Es la **única** regla para decidirlo; preguntar ``tipo == "ARCHIVO"``
        en otro lado dejaría la firma afuera en esa pantalla sin que nada falle.
        """
        return (cls.ARCHIVO, cls.FIRMA)


class PresentacionCampo(models.TextChoices):
    """Cómo se le muestra al ciudadano un campo de tipo selector (Cambio 56).

    Es solo presentación: no cambia el dato guardado ni las opciones válidas, y
    los tipos que no son selector la ignoran (se normaliza a ``LISTA``). Con
    listas largas —nivel educativo, localidades— la lista completa obliga a
    barrer decenas de opciones; el buscador filtra al tipear y deja lo elegido
    a la vista en píldoras.
    """

    LISTA = "LISTA", "Lista de opciones"
    BUSCADOR = "BUSCADOR", "Buscador con píldoras"


class CanalFormulario(models.TextChoices):
    """En qué canal se pide un requisito o un grupo (Cambio 58, D14).

    Hay preguntas que solo tienen sentido con el territorial adelante (foto del
    DNI físico) o solo en el link. Vive donde vive el obligatorio: en el
    catálogo para los requisitos, en el diseño para los campos propios.
    """

    AMBOS = "ambos", "Ambos canales"
    APP = "app", "Solo app de campo"
    LINK = "link", "Solo link público"

    @classmethod
    def del_relevamiento(cls, relevamiento):
        return cls.LINK if relevamiento.es_publico else cls.APP


class OrigenRequisito(models.TextChoices):
    """De dónde sale y a dónde va la respuesta de un requisito general (Cambio 58, RN-4).

    - ``PREGUNTA``: lo de siempre, la respuesta va al caso.
    - ``LEGAJO``: vinculado a un campo del ciudadano que se inscribe; el tipo y
      las opciones los dicta el legajo, la respuesta se vuelca a la ficha.
    - ``PERSONA_VINCULADA``: campo de otra persona (el apoderado), resuelta por
      DNI a su propio legajo.
    """

    PREGUNTA = "pregunta", "Pregunta"
    LEGAJO = "legajo", "Campo del legajo de la persona"
    PERSONA_VINCULADA = "persona_vinculada", "Campo del apoderado (persona vinculada)"


# Campos del legajo que un requisito general puede vincular. El tipo y las
# opciones salen de acá, no del operador (RN-4). ``identidad`` marca los que
# vienen precargados y en solo lectura cuando la identidad está validada, no
# se desactivan y no se pueden hacer opcionales; ``solo_lectura`` los que la
# persona nunca edita (el DNI es la identificación del paso 1).
VINCULOS_LEGAJO = {
    "nombre": {"etiqueta": "Nombre", "tipo": TipoCampo.STRING, "opciones": None, "identidad": True},
    "apellido": {"etiqueta": "Apellido", "tipo": TipoCampo.STRING, "opciones": None, "identidad": True},
    "dni": {"etiqueta": "DNI", "tipo": TipoCampo.STRING, "opciones": None, "identidad": True, "solo_lectura": True},
    "fecha_nacimiento": {
        "etiqueta": "Fecha de nacimiento",
        "tipo": TipoCampo.DATE,
        "opciones": None,
        "identidad": True,
    },
    "genero": {"etiqueta": "Sexo", "tipo": TipoCampo.SELECTOR, "opciones": ["F", "M"], "identidad": True},
    "telefono": {"etiqueta": "Celular", "tipo": TipoCampo.STRING, "opciones": None},
    "email": {"etiqueta": "Correo electrónico", "tipo": TipoCampo.STRING, "opciones": None},
}


class CatalogoSiisLocal(TimeStamped):
    """Lo último que SIIS devolvió para un catálogo maestro, guardado de este lado.

    **Por qué una tabla y no la caché (SIIS-09, ronda 2).** ``armar_payload``
    resuelve estado civil, provincia y localidad contra los catálogos de SIIS, y
    los pedía por HTTP cuando la caché estaba fría. Eso pasa dentro del request
    de «Aprobar», que ya encadena token + compatibilidad + alta + correo: 55 s de
    los 55 que aguanta nginx (``core.integraciones.CADENAS``). Tres GET más eran
    45 s que no entran en ningún presupuesto, así que la llamada tenía que salir
    del request, no declararse.

    La caché sola no alcanza para sacarla: es Redis **solo** en ``prd``
    (``settings.py``), y en el resto de los ambientes es LocMem por proceso, que
    se vacía con cada reciclado de worker de gunicorn (``--max-requests 1000``).
    Una tabla la comparten todos los procesos, sobrevive a los reinicios y no
    depende de que haya Redis. La caché se conserva arriba, con su TTL de un día,
    para no ir a la base en cada caso del masivo.

    La escribe cualquier lectura exitosa del catálogo (comandos, masivo,
    pantallas de configuración) y, todas las noches, el CronJob de
    ``sincronizar_programas_siis``. El request solo lee.
    """

    nombre = models.CharField(max_length=40, unique=True, verbose_name="Catálogo")
    items = models.JSONField(default=list, verbose_name="Ítems normalizados")

    class Meta:
        verbose_name = "Catálogo maestro de SIIS"
        verbose_name_plural = "Catálogos maestros de SIIS"
        ordering = ["nombre"]

    def __str__(self):
        return f"{self.nombre} ({len(self.items or [])} ítems)"


class ProvinciaSiis(TimeStamped):
    """Provincia del catálogo de SIIS, con **su** id y **su** nombre.

    Cambio 85: el catálogo vive acá y no se pide a la API. Medido contra los
    6.395 casos de testing, el servicio no devolvía localidades que el organismo
    sí tiene en su padrón —«Juan José Castelli», provincia 1, localidad 64, daba
    sin coincidencia—, así que depender de él dejaba casos sin poder informar por
    un problema que no era del dato.

    No reemplaza a ``core.Provincia``: esa es la geografía del sistema (legajos,
    portal) y tiene otra granularidad. Esta tabla es el espejo del catálogo
    externo, y existe para traducir un nombre a los ids que SIIS espera.
    """

    siis_id = models.PositiveIntegerField(unique=True, verbose_name="Id. en SIIS")
    nombre = models.CharField(max_length=200, verbose_name="Nombre en SIIS")
    # ``clave_nombre`` del nombre: sin acentos, minúsculas, un solo espacio. Es
    # por lo que se busca, y se guarda para que el cruce sea un índice y no un
    # recorrido de la tabla entera por cada caso.
    clave = models.CharField(max_length=200, db_index=True, verbose_name="Clave de búsqueda")

    class Meta:
        verbose_name = "Provincia de SIIS"
        verbose_name_plural = "Provincias de SIIS"
        ordering = ["nombre"]

    def __str__(self):
        return f"{self.nombre} (#{self.siis_id})"


class LocalidadSiis(TimeStamped):
    """Localidad del catálogo de SIIS.

    El id **no es único**: viene numerado dentro de cada provincia (1/1 es
    Resistencia y 2/1 es Corrientes Capital), igual que lo espera el payload,
    que manda ``prov_actual`` y ``loc_actual`` juntos.
    """

    provincia = models.ForeignKey(ProvinciaSiis, on_delete=models.CASCADE, related_name="localidades")
    siis_id = models.PositiveIntegerField(verbose_name="Id. en SIIS (dentro de la provincia)")
    nombre = models.CharField(max_length=200, verbose_name="Nombre en SIIS")
    clave = models.CharField(max_length=200, db_index=True, verbose_name="Clave de búsqueda")

    class Meta:
        verbose_name = "Localidad de SIIS"
        verbose_name_plural = "Localidades de SIIS"
        ordering = ["provincia__nombre", "nombre"]
        constraints = [
            models.UniqueConstraint(fields=["provincia", "siis_id"], name="uniq_localidad_siis_provincia_id")
        ]

    def __str__(self):
        return f"{self.nombre} ({self.provincia.nombre} #{self.siis_id})"


class AliasLocalidadSiis(TimeStamped):
    """Cómo se escribió una localidad en el relevamiento y a cuál de SIIS equivale.

    El territorial escribe a mano y el catálogo exige el nombre exacto: «Sáenz
    Peña» es «PRESIDENCIA ROQUE SAENZ PEÑA» y «Castelli» es «JUAN JOSE
    CASTELLI». En vez de reescribir la respuesta del ciudadano —que es el dato
    que se relevó— se traduce al momento de armar el payload.

    ``localidad`` vacía marca la equivalencia como **pendiente de decisión**:
    sirve para dejar anotado que alguien ya miró ese nombre y que todavía no hay
    respuesta, sin que el sistema invente una. Es el caso de «San Fernando» o
    «Comandante Fernández», que son departamentos y no localidades: elegirles
    una cabecera es una decisión del organismo, no del código.
    """

    provincia = models.ForeignKey(ProvinciaSiis, on_delete=models.CASCADE, related_name="alias_localidades")
    clave = models.CharField(max_length=200, db_index=True, verbose_name="Clave del texto cargado")
    texto = models.CharField(max_length=200, verbose_name="Tal como se cargó")
    localidad = models.ForeignKey(
        LocalidadSiis,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="alias",
        verbose_name="Localidad de SIIS equivalente",
        help_text="Vacío: se revisó y no hay equivalencia; el caso se corrige a mano.",
    )
    nota = models.CharField(max_length=300, blank=True, default="", verbose_name="Por qué")

    class Meta:
        verbose_name = "Equivalencia de localidad"
        verbose_name_plural = "Equivalencias de localidad"
        ordering = ["provincia__nombre", "texto"]
        constraints = [models.UniqueConstraint(fields=["provincia", "clave"], name="uniq_alias_localidad_provincia")]

    def __str__(self):
        destino = self.localidad.nombre if self.localidad_id else "sin equivalencia"
        return f"{self.texto} → {destino}"


def _entero_o_none(valor):
    """Entero de un dato del catálogo de SIIS, que puede venir como texto o vacío."""
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


class ProgramaSiis(EliminableMixin, PausableMixin, TimeStamped):
    """Programa del catálogo SIIS: nivel superior de Becas.

    Programa (SIIS) → Segmento → Subsegmento. El nombre se toma tal cual del
    catálogo y el detalle se congela al vincular: es la referencia contra la
    que se compara el estado que después informa SIIS. Un programa que deja de
    estar vigente —o se pausa a mano— bloquea en cascada todos sus segmentos.

    Un programa puede no validar con SIIS (``siis_programa_id`` nulo, ver
    ``valida_siis``): el nombre es el que se escribió a mano, no se copia nada
    de SIIS y sus casos se revisan sin la consulta de compatibilidad.
    """

    class EstadoSiis(models.TextChoices):
        ACTIVO = "ACTIVO", "Activo"
        INACTIVO = "INACTIVO", "Inactivo"
        DESCONOCIDO = "DESCONOCIDO", "Desconocido"

    # Estados de SIIS que dejan el programa (y sus segmentos) fuera de operación.
    ESTADOS_SIIS_BLOQUEANTES = (EstadoSiis.INACTIVO, EstadoSiis.DESCONOCIDO)

    nombre = models.CharField(max_length=200, verbose_name="Nombre")
    # Nulo = el programa no valida con SIIS. UNIQUE admite varios NULL en MySQL,
    # MariaDB y SQLite.
    siis_programa_id = models.PositiveIntegerField(
        unique=True, null=True, blank=True, verbose_name="ID de programa SIIS"
    )
    # Foto del programa al momento de vincularlo: es la referencia contra la que
    # se compara después, y lo que muestra el detalle informativo.
    siis_programa_datos = models.JSONField(default=dict, blank=True, verbose_name="Detalle del programa SIIS")
    siis_programa_estado = models.CharField(
        max_length=20,
        blank=True,
        default="",
        db_index=True,
        choices=EstadoSiis.choices,
        verbose_name="Estado actual del programa en SIIS",
    )
    siis_vinculado_en = models.DateTimeField(null=True, blank=True, verbose_name="Programa SIIS vinculado el")
    siis_verificado_en = models.DateTimeField(null=True, blank=True, verbose_name="Última verificación con SIIS")
    # --- Identificadores del alta de beneficiarios (Cambio 82) ---
    # Los tres viajan en el payload de alta. El default de cada uno lo trae la
    # API —``siis_programa_id`` y ``siis_programa_datos`` son la foto del
    # catálogo al vincular—, pero los tres se pueden pisar a mano: si SIIS no
    # reconoce el programa, el catálogo no da ninguna salida y la convocatoria
    # queda sin poder informar a nadie. Pisar uno no es gratis: la pantalla lo
    # marca con una alerta y las propiedades ``*_pisado`` son las que la
    # alimentan.
    #
    # ``siis_id_plan_soc`` es un *override* aparte y no el propio
    # ``siis_programa_id`` a propósito: ese sigue siendo la clave contra la que
    # ``sincronizar_programas_siis`` busca en el catálogo. Escribirle un id que
    # el catálogo no tiene lo dejaría en DESCONOCIDO y bloquearía el programa
    # entero junto con sus segmentos.
    siis_id_plan_soc = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="Id. de plan social en SIIS",
        help_text="Viaja como «id_plan_soc». Vacío, se usa el id del programa que trajo la API.",
    )
    siis_jurid = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="Id. de jurisdicción en SIIS",
        help_text="Viaja como «jurid». Vacío, se usa la que informó SIIS al vincular el programa.",
    )
    # Función/nivel dentro del programa, del catálogo
    # ``GET /api/v1/auth/catalogos/funciones?id_programa=``. Viaja en
    # ``id_fun_x_plan``; sin ella el envío queda incompleto.
    siis_funcion_id = models.PositiveIntegerField(
        null=True, blank=True, verbose_name="Función SIIS para el alta de beneficiarios"
    )
    siis_funcion_nombre = models.CharField(
        max_length=200, blank=True, default="", verbose_name="Nombre de la función SIIS"
    )

    class Meta:
        verbose_name = "Programa SIIS"
        verbose_name_plural = "Programas SIIS"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre

    @property
    def valida_siis(self):
        """¿El programa se vincula con SIIS? Única fuente de la regla."""
        return self.siis_programa_id is not None

    @property
    def siis_programa_nombre(self):
        return (self.siis_programa_datos or {}).get("nombre") or self.nombre

    @property
    def siis_id_plan_soc_efectivo(self):
        """Id de plan social que realmente viaja a SIIS: el pisado o el de la API."""
        return self.siis_id_plan_soc or self.siis_programa_id

    @property
    def siis_id_plan_soc_pisado(self):
        """¿Se está mandando un plan distinto del que trajo la API?"""
        return bool(self.siis_id_plan_soc) and self.siis_id_plan_soc != self.siis_programa_id

    @property
    def siis_jurid_api(self):
        """Jurisdicción según la foto del catálogo; ``None`` si SIIS no la informó."""
        return _entero_o_none((self.siis_programa_datos or {}).get("jurisdiccion_id"))

    @property
    def siis_jurid_efectivo(self):
        return self.siis_jurid or self.siis_jurid_api

    @property
    def siis_jurid_pisado(self):
        api = self.siis_jurid_api
        return bool(self.siis_jurid) and api is not None and self.siis_jurid != api

    @property
    def siis_bloqueado(self):
        """¿SIIS dejó de tener vigente el programa?"""
        if not self.valida_siis:
            return False
        return self.siis_programa_estado in self.ESTADOS_SIIS_BLOQUEANTES

    @property
    def siis_motivo_bloqueo(self):
        if not self.valida_siis or not self.siis_bloqueado:
            return ""
        referencia = self.siis_programa_nombre or f"#{self.siis_programa_id}"
        if self.siis_programa_estado == self.EstadoSiis.INACTIVO:
            return f"El programa «{referencia}» pasó a INACTIVO en SIIS."
        return f"SIIS ya no informa el programa «{referencia}»."

    @property
    def pausa_efectiva(self):
        """Solo la pausa manual.

        El estado en SIIS (``siis_bloqueado``) ya no pausa nada: es informativo y
        frena únicamente el alta en SIIS / el proceso masivo (decisión del PM,
        21-oct-2026).
        """
        return self if self.pausado else None


class Segmento(EliminableMixin, PausableMixin, TimeStamped):
    """Sub-modalidad de la beca con cupo y requisitos nativos propios (§6.2).

    Pertenece a un programa SIIS (Programa → Segmento → Subsegmento). El nombre
    es local: lo pone el operador, ya no se toma del catálogo.
    """

    # Nulo solo por datos históricos anteriores al nivel Programa; el alta lo
    # exige siempre (blank=False) y el vínculo con SIIS vive en el programa.
    programa = models.ForeignKey(
        ProgramaSiis,
        on_delete=models.PROTECT,
        null=True,
        blank=False,
        related_name="segmentos",
        verbose_name="Programa",
    )
    nombre = models.CharField(max_length=200, verbose_name="Nombre")
    descripcion = models.TextField(blank=True, verbose_name="Descripción")
    cupo_maximo = models.PositiveIntegerField(verbose_name="Cupo máximo")
    requiere_gps = models.BooleanField(
        default=False,
        verbose_name="Requiere geolocalización GPS",
        help_text="Si está activo, el formulario del territorial pide lat/lng.",
    )
    activo = models.BooleanField(default=True, db_index=True, verbose_name="Activo")
    # Cambio 82: la jurisdicción y la función que el alta de beneficiarios manda
    # a SIIS, cargadas a mano por segmento. Antes salían solo del programa
    # vinculado (Cambio 73) y eso dejaba sin salida a una convocatoria cuyo
    # programa el servicio no reconoce: no había dónde corregirlas y el catálogo
    # de funciones venía vacío. Vacías, siguen saliendo del programa.
    #
    # El identificador del plan (``id_plan_soc``) **no** está acá a propósito:
    # es uno solo por programa, así que se pisa allá (``ProgramaSiis``), donde
    # además se puede contrastar contra el id que trajo la API y avisar cuando
    # difiere. Repetirlo por segmento solo multiplicaría dónde mirar.
    siis_jurid = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="Id. de jurisdicción en SIIS",
        help_text="Viaja como «jurid». Vacío, se usa la jurisdicción que informó SIIS al vincular el programa.",
    )
    siis_id_fun_x_plan = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="Id. de función por plan en SIIS",
        help_text="Viaja como «id_fun_x_plan». Vacío, se usa la función configurada en el programa.",
    )

    class Meta:
        verbose_name = "Segmento"
        verbose_name_plural = "Segmentos"
        ordering = ["nombre"]
        constraints = [models.UniqueConstraint(fields=["programa", "nombre"], name="uniq_segmento_programa_nombre")]

    def __str__(self):
        return self.nombre

    MENSAJE_NOMBRE_DE_ELIMINADO = "Ya hay un segmento eliminado con este nombre en el programa. Usá otro nombre."

    @classmethod
    def nombre_de_eliminado(cls, programa_id, nombre, excluir_pk=None):
        """¿``nombre`` lo ocupa un segmento **eliminado** del programa?

        ``uniq_segmento_programa_nombre`` cuenta también las filas eliminadas, que el
        manager por defecto no ve: sin esta pregunta el alta o el renombre pasaban la
        validación y morían en un ``IntegrityError`` (500). La aplica solo
        ``validate_constraints``, que los dos forms de segmento ya corren al validar.
        """
        if not programa_id or not nombre:
            return False
        return (
            cls.todos.filter(programa_id=programa_id, nombre=nombre, eliminado_en__isnull=False)
            .exclude(pk=excluir_pk)
            .exists()
        )

    def validate_constraints(self, exclude=None):
        super().validate_constraints(exclude=exclude)
        if exclude and "nombre" in exclude:
            return
        # ``programa`` puede venir en ``exclude`` (el form de edición no lo trae) y la
        # instancia igual lo tiene: se mira la instancia, no el form.
        if self.nombre_de_eliminado(self.programa_id, self.nombre, excluir_pk=self.pk):
            raise ValidationError({"nombre": self.MENSAJE_NOMBRE_DE_ELIMINADO})

    def clean(self):
        super().clean()
        if not self.pk:
            return
        # El subsegmento es local: ya no espeja un segmento SIIS, así que cambiar
        # el programa SIIS del segmento no invalida los subsegmentos existentes.
        distribuido = self.subsegmentos.aggregate(t=models.Sum("cupo_maximo"))["t"] or 0
        if self.cupo_maximo is not None and self.cupo_maximo < distribuido:
            raise ValidationError(
                {"cupo_maximo": f"El cupo no puede ser menor que los {distribuido} ya distribuidos en subsegmentos."}
            )
        # BEC-07: los lugares ocupados se **cuentan**, no se leen de `CupoSegmento`.
        # `cupo_ocupado` es una columna que nadie mantiene (`get_cupo_stats` cuenta
        # los APROBADO en vivo justamente por eso, #72): quedaba en 0 y dejaba bajar
        # el cupo máximo por debajo de los beneficiarios reales. A partir de ahí el
        # cupo disponible es negativo, toda aprobación cae en lista de espera y nadie
        # entiende por qué. El import es local para no cerrar el ciclo
        # `models` → `services.cupo` → `models`.
        from programas.services.cupo import get_cupo_stats

        ocupado = get_cupo_stats(self)["cupo_ocupado"]
        if self.cupo_maximo is not None and self.cupo_maximo < ocupado:
            raise ValidationError(
                {
                    "cupo_maximo": (
                        f"El cupo no puede ser menor que los {ocupado} beneficiarios ya aprobados "
                        f"en este segmento. Para reducirlo, primero hay que dar de baja los que sobren."
                    )
                }
            )

    @property
    def pausa_efectiva(self):
        """Pausa manual propia o, si no, la que baja del programa (manual o SIIS)."""
        if self.pausado:
            return self
        return self.programa.pausa_efectiva if self.programa_id else None

    @property
    def tiene_subsegmentos(self):
        return self.subsegmentos.exists()

    @property
    def cupo_distribuido(self):
        """Suma de cupos de los subsegmentos (0 si no tiene)."""
        return self.subsegmentos.aggregate(t=models.Sum("cupo_maximo"))["t"] or 0

    @property
    def cupo_sin_distribuir(self):
        """Cupo del segmento aún no repartido entre sus subsegmentos.

        **No** son los lugares libres: eso es ``get_cupo_stats(segmento)["cupo_disponible"]``
        (RED-49). Un segmento de 10 con 7 repartidos y 6 aprobados tiene 3 sin
        distribuir y 4 libres. Esta property la miran la pantalla de configuración
        del segmento y el alta de subsegmentos; la de cupo mira la otra.
        """
        return self.cupo_maximo - self.cupo_distribuido

    @property
    def cupo_maximo_efectivo(self):
        """Cupo total del segmento (referencia para CupoSegmento)."""
        return self.cupo_maximo


class Subsegmento(EliminableMixin, PausableMixin, TimeStamped):
    """Nivel opcional dentro de un segmento, con cupo propio (RN-35/40).

    **`cupo_maximo` es una referencia de distribución, no un tope duro** (BEC-05,
    decisión D-B05 del cliente). Lo único que valida es RN-40: la suma de los
    subsegmentos no puede pasarse del cupo del segmento (`Segmento.clean`). Quien
    decide si un caso se aprueba o cae en lista de espera es
    `services.cupo.get_cupo_stats`, que cuenta **por segmento**: un subsegmento
    puede terminar con más aprobados que su cupo mientras al segmento le quede
    lugar, y eso es lo esperado.

    Si alguna vez pasa a ser tope duro, el cambio no es poner una validación en el
    alta: hay que contar los APROBADO de las convocatorias del subsegmento y
    devolver `min(disponible_segmento, disponible_subsegmento)` bajo el mismo lock
    del segmento, o dos aprobaciones en paralelo se lo saltean igual.
    """

    segmento = models.ForeignKey(
        Segmento,
        on_delete=models.CASCADE,
        related_name="subsegmentos",
        verbose_name="Segmento",
    )
    nombre = models.CharField(max_length=200, verbose_name="Nombre")
    descripcion = models.TextField(blank=True, verbose_name="Descripción")
    cupo_maximo = models.PositiveIntegerField(verbose_name="Cupo máximo")
    # Un solo referente por subsegmento: asignarlo reemplaza al anterior. Un
    # mismo Coordinador Regional puede tener varios subsegmentos a cargo.
    referente = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subsegmentos_a_cargo",
        verbose_name="Referente asignado",
    )

    class Meta:
        verbose_name = "Subsegmento"
        verbose_name_plural = "Subsegmentos"
        ordering = ["segmento", "nombre"]
        unique_together = [["segmento", "nombre"]]

    def __str__(self):
        return f"{self.segmento.nombre} / {self.nombre}"

    @property
    def pausa_efectiva(self):
        return self if self.pausado else self.segmento.pausa_efectiva

    def clean(self):
        """RN-40: sum(hermanos.cupo_maximo) + nuevo_cupo <= segmento.cupo_maximo."""
        super().clean()
        if self.segmento_id and self.cupo_maximo is not None:
            hermanos = Subsegmento.objects.filter(segmento_id=self.segmento_id)
            if self.pk:
                hermanos = hermanos.exclude(pk=self.pk)
            suma = hermanos.aggregate(t=models.Sum("cupo_maximo"))["t"] or 0
            tope = self.segmento.cupo_maximo
            if suma + self.cupo_maximo > tope:
                disponible = max(tope - suma, 0)
                raise ValidationError(
                    f"El cupo del subsegmento ({self.cupo_maximo}) más los existentes "
                    f"({suma}) supera el cupo del segmento ({tope}). "
                    f"Máximo disponible: {disponible}."
                )


class CupoSegmento(TimeStamped):
    """Contador de cupo ocupado por segmento. La ocupación efectiva (post-SIIS)
    queda fuera del alcance de esta versión; el modelo es la estructura base."""

    segmento = models.OneToOneField(
        Segmento,
        on_delete=models.CASCADE,
        related_name="cupo",
        verbose_name="Segmento",
    )
    cupo_ocupado = models.PositiveIntegerField(default=0, verbose_name="Cupo ocupado")

    class Meta:
        verbose_name = "Cupo de Segmento"
        verbose_name_plural = "Cupos de Segmentos"
        constraints = [
            models.CheckConstraint(
                check=models.Q(cupo_ocupado__gte=0),
                name="cupo_segmento_ocupado_no_negativo",
            ),
        ]

    def __str__(self):
        return f"{self.segmento.nombre}: {self.cupo_ocupado}/{self.cupo_maximo_efectivo}"

    @property
    def cupo_maximo_efectivo(self):
        return self.segmento.cupo_maximo_efectivo

    def clean(self):
        super().clean()
        if self.segmento_id and self.cupo_ocupado > self.cupo_maximo_efectivo:
            raise ValidationError(
                f"El cupo ocupado ({self.cupo_ocupado}) no puede superar el cupo "
                f"máximo del segmento ({self.cupo_maximo_efectivo})."
            )
