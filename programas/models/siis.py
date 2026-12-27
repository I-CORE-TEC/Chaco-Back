"""Lo que se valida y se envía a SIIS, y las corridas masivas."""

from datetime import timedelta

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

from core.models import TimeStamped
from programas.models.becas import ProgramaSiis
from programas.models.casos import Formulario


class ValidacionSIS(models.Model):
    """Intento inmutable de validación de compatibilidad contra SIIS."""

    class Estado(models.TextChoices):
        OK = "OK", "Compatible"
        RECHAZADO = "RECHAZADO", "Incompatible"
        ERROR = "ERROR", "Error técnico"

    formulario = models.ForeignKey(
        Formulario, on_delete=models.CASCADE, related_name="validaciones_sis", verbose_name="Formulario"
    )
    estado = models.CharField(max_length=15, choices=Estado.choices, db_index=True)
    id_programa = models.PositiveIntegerField(null=True, blank=True)
    # SIIS dejó de exponer el nivel "segmento" y de pedir el sexo: ambos quedan
    # solo para no perder el histórico de las validaciones ya registradas.
    id_segmento = models.PositiveIntegerField(null=True, blank=True)
    documento = models.CharField(max_length=20)
    sexo = models.CharField(max_length=1, blank=True, default="")
    id_consulta = models.UUIDField(null=True, blank=True, db_index=True)
    fecha_validacion = models.DateTimeField(null=True, blank=True)
    codigo_motivo = models.CharField(max_length=100, blank=True)
    motivo = models.TextField(blank=True)
    respuesta = models.JSONField(default=dict, blank=True)
    solicitado_por = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name="validaciones_sis_solicitadas"
    )
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Con dos validaciones en el mismo instante (un reintento inmediato, o
        # un test) `-creado` sola no desempata y el orden queda al azar.
        ordering = ["-creado", "-id"]
        verbose_name = "Validación SIIS"
        verbose_name_plural = "Validaciones SIIS"
        indexes = [
            # PERF-19: «la última validación de este caso» es una subconsulta
            # correlacionada --``WHERE formulario_id = ? ORDER BY creado DESC, id DESC
            # LIMIT 1``-- que corre **por fila** del recorte. Con solo el índice de la
            # clave foránea, el motor junta todas las filas del caso y las ordena; con
            # las tres columnas en orden, lee una sola entrada hacia atrás.
            models.Index(fields=["formulario", "creado", "id"], name="idx_validacionsis_ult"),
        ]

    def __str__(self):
        return f"Formulario #{self.formulario_id} · {self.estado}"

    @property
    def motivo_amigable(self):
        etiquetas = {
            "RECHAZADO_PERSONA_INEXISTENTE": "Rechazado. Persona inexistente en el sistema",
            "BENEFICIO_EXISTENTE": "Rechazado. La persona ya posee un beneficio",
            "RECHAZADO_EMPLEO_PUBLICO_DOCENTE": "Rechazado. Incompatibilidad por empleo público docente",
        }
        if not self.codigo_motivo:
            return ""
        return etiquetas.get(self.codigo_motivo, self.codigo_motivo)


class EnvioSIIS(models.Model):
    """Un intento de alta de un beneficiario en la tabla intermedia de SIIS.

    Hermano de :class:`ValidacionSIS`: un registro por intento. Un intento se
    cierra **una sola vez**, en su estado final: nace ``EN_PROCESO`` antes del
    POST y pasa a ``ENVIADO``, ``RECHAZADO``, ``ERROR`` o ``INCIERTO`` cuando
    SIIS contesta (o cuando no se sabe si contestó). Los demás estados nacen
    cerrados y no se vuelven a tocar.

    ``vigente`` es la pieza que impide el alta doble, que es irreversible porque
    SIIS no tiene baja. Vale ``True`` mientras el caso esté **ocupado** —hay un
    alta hecha (``ENVIADO``), una en vuelo (``EN_PROCESO``) o una de resultado
    desconocido (``INCIERTO``)— y ``NULL`` en el resto. Con el índice único
    ``(formulario, vigente)`` el motor admite todos los ``NULL`` que quiera pero
    un solo ``True`` por caso: es la unicidad condicional que MariaDB no da con
    ``UniqueConstraint(condition=…)`` (``supports_partial_indexes = False``).

    ``clave_persona_plan`` hace lo mismo una fila más arriba, pero entre **casos
    distintos** (SIIS-05): vale ``"<documento>:<id_programa>"`` mientras el envío
    esté vigente y ``NULL`` si no. Dos formularios del mismo DNI en el mismo plan
    no pueden tener los dos un envío vigente, y eso lo decide el motor: la
    comprobación en Python es un check-then-act y con dos procesos a la vez
    dejaba pasar las dos altas.
    """

    class Estado(models.TextChoices):
        EN_PROCESO = "EN_PROCESO", "En proceso"
        ENVIADO = "ENVIADO", "Enviado"
        INCOMPLETO = "INCOMPLETO", "Datos incompletos"
        RECHAZADO = "RECHAZADO", "Rechazado por SIIS"
        ERROR = "ERROR", "Error técnico"
        INCIERTO = "INCIERTO", "Resultado incierto"

    #: Estados que ocupan el caso: mientras haya uno, no se vuelve a llamar a SIIS.
    ESTADOS_VIGENTES = (Estado.EN_PROCESO, Estado.ENVIADO, Estado.INCIERTO)

    #: Pasado este tiempo, un ``EN_PROCESO`` dejó de ser «en vuelo» y es un
    #: proceso muerto entre el POST y el registro: se trata como incierto. Dos
    #: llamadas completas (connect 10 s + read 30 s) más margen.
    EN_PROCESO_VENCE = timedelta(minutes=5)

    #: Código con el que ``conciliar_envios_siis --liberar`` deja un envío que
    #: ECOM confirmó que no llegó. No es un intento fallido: no suma al tope de
    #: reintentos (:func:`~programas.services.proceso_masivo.casos_con_errores_agotados`).
    LIBERADO = "INCIERTO_LIBERADO"

    #: SIIS-05: la misma persona ya se informó en el mismo plan desde otro caso.
    DUPLICADO_LOCAL = "DUPLICADO_LOCAL"

    #: Rechazos que decidió Datañach **sin llamar a SIIS** (``siis_envio._reservar``): la
    #: pantalla no puede decir «Rechazado por SIIS» de un alta que SIIS nunca vio.
    CODIGOS_SIN_LLAMAR_A_SIIS = frozenset({"ALTA_DE_OFICIO", "EXCLUIDO_POR_LISTA", DUPLICADO_LOCAL})

    #: **No es una columna.** Lo marca el servicio en el objeto que devuelve:
    #: ``True`` si este intento lo hizo esta llamada, ``False`` si lo que volvió
    #: es un envío que ya estaba. Lo usa el freno para no contar como falla de
    #: SIIS un caso que simplemente ya estaba tomado.
    recien_intentado = False

    formulario = models.ForeignKey(
        Formulario, on_delete=models.CASCADE, related_name="envios_sis", verbose_name="Formulario"
    )
    estado = models.CharField(max_length=15, choices=Estado.choices, db_index=True)
    siis_id = models.PositiveIntegerField(null=True, blank=True, verbose_name="ID asignado por SIIS")
    id_programa = models.PositiveIntegerField(null=True, blank=True)
    id_funcion = models.PositiveIntegerField(null=True, blank=True)
    documento = models.CharField(max_length=20)
    # DATOS_INCOMPLETOS (local) o el ``error`` del manual: DATOS_INVALIDOS,
    # UNAUTHORIZED, ERROR_BD_LEGACY, ERROR_INTERNO; ERROR_TECNICO para red/catálogo.
    codigo_error = models.CharField(max_length=40, blank=True, default="")
    # ``{campo: [mensajes]}`` de SIIS (400) o ``{campo: motivo}`` local (INCOMPLETO).
    detalles = models.JSONField(default=dict, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    respuesta = models.JSONField(default=dict, blank=True)
    solicitado_por = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name="envios_sis_solicitados"
    )
    # ``True`` mientras el caso esté ocupado; ``NULL`` si no. Nunca ``False``:
    # el índice único cuenta los ``False`` como iguales entre sí y bloquearía el
    # segundo intento fallido del mismo caso.
    vigente = models.BooleanField(null=True, default=None, editable=False)
    # ``"<documento>:<id_programa>"`` mientras el envío esté vigente, NULL si no
    # (o si falta alguno de los dos: sin DNI o sin plan no hay alta que duplicar).
    clave_persona_plan = models.CharField(max_length=40, null=True, blank=True, editable=False)
    # Cuándo se cerró el intento (cuándo contestó SIIS, o cuándo se concilió).
    resuelto_en = models.DateTimeField(null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        # ``-pk`` desempata dos intentos en el mismo segundo (reintento inmediato).
        ordering = ["-creado", "-pk"]
        verbose_name = "Envío a SIIS"
        verbose_name_plural = "Envíos a SIIS"
        constraints = [
            # Sin ``condition``: MariaDB no crea índices parciales
            # (``supports_partial_indexes = False``). Varios NULL en un índice
            # único son legales en MariaDB, MySQL y SQLite, así que la columna
            # nullable emula el índice parcial sin depender de esa capacidad.
            models.UniqueConstraint(fields=["formulario", "vigente"], name="uniq_enviosiis_vigente_caso"),
            # SIIS-05 entre casos distintos. Misma técnica: la columna vale algo
            # solo mientras el envío esté vigente, así que los NULL no estorban.
            models.UniqueConstraint(fields=["clave_persona_plan"], name="uniq_enviosiis_persona_plan"),
        ]
        indexes = [
            # «¿esta persona ya está informada en este plan?», desde cualquier
            # caso y sin pasar por la clave. Sin el índice es un scan por alta.
            models.Index(fields=["documento", "id_programa"], name="idx_enviosiis_doc_plan"),
            # PERF-19: «el último envío de este caso» es una subconsulta correlacionada
            # --``WHERE formulario_id = ? ORDER BY creado DESC, id DESC LIMIT 1``-- que
            # corre por fila del recorte de candidatos. Con las tres columnas en orden
            # el motor lee una sola entrada hacia atrás en vez de ordenar los intentos.
            models.Index(fields=["formulario", "creado", "id"], name="idx_enviosiis_ultimo"),
        ]

    def __str__(self):
        return f"Formulario #{self.formulario_id} · {self.estado}"

    @staticmethod
    def clave_de(documento, id_programa):
        """``"<documento>:<id_programa>"``, o ``None`` si falta alguno.

        Sin DNI o sin plan no hay alta que duplicar —el payload saldría
        incompleto y no llega a SIIS—, así que esas filas quedan fuera del
        índice único en vez de chocar entre ellas.
        """
        documento = str(documento or "").strip()
        if not documento or id_programa is None:
            return None
        return f"{documento}:{id_programa}"[:40]

    def save(self, *args, **kwargs):
        """``vigente`` y ``clave_persona_plan`` se derivan del estado.

        Son invariantes, no datos aparte. Así ningún camino puede crear un
        ``ENVIADO`` que no ocupe el caso —que sería una puerta abierta al alta
        doble— ni un ``RECHAZADO`` que lo bloquee para siempre. Los cierres por
        ``update()`` escriben los tres campos juntos, por la misma razón.
        """
        self.vigente = True if self.estado in self.ESTADOS_VIGENTES else None
        self.clave_persona_plan = self.clave_de(self.documento, self.id_programa) if self.vigente else None
        if "update_fields" in kwargs and kwargs["update_fields"] is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "vigente", "clave_persona_plan"}
        return super().save(*args, **kwargs)

    @property
    def frenado_sin_llamar(self):
        """El rechazo es una regla de Datañach, no una respuesta de SIIS."""
        return self.estado == self.Estado.RECHAZADO and self.codigo_error in self.CODIGOS_SIN_LLAMAR_A_SIIS

    @property
    def estado_visible(self):
        """El rótulo del estado en pantalla, sin atribuirle a SIIS lo que frenó Datañach."""
        return "No informado" if self.frenado_sin_llamar else self.get_estado_display()

    @property
    def reintentable(self):
        """Solo los errores técnicos se reintentan solos; el resto pide corrección.

        Un ``INCIERTO`` **no** es reintentable a propósito: el POST pudo haber
        llegado. Se libera a mano con ``conciliar_envios_siis`` después de
        preguntarle a ECOM si el beneficiario quedó registrado.
        """
        return self.estado == self.Estado.ERROR

    @property
    def incierto(self):
        """No se sabe si SIIS registró el alta: ``INCIERTO`` o un ``EN_PROCESO`` viejo.

        Un ``EN_PROCESO`` que pasó :attr:`EN_PROCESO_VENCE` no es un POST en
        vuelo: es un proceso que murió entre el POST y el registro (gunicorn
        recicla el worker, el pod se reinicia, Ctrl+C a mitad de una corrida).
        """
        if self.estado == self.Estado.INCIERTO:
            return True
        return (
            self.estado == self.Estado.EN_PROCESO
            and self.creado is not None
            and timezone.now() - self.creado > self.EN_PROCESO_VENCE
        )


class AltaIntermediaSIIS(TimeStamped):
    """El alta de un beneficiario guardada acá en vez de mandada a SIIS.

    Es la misma tabla intermedia que tiene SIIS, pero de este lado: el proceso
    masivo arma el payload igual que siempre y, con ``--destino tabla``, lo
    escribe acá sin llamar a la API. Sirve para las dos cosas que se pidieron:
    revisar una corrida entera antes de que SIIS la vea --lo que hoy se hace a
    ojo con un caso de prueba--, y entregarle los datos al organismo para que
    los levante con un proceso propio.

    **Los campos son columnas de verdad, no un JSON.** Un JSON no se consulta
    desde SQL ni se exporta a una planilla, y el punto de esta tabla es que
    alguien la mire: ``WHERE loc_actual = 9`` tiene que poder escribirse.

    ``sincronizado`` es la pieza que evita que algo se quede acá para siempre.
    Una corrida con ``--destino siis`` **primero vacía esta tabla** --manda todo
    lo que tenga el flag en falso-- y recién después sigue con los casos nuevos.
    Al sincronizar se manda **lo guardado**, no un payload recalculado: es lo
    que se revisó. Si entre medio se corrigieron datos, hay que volver a
    guardarlo con ``--destino tabla`` para regenerarlo.

    Una fila por caso: volver a guardarlo pisa la anterior mientras no esté
    sincronizada.
    """

    formulario = models.OneToOneField(
        Formulario, on_delete=models.CASCADE, related_name="alta_intermedia", verbose_name="Formulario"
    )
    # --- Titular ---
    tdoc = models.PositiveSmallIntegerField(verbose_name="Tipo de documento")
    dni = models.PositiveIntegerField(db_index=True)
    cuil_pref = models.PositiveSmallIntegerField(null=True, blank=True)
    cuil_dig = models.PositiveSmallIntegerField(null=True, blank=True)
    apellido = models.CharField(max_length=50, blank=True, default="")
    nombre = models.CharField(max_length=50, blank=True, default="")
    sexo = models.CharField(max_length=1, blank=True, default="")
    est_civil = models.PositiveSmallIntegerField(null=True, blank=True)
    fecha_nacim = models.DateField(null=True, blank=True)
    prov_nacim = models.PositiveSmallIntegerField(null=True, blank=True)
    loc_nacim = models.PositiveSmallIntegerField(null=True, blank=True)
    celular = models.CharField(max_length=10, blank=True, default="")
    correo_electron = models.CharField(max_length=50, blank=True, default="")
    # --- Domicilio ---
    prov_actual = models.PositiveSmallIntegerField(null=True, blank=True)
    loc_actual = models.PositiveSmallIntegerField(null=True, blank=True)
    barrio_actual = models.CharField(max_length=50, blank=True, default="")
    calle_actual = models.CharField(max_length=50, blank=True, default="")
    nro_actual = models.PositiveIntegerField(null=True, blank=True)
    piso_actual = models.PositiveSmallIntegerField(null=True, blank=True)
    dpto_actual = models.CharField(max_length=50, blank=True, default="")
    # --- Programa ---
    id_plan_soc = models.PositiveIntegerField(null=True, blank=True)
    jurid = models.PositiveIntegerField(null=True, blank=True)
    id_fun_x_plan = models.PositiveIntegerField(null=True, blank=True)
    # --- Apoderado: obligatorio solo si el titular es menor ---
    dni_apoderado = models.PositiveIntegerField(null=True, blank=True)
    cuil_pref_apoderado = models.PositiveSmallIntegerField(null=True, blank=True)
    cuil_dig_apoderado = models.PositiveSmallIntegerField(null=True, blank=True)
    apellido_apoderado = models.CharField(max_length=50, blank=True, default="")
    nombre_apoderado = models.CharField(max_length=50, blank=True, default="")
    sexo_apoderado = models.CharField(max_length=1, blank=True, default="")
    fecha_nacim_apoderado = models.DateField(null=True, blank=True)
    # --- Sincronización ---
    sincronizado = models.BooleanField(default=False, db_index=True, verbose_name="Ya se informó a SIIS desde acá")
    sincronizado_en = models.DateTimeField(null=True, blank=True)
    envio = models.ForeignKey(
        "EnvioSIIS",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="altas_intermedias",
        verbose_name="Envío que la sincronizó",
    )
    guardado_por = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="altas_intermedias_guardadas"
    )

    class Meta:
        # Nombre legible desde SQL: el organismo la consulta sin pasar por Django.
        db_table = "siis_tabla_intermedia"
        ordering = ["-creado", "-pk"]
        verbose_name = "Alta en la tabla intermedia"
        verbose_name_plural = "Altas en la tabla intermedia"

    def __str__(self):
        marca = "sincronizada" if self.sincronizado else "pendiente"
        return f"Formulario #{self.formulario_id} · DNI {self.dni} · {marca}"


