"""El caso de Becas: asignaciones, formulario, adjuntos, trazas y lista de espera."""

from django.contrib.auth.models import User
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.utils import timezone

from core.models import TimeStamped
from legajos.models import Ciudadano
from programas.models.becas import Segmento
from programas.models.comunes import ruta_adjunto_becas
from programas.models.convocatorias import Relevamiento
from programas.models.requisitos import PreguntaGlobal, RequisitoNativo


class AsignacionCoordinador(TimeStamped):
    """Asignación de un coordinador a un segmento (alcance fino del rol)."""

    segmento = models.ForeignKey(
        Segmento,
        on_delete=models.CASCADE,
        related_name="asignaciones_coordinador",
        verbose_name="Segmento",
    )
    coordinador = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="segmentos_coordinados",
        verbose_name="Coordinador",
    )
    activo = models.BooleanField(default=True, db_index=True, verbose_name="Activo")
    fecha_asignacion = models.DateField(default=timezone.localdate, editable=False, verbose_name="Fecha de asignación")

    class Meta:
        verbose_name = "Asignación de coordinador"
        verbose_name_plural = "Asignaciones de coordinadores"
        unique_together = [["segmento", "coordinador"]]
        ordering = ["segmento", "coordinador"]

    def __str__(self):
        return f"{self.coordinador} → {self.segmento.nombre}"


class AsignacionReferente(TimeStamped):
    """Un Referente depende de un Coordinador del segmento."""

    referente = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="asignacion_referente", verbose_name="Referente"
    )
    coordinador = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="referentes_asignados", verbose_name="Coordinador"
    )
    fecha_asignacion = models.DateField(default=timezone.localdate, editable=False, verbose_name="Fecha de asignación")

    class Meta:
        verbose_name = "Asignación de referente"
        verbose_name_plural = "Asignaciones de referentes"
        ordering = ["coordinador", "referente"]

    def __str__(self):
        return f"{self.referente} → {self.coordinador}"


class AsignacionTerritorial(TimeStamped):
    """Asignación de un territorial a un segmento (un territorial puede tener varios).

    Se crea/edita desde el ABM de Usuarios (obligatoria al asignar un rol con
    capacidad ``becas.campo``); el detalle del segmento solo la muestra. Acota
    qué territoriales pueden recibir relevamientos de cada convocatoria (el
    relevamiento hereda el segmento de su convocatoria).

    Segmento dueño: de los segmentos de un territorial, el de la asignación más
    antigua (menor pk). Solo el gestor del segmento dueño administra la cuenta
    (credenciales, datos personales, roles); cualquier gestor con alguno de sus
    segmentos lo ve y agrega o quita los suyos.
    """

    segmento = models.ForeignKey(
        Segmento,
        on_delete=models.CASCADE,
        related_name="asignaciones_territorial",
        verbose_name="Segmento",
    )
    territorial = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="segmentos_territoriales",
        verbose_name="Territorial",
    )
    asignado_por = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="Asignado por",
    )
    fecha_asignacion = models.DateField(default=timezone.localdate, editable=False, verbose_name="Fecha de asignación")

    class Meta:
        verbose_name = "Asignación de territorial"
        verbose_name_plural = "Asignaciones de territoriales"
        ordering = ["segmento", "territorial"]
        constraints = [
            models.UniqueConstraint(fields=["segmento", "territorial"], name="uniq_asignacion_territorial_segmento"),
        ]

    def __str__(self):
        return f"{self.territorial} → {self.segmento.nombre}"


class Formulario(TimeStamped):
    """Una persona relevada (1 por relevamiento). Llega del territorial y el
    backoffice lo revisa (aprobado/rechazado). Cada formulario ocupa un lugar
    del cupo del relevamiento; en el link público, salvo que esté rechazado
    (``Relevamiento.lugares_ocupados``)."""

    class Estado(models.TextChoices):
        ENVIADO = "ENVIADO", "Enviado"
        APROBADO = "APROBADO", "Aprobado"
        RECHAZADO = "RECHAZADO", "Rechazado"
        BAJA = "BAJA", "Dado de baja"

    relevamiento = models.ForeignKey(
        Relevamiento,
        on_delete=models.CASCADE,
        related_name="formularios",
        verbose_name="Relevamiento",
    )
    numero = models.PositiveIntegerField(editable=False, verbose_name="Número dentro del relevamiento")
    ciudadano = models.ForeignKey(
        Ciudadano,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="formularios_becas",
        verbose_name="Ciudadano",
    )
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.ENVIADO,
        db_index=True,
        verbose_name="Estado",
    )
    client_uuid = models.UUIDField(
        null=True,
        blank=True,
        unique=True,
        editable=False,
        verbose_name="Identificador de captura mobile",
    )
    capturado_en = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
        verbose_name="Fecha de captura en el dispositivo",
    )
    # G1-04: la captura se hizo dentro del período pero el teléfono recién pudo
    # sincronizarla después de que el relevamiento cerró (la gracia de D-G04).
    # El caso entra igual —tirarlo es tirar trabajo de campo ya hecho— y la
    # revisión lo ve marcado, que es la diferencia con no enterarse nunca.
    # ``db_default`` y no solo ``default``: con el esquema adelantado y el código
    # viejo todavía atendiendo (rolling), el INSERT del ORM anterior omite la
    # columna y MariaDB con STRICT_TRANS_TABLES rechazaría el alta entera.
    sincronizado_tarde = models.BooleanField(
        default=False,
        db_default=False,
        verbose_name="Sincronizado después del cierre del período",
    )
    # G1-16: la versión del diseño que el teléfono tenía delante cuando capturó.
    # La foto de la definición (``definicion``) se guarda recién al sincronizar,
    # que puede ser días después: si alguien editó el formulario en el medio, el
    # caso queda interpretado con un diseño que la persona nunca vio. El dato es
    # **opcional** —la app instalada no lo manda y sigue funcionando igual— y,
    # cuando viene y no coincide, la diferencia queda en ``observaciones_carga``.
    #
    # ``IntegerField`` + validador y **no** ``PositiveIntegerField``: en MySQL 8
    # Django escribe el positivo como ``CHECK (... >= 0)`` y un ``ADD COLUMN`` con
    # CHECK no admite ``ALGORITHM=INSTANT`` (error 1845, medido en ``mysql:8.0``):
    # reescribiría ``programas_formulario`` entera con la tabla bloqueada. El
    # mínimo lo sostienen el validador y el ``min_value`` del serializer.
    version_capturada = models.IntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        verbose_name="Versión del formulario con la que se capturó",
    )
    # G1-05: lo que el servidor encontró mal en una carga de la app y no alcanza
    # para rechazarla (una obligatoria sin responder, un valor fuera de las
    # opciones del campo, el GPS que el segmento pedía). Una línea por
    # observación; nulo = nada que observar. Se escribe solo desde la API de
    # campo y se lee en la revisión.
    observaciones_carga = models.TextField(
        null=True,
        blank=True,
        verbose_name="Observaciones de la carga",
    )
    motivo_rechazo = models.TextField(blank=True, verbose_name="Motivo de rechazo")
    conflicto_duplicado = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name="Posible DNI duplicado pendiente de revisión",
    )
    conflicto_resuelto = models.BooleanField(default=False, verbose_name="Conflicto de DNI resuelto")
    duplicado_de = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cargas_en_conflicto",
        verbose_name="Formulario previo con el mismo DNI",
    )
    validado_renaper = models.BooleanField(default=False, verbose_name="Validado RENAPER")

    class OrigenValidacion(models.TextChoices):
        """De dónde salió la validación de identidad (Cambio 57). Vacío = sin validar."""

        PERSONAS = "personas", "Base de Personas"
        PADRON = "padron", "Padrón de la convocatoria"
        SCAN = "scan", "Escaneo del DNI"
        FORZADA = "forzada", "Validación manual"

    # Acompaña a ``validado_renaper``: el flag dice *si* está validada y este
    # campo *por quién*. Un caso validado por padrón nunca se lee como si lo
    # hubiera devuelto Base de Personas.
    origen_validacion = models.CharField(
        max_length=10,
        choices=OrigenValidacion.choices,
        blank=True,
        default="",
        verbose_name="Origen de la validación de identidad",
    )
    # Salida de emergencia cuando Base de Personas no puede validar a alguien
    # que sí existe (no está en la fuente, la fuente no responde, el DNI no
    # figura). Sin esto la aprobación queda bloqueada para siempre, porque
    # ``motivo_bloqueo_aprobacion`` exige identidad validada. Se guarda aparte
    # de ``validado_renaper`` para que un validado a mano nunca se confunda con
    # uno que devolvió la fuente: el motivo y el autor quedan además en la traza.
    identidad_forzada = models.BooleanField(
        default=False,
        verbose_name="Identidad validada manualmente",
    )
    identidad_forzada_motivo = models.CharField(
        max_length=255,
        blank=True,
        verbose_name="Motivo de la validación manual",
    )

    # Bloque C — Contacto. Desde el Cambio 58 (D9) la obligatoriedad la decide
    # el catálogo (grupo Contacto), no el modelo: pueden quedar vacíos.
    celular = models.CharField(max_length=20, blank=True, verbose_name="Celular")
    email_contacto = models.EmailField(blank=True, verbose_name="Correo electrónico")

    # Bloque D — Apoderado (solo si el ciudadano es menor; RN-22)
    apoderado_nombre = models.CharField(max_length=120, blank=True, verbose_name="Nombre del apoderado")
    apoderado_apellido = models.CharField(max_length=120, blank=True, verbose_name="Apellido del apoderado")
    apoderado_dni = models.CharField(max_length=20, blank=True, db_index=True, verbose_name="DNI del apoderado")
    apoderado_genero = models.CharField(
        max_length=1,
        choices=Ciudadano.Genero.choices,
        blank=True,
        verbose_name="Sexo del apoderado",
    )
    apoderado_fecha_nacimiento = models.DateField(
        null=True, blank=True, verbose_name="Fecha de nacimiento del apoderado"
    )
    apoderado_ciudadano = models.ForeignKey(
        Ciudadano,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="formularios_becas_como_apoderado",
        verbose_name="Ciudadano apoderado",
    )

    # Geolocalización (solo si el segmento lo requiere; §6.2)
    gps_lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, verbose_name="GPS latitud")
    gps_lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, verbose_name="GPS longitud")

    # Respuestas dinámicas: {"globales": {pk: valor}, "requisitos": {pk: valor}}
    data = models.JSONField(default=dict, blank=True, verbose_name="Respuestas")
    # Cambio 58 (D3): lo respondido por clave de ítem del diseño (``pg-<pk>``,
    # ``rn-<pk>``, ``cp-…``) y la **foto** de la definición que se respondió
    # (``{version, canal, items}``). Un caso viejo no se reinterpreta con un
    # diseño posterior: la revisión lee la foto. ``data`` y las columnas fijas
    # se siguen escribiendo como puente para la app vieja y los lectores
    # que todavía no migraron.
    respuestas = models.JSONField(default=dict, blank=True, verbose_name="Respuestas por ítem")
    definicion = models.JSONField(null=True, blank=True, verbose_name="Foto de la definición")

    # Identificación offline (cuando ciudadano=null en el sync)
    datos_identificacion = models.JSONField(
        null=True,
        blank=True,
        verbose_name="Datos de identificación (offline)",
        help_text="dni, nombre, apellido, fecha_nacimiento, origen. Se limpia al resolver el ciudadano.",
    )
    # El DNI por el que este caso «es de una persona», copiado a una columna con
    # índice (Cambio 91): el del ciudadano vinculado o, mientras no lo haya, el
    # de ``datos_identificacion``. El chequeo de duplicado por convocatoria lo
    # hacía leyendo la clave del JSON de todos los formularios, sin índice y con
    # el lock del relevamiento tomado. Lo mantiene ``save()``; nunca se edita a mano.
    dni_titular = models.CharField(max_length=20, blank=True, db_index=True, verbose_name="DNI del titular")

    # Correcciones del coordinador para el alta en SIIS (claves = campos de la
    # API: loc_actual, nro_actual, est_civil…). Pisan lo derivado de las
    # respuestas; nunca tocan ``data``, que es lo que la persona declaró.
    datos_siis = models.JSONField(default=dict, blank=True, verbose_name="Datos corregidos para SIIS")

    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="formularios_becas_creados",
        verbose_name="Creado por",
    )

    class Meta:
        verbose_name = "Formulario"
        verbose_name_plural = "Formularios"
        ordering = ["-creado"]
        indexes = [
            models.Index(fields=["relevamiento", "estado"]),
            # RED-83: acá estaba `Index(fields=["estado"])`, duplicado exacto del que
            # crea `estado = CharField(db_index=True)` más arriba. Dos árboles idénticos
            # sobre la columna más escrita de la tabla más grande (283 MB): se paga en
            # cada alta, en cada cambio de estado de la revisión y en el ALTER.
            # Dashboard del programa (Cambio 64): el recorte es siempre
            # relevamiento IN (...) AND creado BETWEEN ..., y la serie semanal lee
            # solo ``creado`` de esas filas.
            models.Index(fields=["relevamiento", "creado"], name="prog_formulario_rel_creado_idx"),
            # Bandeja de revisión: ordena por ``creado`` descendente sobre toda la
            # tabla y corta en la página. Sin este índice MySQL ordena las 40.000
            # filas antes de recortar (3,7 s medidos); con él hace un recorrido del
            # índice hacia atrás y frena en la página.
            models.Index(fields=["creado"], name="prog_formulario_creado_idx"),
            # Bandeja de RENAPER pendientes: ``validado_renaper = 0`` ordenado por
            # ``creado`` descendente. ``relevamiento`` va tercero para que el selector de
            # territoriales de esa pantalla se resuelva sin bajar a la fila (74 ms -> 9 ms).
            models.Index(fields=["validado_renaper", "creado", "relevamiento"], name="prog_formulario_renaper_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["relevamiento", "numero"], name="uniq_formulario_numero_relevamiento"),
        ]

    @property
    def documento_declarado(self):
        """Lo que va entre paréntesis en un caso todavía sin legajo: el DNI, «sin documento» o nada."""
        datos = self.datos_identificacion if isinstance(self.datos_identificacion, dict) else {}
        return datos.get("dni") or ("sin documento" if datos.get("sin_documento") else "")

    def _dni_titular_actual(self):
        """El DNI del ciudadano si ya está vinculado y cargado; si no, el de la
        identificación offline. No consulta la base: un ciudadano asignado por
        id y sin cargar deja el valor que había (el chequeo de duplicado igual
        cubre ese caso preguntando por ``ciudadano__dni``)."""
        if self.ciudadano_id and Formulario.ciudadano.is_cached(self):
            return (self.ciudadano.dni or "")[:20]
        datos = self.datos_identificacion if isinstance(self.datos_identificacion, dict) else None
        if datos and datos.get("dni"):
            return str(datos["dni"])[:20]
        return self.dni_titular

    def save(self, *args, **kwargs):
        dni_titular = self._dni_titular_actual()
        if dni_titular != self.dni_titular:
            self.dni_titular = dni_titular
            update_fields = kwargs.get("update_fields")
            if update_fields is not None and "dni_titular" not in update_fields:
                kwargs["update_fields"] = [*update_fields, "dni_titular"]
        if self._state.adding and not self.numero:
            with transaction.atomic():
                Relevamiento.objects.select_for_update().get(pk=self.relevamiento_id)
                self.numero = (
                    Formulario.objects.filter(relevamiento_id=self.relevamiento_id).aggregate(m=models.Max("numero"))[
                        "m"
                    ]
                    or 0
                ) + 1
                return super().save(*args, **kwargs)
        return super().save(*args, **kwargs)

    def __str__(self):
        if self.ciudadano_id:
            return f"Formulario {self.numero} - {self.ciudadano}"
        return f"Formulario {self.numero} (sin ciudadano)"

    @property
    def envio_siis_vigente(self):
        """Último intento de alta en SIIS (o ``None``).

        Es el **último**, no el que bloquea: para «¿se puede mandar este caso?»
        la pregunta es :attr:`envio_siis_activo`, que mira ``vigente``.
        """
        return self.envios_sis.order_by("-creado", "-pk").first()

    @property
    def envio_siis_activo(self):
        """El envío que ocupa el caso (``ENVIADO``, ``EN_PROCESO`` o ``INCIERTO``).

        Mientras exista, ningún camino vuelve a llamar a SIIS por este caso: o ya
        está dado de alta, o hay un POST en vuelo, o no sabemos si llegó. Es uno
        solo por caso, y lo garantiza el índice único de ``EnvioSIIS``.
        """
        return self.envios_sis.filter(vigente=True).first()

    @property
    def informado_a_siis(self):
        from programas.models import EnvioSIIS

        return self.envios_sis.filter(estado=EnvioSIIS.Estado.ENVIADO).exists()


class AdjuntoFormulario(TimeStamped):
    """Archivo subido por el territorial para un campo tipo ARCHIVO (pregunta
    global, requisito nativo o campo propio por clave) de un formulario."""

    formulario = models.ForeignKey(
        Formulario,
        on_delete=models.CASCADE,
        related_name="adjuntos",
        verbose_name="Formulario",
    )
    # DAT-01: PROTECT, no CASCADE. Borrar una pregunta general o un requisito desde
    # Configuración se llevaba puestas las filas de ``AdjuntoFormulario`` de **todos**
    # los casos ya cargados, con el archivo quedando huérfano en ``media/``. El
    # revisor abría el caso y veía el documento como *faltante*, no como borrado: ni
    # error ni log. Con PROTECT el catálogo no puede borrar documentos del ciudadano;
    # las dos vistas convierten el ``ProtectedError`` en un aviso con el número de
    # casos afectados. ``ItemDiseno`` **sigue** en CASCADE a propósito: el diseño
    # sigue al catálogo (Cambio 58).
    pregunta_global = models.ForeignKey(
        PreguntaGlobal,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="adjuntos_formulario",
        verbose_name="Pregunta global",
    )
    requisito_nativo = models.ForeignKey(
        RequisitoNativo,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="adjuntos_formulario",
        verbose_name="Requisito nativo",
    )
    clave = models.CharField(
        max_length=60, blank=True, default="", db_default="", verbose_name="Clave del campo propio"
    )
    # Grupo repetible (#1493): el ``_fila`` de la respuesta a la que pertenece el archivo
    # cuando el campo está dentro de un loop; vacío para un campo suelto. Es el id estable
    # de la fila, no su posición: quitar otra fila no corre el archivo.
    fila = models.CharField(max_length=36, blank=True, default="", db_default="", verbose_name="Fila del loop")
    archivo = models.FileField(upload_to=ruta_adjunto_becas, verbose_name="Archivo")

    class Meta:
        verbose_name = "Adjunto de formulario"
        verbose_name_plural = "Adjuntos de formulario"
        ordering = ["-creado"]
        constraints = [
            models.CheckConstraint(
                check=(
                    models.Q(pregunta_global__isnull=False, requisito_nativo__isnull=True, clave="")
                    | models.Q(pregunta_global__isnull=True, requisito_nativo__isnull=False, clave="")
                    | (
                        models.Q(pregunta_global__isnull=True, requisito_nativo__isnull=True)
                        & models.Q(clave__startswith="cp-")
                    )
                ),
                name="adjunto_formulario_una_sola_referencia",
            )
        ]

    def __str__(self):
        campo = self.clave or self.pregunta_global or self.requisito_nativo
        return f"Formulario #{self.formulario_id} · {campo}"


class TracaFormulario(models.Model):
    """Registro inmutable de una edición de campo de un formulario (RN-14/29).
    Solo se agrega, nunca se modifica."""

    formulario = models.ForeignKey(
        Formulario,
        on_delete=models.CASCADE,
        related_name="trazas",
        verbose_name="Formulario",
    )
    editado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name="trazas_formulario",
        verbose_name="Editado por",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Fecha")
    campo = models.CharField(max_length=200, verbose_name="Campo")
    valor_anterior = models.TextField(blank=True, verbose_name="Valor anterior")
    valor_nuevo = models.TextField(blank=True, verbose_name="Valor nuevo")

    class Meta:
        verbose_name = "Traza de formulario"
        verbose_name_plural = "Trazas de formularios"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.formulario_id} · {self.campo} ({self.created_at:%Y-%m-%d %H:%M})"


class ListaEspera(TimeStamped):
    """Persona validada-OK sin cupo disponible. La lógica de promoción depende
    de SIIS y queda fuera del alcance de esta versión; el modelo es la base."""

    formulario = models.ForeignKey(
        Formulario,
        on_delete=models.CASCADE,
        related_name="lista_espera",
        verbose_name="Formulario",
    )
    segmento = models.ForeignKey(
        Segmento,
        on_delete=models.CASCADE,
        related_name="lista_espera",
        verbose_name="Segmento",
    )
    posicion = models.PositiveIntegerField(verbose_name="Posición")
    promovido = models.BooleanField(default=False, verbose_name="Promovido")
    fecha_ingreso = models.DateField(default=timezone.localdate, editable=False, verbose_name="Fecha de ingreso")

    class Meta:
        verbose_name = "Lista de espera"
        verbose_name_plural = "Listas de espera"
        ordering = ["segmento", "posicion"]
        indexes = [
            models.Index(fields=["segmento", "promovido"]),
        ]

    def __str__(self):
        return f"{self.segmento.nombre} #{self.posicion}"