class CorridaSiis(TimeStamped):
    """Una ejecución masiva del circuito validar → aprobar → informar el alta.

    Es lo que la pantalla lee para mostrar el avance, y lo que impide que se
    lancen dos a la vez. El proceso corre en un hilo del pod; por eso lo que
    importa acá es el **latido**: cuando el pod se recicla no queda nadie para
    escribir que murió, así que la interrupción se deduce de un latido viejo en
    vez de guardarse como estado. Un estado que depende de que lo escriba el
    proceso caído es un estado que nunca se ve.
    """

    class Estado(models.TextChoices):
        EN_CURSO = "EN_CURSO", "En curso"
        TERMINADA = "TERMINADA", "Terminada"
        CANCELADA = "CANCELADA", "Cancelada"
        DETENIDA = "DETENIDA", "Detenida"

    # Sin señal por más de esto, se da por interrumpida. Cinco minutos no es un
    # número redondo: un solo caso son hasta tres llamadas a SIIS —token,
    # compatibilidad y alta—, que desde SIIS-09 tienen un timeout cada una y en
    # el peor caso suman los 55 s del presupuesto de red
    # (``core.integraciones.CADENAS["becas · aprobar un caso"]``; antes de
    # SIIS-09 eran 10 + 30 s cada una, o sea dos minutos justos). Con el umbral
    # en dos minutos, **un** caso lento alcanzaba para que la corrida se
    # declarara muerta a sí misma y la pantalla dejara lanzar otra con el hilo
    # viejo todavía mandando altas (SIIS-03).
    LATIDO_VENCIDO = timedelta(minutes=5)

    programa = models.ForeignKey(ProgramaSiis, on_delete=models.CASCADE, related_name="corridas_siis")
    solicitada_por = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name="corridas_siis_solicitadas"
    )
    total_pedido = models.PositiveIntegerField(verbose_name="Casos a procesar")
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.EN_CURSO, db_index=True)
    latido = models.DateTimeField(null=True, blank=True, verbose_name="Última señal de vida")
    cancelacion_pedida = models.BooleanField(default=False, verbose_name="Se pidió frenar")
    finalizada = models.DateTimeField(null=True, blank=True)
    mensaje = models.TextField(blank=True, default="", verbose_name="Por qué terminó")

    mirados = models.PositiveIntegerField(default=0)
    elegidos = models.PositiveIntegerField(default=0)
    aprobados = models.PositiveIntegerField(default=0)
    lista_espera = models.PositiveIntegerField(default=0)
    # Casos que SIIS declaró incompatibles con el programa. En la pantalla del
    # caso eso es una advertencia y decide el revisor (Cambio 81); en una corrida
    # no hay revisor, así que quedan contados y sin tocar (BEC-11).
    #
    # ``db_default`` además de ``default``: el default de Python lo pone Django al
    # armar el INSERT, y entre la migración y el rollout el pod viejo —que no
    # conoce la columna— manda un INSERT sin ella. Con MariaDB y MySQL en
    # STRICT_TRANS_TABLES eso es un ERROR 1364 contra una columna NOT NULL sin
    # default de base; con el DEFAULT 0 escrito en el esquema, entra.
    incompatibles = models.PositiveIntegerField(default=0, db_default=0, verbose_name="Incompatibles según SIIS")
    altas = models.PositiveIntegerField(default=0)
    incompletos = models.PositiveIntegerField(default=0)
    rechazados = models.PositiveIntegerField(default=0)
    errores = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "Corrida masiva a SIIS"
        verbose_name_plural = "Corridas masivas a SIIS"
        ordering = ["-creado"]

    def __str__(self):
        return f"{self.programa.nombre} · {self.get_estado_display()} · {self.elegidos}/{self.total_pedido}"

    @property
    def interrumpida(self):
        """¿Dice que corre pero hace rato que no da señales?"""
        if self.estado != self.Estado.EN_CURSO:
            return False
        referencia = self.latido or self.creado
        return timezone.now() - referencia > self.LATIDO_VENCIDO

    @property
    def salteados(self):
        """Candidatos que se miraron y se descartaron por datos faltantes."""
        return max(self.mirados - self.elegidos, 0)

    @property
    def progreso(self):
        """Porcentaje 0-100 para la barra de avance."""
        if not self.total_pedido:
            return 0
        return min(int(self.elegidos * 100 / self.total_pedido), 100)

    @classmethod
    def en_curso(cls):
        """La corrida viva, o ``None``.

        Una interrumpida **no** cuenta: no hay nadie ejecutándola, así que no
        puede bloquear el lanzamiento de otra.
        """
        for corrida in cls.objects.filter(estado=cls.Estado.EN_CURSO).order_by("-creado"):
            if not corrida.interrumpida:
                return corrida
        return None
