"""Convocatorias, relevamientos y padrones habilitados."""

import uuid
from datetime import date, datetime, time

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.utils import timezone

from core.models import TimeStamped
from programas.models.becas import Segmento, Subsegmento
from programas.models.comunes import EliminableMixin, PausableMixin, ruta_padron_becas


class Convocatoria(EliminableMixin, PausableMixin, TimeStamped):
    """Agrupador dentro del programa; apunta a un segmento (requerido) y a un
    subsegmento opcional de ese segmento (RN-30)."""

    nombre = models.CharField(max_length=200, verbose_name="Nombre")
    segmento = models.ForeignKey(
        Segmento,
        on_delete=models.PROTECT,
        related_name="convocatorias",
        verbose_name="Segmento",
    )
    subsegmento = models.ForeignKey(
        Subsegmento,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="convocatorias",
        verbose_name="Subsegmento",
    )
    fecha_inicio = models.DateField(verbose_name="Fecha de inicio")
    fecha_fin = models.DateField(verbose_name="Fecha de fin")
    descripcion = models.TextField(blank=True, verbose_name="Descripción")
    activo = models.BooleanField(default=True, db_index=True, verbose_name="Activo")
    # Trazabilidad del cierre automático por vencimiento (procesar_vencimientos).
    # Distingue la baja por fecha de la desactivación manual y guarda el cuándo.
    cerrada_automaticamente = models.BooleanField(
        default=False,
        verbose_name="Cerrada por vencimiento",
        help_text="La cerró el proceso de vencimientos al pasar la fecha de fin (no una baja manual).",
    )
    cerrada_el = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Fecha de cierre automático",
    )
    # Excel original del padrón de habilitados (Cambio 57): uno por
    # convocatoria, lo usan todos sus relevamientos de los dos canales. Las
    # filas parseadas viven en PadronHabilitado; el archivo es trazabilidad.
    padron_archivo = models.FileField(
        upload_to=ruta_padron_becas,
        null=True,
        blank=True,
        verbose_name="Padrón de habilitados (archivo)",
    )
    # Convocatoria informativa (análisis #1509): sin tildar, la convocatoria solo
    # recaba información. Sus casos nunca se aprueban, no entran en lista de espera,
    # no van a SIIS y no cuentan como pendientes. Se fija con el primer inscripto.
    ocupa_cupo = models.BooleanField(
        default=True,
        db_default=True,
        verbose_name="Otorga beneficio (ocupa cupo)",
        help_text="Destildalo si la convocatoria solo recaba información: sus casos no se aprueban ni ocupan cupo.",
    )

    class Meta:
        verbose_name = "Convocatoria"
        verbose_name_plural = "Convocatorias"
        ordering = ["-fecha_inicio", "nombre"]

    def __str__(self):
        return self.nombre

    @property
    def pausa_efectiva(self):
        if self.pausado:
            return self
        if self.segmento.pausa_efectiva:
            return self.segmento.pausa_efectiva
        return self.subsegmento.pausa_efectiva if self.subsegmento_id else None

    def clean(self):
        """El subsegmento (si se indica) pertenece al segmento, las fechas van en
        orden (BEC-20) y el alcance no se mueve con relevamientos hechos (BEC-06), ni
        «Otorga beneficio» con inscriptos."""
        super().clean()
        if self.subsegmento_id and self.segmento_id:
            if self.subsegmento.segmento_id != self.segmento_id:
                raise ValidationError({"subsegmento": "El subsegmento debe pertenecer al segmento seleccionado."})
        if self.fecha_inicio and self.fecha_fin and self.fecha_fin < self.fecha_inicio:
            raise ValidationError({"fecha_fin": "La fecha de fin no puede ser anterior a la de inicio."})
        self._validar_alcance_congelado()

    #: Los campos cuyo cambio hay que detectar sin releer la fila (BEC-06).
    CAMPOS_DE_ALCANCE = ("segmento_id", "subsegmento_id", "ocupa_cupo")
    OCUPA_CUPO_CONGELADO = "No se puede cambiar si otorga beneficio: la convocatoria ya tiene inscriptos."

    @property
    def es_informativa(self):
        """No otorga beneficio: solo recaba información (análisis #1509)."""
        return not self.ocupa_cupo

    @classmethod
    def from_db(cls, db, field_names, values):
        """Guarda el alcance con el que salió de la base, para comparar sin consultar.

        Releer la fila en cada `clean()` cuesta una consulta en **toda** edición de
        convocatoria, incluidas las que no tocan el alcance; con la foto de la carga
        la comparación es en memoria y la consulta de `inscriptos_por_relevamiento`
        solo se paga cuando el segmento, el subsegmento u «Otorga beneficio» cambiaron.
        """
        instancia = super().from_db(db, field_names, values)
        if all(campo in field_names for campo in cls.CAMPOS_DE_ALCANCE):
            instancia._alcance_original = tuple(getattr(instancia, campo) for campo in cls.CAMPOS_DE_ALCANCE)
        return instancia

    def inscriptos_por_relevamiento(self):
        """Un booleano por relevamiento: si ya tiene inscriptos. Lista vacía = sin relevamientos.

        Cuenta cualquier caso, en el estado que esté, y la importación ya confirmada: no se
        cancela y va a crear los suyos. Una sola consulta responde las dos preguntas del
        congelado (¿hay relevamientos?, ¿hay inscriptos?).
        """
        from programas.models import Formulario, ImportacionRelevamiento

        casos = Formulario.objects.filter(relevamiento=models.OuterRef("pk"))
        importando = ImportacionRelevamiento.objects.filter(
            relevamiento=models.OuterRef("pk"), estado=ImportacionRelevamiento.Estado.EN_CURSO
        )
        return list(
            self.relevamientos.order_by()
            .annotate(con_inscriptos=models.Q(models.Exists(casos)) | models.Q(models.Exists(importando)))
            .values_list("con_inscriptos", flat=True)
        )

    def _validar_alcance_congelado(self):
        """BEC-06: con relevamientos cargados, el segmento y el subsegmento quedan fijos.
        «Otorga beneficio» se fija después, recién con el primer inscripto.

        El formulario ya los deshabilita; esto cubre al admin de Django y a
        cualquier escritura que pase por `full_clean`. Cambiarlos libera el cupo
        ocupado en el segmento viejo, se pasa del nuevo, cambia los requisitos y
        el programa SIIS de casos que quizá ya se informaron, y deja las entradas
        de `ListaEspera` apuntando al segmento anterior.
        """
        anterior = getattr(self, "_alcance_original", None)
        if not self.pk or anterior is None:
            return
        actual = tuple(getattr(self, campo) for campo in self.CAMPOS_DE_ALCANCE)
        if anterior == actual:
            return
        inscriptos = self.inscriptos_por_relevamiento()
        if inscriptos and anterior[:2] != actual[:2]:
            raise ValidationError(
                {
                    "segmento": (
                        "No se puede cambiar el segmento ni el subsegmento de una convocatoria que ya "
                        "tiene relevamientos: habría que mover también el cupo y la lista de espera."
                    )
                }
            )
        # Con casos cargados, pasar a informativa dejaría aprobados y lista de espera
        # huérfanos, y al revés casos sin resolver.
        if any(inscriptos) and anterior[2] != actual[2]:
            raise ValidationError({"ocupa_cupo": self.OCUPA_CUPO_CONGELADO})

    @property
    def esta_vencida(self):
        """Vencida = la fecha de fin ya pasó (el corte usa el 'hoy' de la zona
        horaria del proyecto, igual que ``Relevamiento.esta_vencido``)."""
        from django.utils import timezone

        return self.fecha_fin is not None and self.fecha_fin < timezone.localdate()


class Relevamiento(EliminableMixin, PausableMixin, TimeStamped):
    """Campaña de campo asignada a un territorial, o formulario público con
    link de inscripción (análisis #289). Nombre auto-generado.

    Los públicos no tienen territorial ni zona, nacen EN_CURSO y reciben un
    ``token_publico`` no adivinable que arma el link del portal. La API de
    campo no los expone (su queryset filtra por territorial)."""

    def _normalizar_franja(self):
        zona = timezone.get_current_timezone()
        if isinstance(self.fecha_asignada, date) and not isinstance(self.fecha_asignada, datetime):
            self.fecha_asignada = timezone.make_aware(datetime.combine(self.fecha_asignada, time.min), zona)
        if isinstance(self.fecha_hasta, date) and not isinstance(self.fecha_hasta, datetime):
            self.fecha_hasta = timezone.make_aware(datetime.combine(self.fecha_hasta, time(23, 59, 59)), zona)

    class Estado(models.TextChoices):
        ASIGNADO = "ASIGNADO", "Asignado"
        EN_CURSO = "EN_CURSO", "En curso"
        FINALIZANDO = "FINALIZANDO", "Finalizando (sync)"
        FINALIZADO = "FINALIZADO", "Finalizado"
        EN_REVISION = "EN_REVISION", "En revisión"
        TERMINADO = "TERMINADO", "Terminado"

    class Tipo(models.TextChoices):
        TERRITORIAL = "TERRITORIAL", "Territorial"
        PUBLICO = "PUBLICO", "Formulario público"

    nombre = models.CharField(max_length=100, editable=False, verbose_name="Nombre")
    numero = models.PositiveIntegerField(editable=False, verbose_name="Número dentro de la convocatoria")
    convocatoria = models.ForeignKey(
        Convocatoria,
        on_delete=models.PROTECT,
        related_name="relevamientos",
        verbose_name="Convocatoria",
    )
    tipo = models.CharField(
        max_length=20,
        choices=Tipo.choices,
        default=Tipo.TERRITORIAL,
        db_index=True,
        verbose_name="Tipo",
    )
    territorial = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="relevamientos_asignados",
        verbose_name="Territorial",
    )
    # Link público (solo tipo PUBLICO): nunca se expone el pk en la URL.
    token_publico = models.UUIDField(
        null=True,
        blank=True,
        unique=True,
        editable=False,
        verbose_name="Token del link público",
    )
    # Cómo se ve el link (análisis 011). Nula = la predeterminada del programa o, si no hay, la
    # del sistema: lo resuelve ``selectors.apariencia.apariencia_efectiva``.
    apariencia = models.ForeignKey(
        "programas.AparienciaLinkPublico",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="relevamientos",
        verbose_name="Apariencia del link",
    )
    # Cambio 74: padrón PROPIO de este relevamiento (Excel original, para
    # trazabilidad). Con filas propias en PadronHabilitado, este relevamiento
    # no hereda el padrón de la convocatoria.
    padron_archivo = models.FileField(
        upload_to=ruta_padron_becas,
        null=True,
        blank=True,
        verbose_name="Padrón propio (Excel)",
    )
    # Un único interruptor para todo el correo que le llega a la persona por
    # este relevamiento: el comprobante de inscripción (solo link público) y
    # los avisos de resolución del Cambio 44, que aplican también al canal
    # territorial. Dos toggles serían el mismo hecho duplicado.
    confirmar_por_email = models.BooleanField(
        default=False,
        verbose_name="Avisar por correo a la persona",
        help_text=(
            "Avisa por correo cuando se resuelve el formulario: aprobado, en lista de espera o "
            "rechazado. En los relevamientos con link público, además manda el comprobante al "
            "inscribirse."
        ),
    )
    # El padrón de habilitados vive en la convocatoria desde el Cambio 57
    # (antes era por relevamiento público): ``relevamiento.convocatoria.padron``.
    # Se conserva el nombre técnico histórico para evitar romper integraciones;
    # funcionalmente representa el inicio del período.
    fecha_asignada = models.DateTimeField(verbose_name="Fecha y hora desde")
    fecha_hasta = models.DateTimeField(verbose_name="Fecha y hora hasta")
    # blank=True desde #290: los públicos no llevan zona; para los territoriales
    # la exige clean() (y el form del backoffice).
    zona = models.CharField(max_length=200, blank=True, verbose_name="Zona")
    cupo_maximo = models.PositiveIntegerField(
        default=100,
        validators=[MinValueValidator(1)],
        verbose_name="Cupo de personas",
        help_text="Cantidad máxima de personas que pueden cargarse en este relevamiento.",
    )
    observaciones = models.TextField(blank=True, verbose_name="Observaciones")
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.ASIGNADO,
        db_index=True,
        verbose_name="Estado",
    )
    fecha_finalizado = models.DateTimeField(null=True, blank=True, verbose_name="Fecha de finalización")
    # Traza del cierre por vencimiento (procesar_vencimientos, regla becas.relevamiento):
    # solo la sella el cron al pasarlo a EN_REVISION por fecha; cualquier salida de ese
    # estado (volver a campo, terminar) la limpia. Equivale a `Convocatoria.cerrada_el`.
    cerrado_automaticamente_en = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Cierre automático por vencimiento",
    )

    class Meta:
        verbose_name = "Relevamiento"
        verbose_name_plural = "Relevamientos"
        ordering = ["-fecha_asignada", "nombre"]
        indexes = [
            models.Index(fields=["estado", "fecha_asignada", "fecha_hasta"]),
        ]
        constraints = [
            models.UniqueConstraint(fields=["convocatoria", "numero"], name="uniq_relevamiento_numero_convocatoria"),
            # Coherencia tipo/territorial: un territorial siempre tiene operador
            # asignado; un público nunca (RN-P1/P2 del análisis #289).
            models.CheckConstraint(
                check=(
                    models.Q(tipo="TERRITORIAL", territorial__isnull=False)
                    | models.Q(tipo="PUBLICO", territorial__isnull=True)
                ),
                name="relevamiento_tipo_territorial_coherente",
            ),
        ]

    def __str__(self):
        return self.nombre

    @property
    def es_publico(self):
        return self.tipo == self.Tipo.PUBLICO

    @property
    def url_publica(self):
        """Ruta del link de inscripción (paso 1 del portal, #293)."""
        if not self.token_publico:
            return ""
        from django.urls import reverse

        return reverse("portal:inscripcion_paso1", kwargs={"token": self.token_publico})

    @property
    def pausa_efectiva(self):
        return self if self.pausado else self.convocatoria.pausa_efectiva

    def clean(self):
        super().clean()
        self._normalizar_franja()
        if self.tipo == self.Tipo.TERRITORIAL:
            if not self.territorial_id:
                raise ValidationError({"territorial": "Un relevamiento territorial requiere un territorial asignado."})
            if not self.zona:
                raise ValidationError({"zona": "Un relevamiento territorial requiere una zona."})
        elif self.territorial_id:
            raise ValidationError({"territorial": "Un relevamiento de formulario público no lleva territorial."})
        if self.pk and self.cupo_maximo is not None:
            utilizados = self.lugares_ocupados
            if self.cupo_maximo < utilizados:
                raise ValidationError(
                    {"cupo_maximo": f"El cupo no puede ser menor que las {utilizados} {self.rotulo_lugares_ocupados}."}
                )
        if not self.convocatoria_id or self.fecha_asignada is None or self.fecha_hasta is None:
            return
        convocatoria = self.convocatoria
        errores = {}
        if self.fecha_hasta < self.fecha_asignada:
            errores["fecha_hasta"] = "La fecha hasta no puede ser anterior a la fecha desde."
        fecha_desde = timezone.localtime(self.fecha_asignada).date()
        fecha_hasta = timezone.localtime(self.fecha_hasta).date()
        if not convocatoria.fecha_inicio <= fecha_desde <= convocatoria.fecha_fin:
            inicio = convocatoria.fecha_inicio.strftime("%d/%m/%Y")
            fin = convocatoria.fecha_fin.strftime("%d/%m/%Y")
            errores["fecha_asignada"] = (
                f"La fecha desde debe estar comprendida dentro del período de la convocatoria ({inicio} - {fin})."
            )
        if not convocatoria.fecha_inicio <= fecha_hasta <= convocatoria.fecha_fin:
            inicio = convocatoria.fecha_inicio.strftime("%d/%m/%Y")
            fin = convocatoria.fecha_fin.strftime("%d/%m/%Y")
            errores["fecha_hasta"] = (
                f"La fecha hasta debe estar comprendida dentro del período de la convocatoria ({inicio} - {fin})."
            )
        if errores:
            raise ValidationError(errores)

    # BEC-25: acá estaba `proximo_nombre()`, que componía el nombre del próximo
    # relevamiento. Sus dos únicos llamadores lo dejaban en el contexto de
    # `ConvocatoriaDetailView` y `RelevamientoListView` **sin convocatoria** —o sea
    # «Relevamiento NNN» a secas, no el nombre que el alta iba a usar— y ningún
    # template lo imprimía. El nombre real lo arma `save()` con `proximo_numero()`
    # y `nombre_para()`, que siguen acá.

    @classmethod
    def nombre_para(cls, convocatoria, numero):
        nombre = f"Relevamiento {numero:03d}"
        if convocatoria is not None:
            nombre = f"{nombre} · {convocatoria.nombre}"
        return nombre[: cls._meta.get_field("nombre").max_length]

    @classmethod
    def proximo_numero(cls, convocatoria=None):
        # ``todos``: el número de un relevamiento eliminado sigue ocupado en la base
        # (``uniq_relevamiento_numero_convocatoria``).
        qs = cls.todos.filter(convocatoria=convocatoria) if convocatoria else cls.todos.none()
        return (qs.aggregate(m=models.Max("numero"))["m"] or 0) + 1

    def save(self, *args, **kwargs):
        self._normalizar_franja()
        if self.fecha_asignada and self.fecha_hasta is None:
            dia = timezone.localtime(self.fecha_asignada).date()
            self.fecha_hasta = timezone.make_aware(
                datetime.combine(dia, time(23, 59, 59)), timezone.get_current_timezone()
            )
        if self.tipo == self.Tipo.PUBLICO and not self.token_publico:
            # Un público siempre tiene link, también si cambió de tipo por admin.
            self.token_publico = uuid.uuid4()
        if self._state.adding and self.tipo == self.Tipo.PUBLICO and self.estado == self.Estado.ASIGNADO:
            # No hay territorial que lo inicie: nace operativo.
            self.estado = self.Estado.EN_CURSO
        if self._state.adding and not self.numero:
            with transaction.atomic():
                Convocatoria.objects.select_for_update().get(pk=self.convocatoria_id)
                self.numero = self.proximo_numero(self.convocatoria_id)
                self.nombre = self.nombre_para(self.convocatoria, self.numero)
                return super().save(*args, **kwargs)
        if not self.nombre:
            self.nombre = self.nombre_para(self.convocatoria, self.numero)
        return super().save(*args, **kwargs)

    @classmethod
    def asignaciones_solapadas(cls, *, territorial, fecha=None, fecha_desde=None, fecha_hasta=None, excluir_pk=None):
        """Relevamientos del territorial cuyo período se superpone.

        Es una consulta informativa: el negocio permite confirmar y conservar
        el solapamiento, por lo que no corresponde una restricción de base.
        """
        fecha_desde = fecha_desde or fecha
        fecha_hasta = fecha_hasta or fecha_desde
        qs = cls.objects.filter(
            territorial=territorial,
            fecha_asignada__lte=fecha_hasta,
            fecha_hasta__gte=fecha_desde,
        )
        if excluir_pk is not None:
            qs = qs.exclude(pk=excluir_pk)
        return qs.order_by("zona", "pk")

    @property
    def segmento(self):
        return self.convocatoria.segmento

    @property
    def cupo_utilizado(self):
        anotado = getattr(self, "formularios_count", None)
        return anotado if anotado is not None else self.formularios.count()

    @property
    def lugares_ocupados(self):
        """Los casos que cuentan contra ``cupo_maximo`` (B-SEG-03).

        En el link público un caso **rechazado** libera su lugar: cualquiera puede
        inscribir documentos ajenos o inventados, y rechazarlos tiene que devolver el
        cupo. En un territorial cuentan todos: el tope mide el trabajo de campo.

        Los rechazados van en otra consulta, por el índice ``(relevamiento, estado)``:
        ``cupo_utilizado`` sigue contando solo por relevamiento (PERF-12).
        """
        return self._sin_rechazados(self.cupo_utilizado)

    def _sin_rechazados(self, total):
        if not self.es_publico:
            return total
        from programas.models import Formulario

        return total - self.formularios.filter(estado=Formulario.Estado.RECHAZADO).count()

    @property
    def rotulo_lugares_ocupados(self):
        if self.es_publico:
            return "inscripciones que ocupan lugar (las rechazadas no cuentan)"
        return "personas ya relevadas"

    @property
    def cupos_libres_del_relevamiento(self):
        """Lo que le queda **a este relevamiento** de su propio tope de casos.

        Tercera acepción de «cupo disponible» (RED-49): no es el cupo del segmento ni
        los lugares libres de ``get_cupo_stats``. La app de campo lo lee como
        ``cupo_disponible`` —el nombre del campo de la API no cambia—, pero acá adentro
        se llama por lo que es.
        """
        return max(self.cupo_maximo - self.lugares_ocupados, 0)

    @property
    def cupo_completo(self):
        # Con lugar de sobra alcanza el conteo barato: es lo que paga cada visita al link.
        total = self.cupo_utilizado
        return total >= self.cupo_maximo and self._sin_rechazados(total) >= self.cupo_maximo

    def habilitado_en(self, momento):
        if isinstance(momento, date) and not isinstance(momento, datetime):
            momento = timezone.make_aware(datetime.combine(momento, time.min), timezone.get_current_timezone())
        return bool(
            not self.pausa_efectiva
            and self.fecha_asignada
            and self.fecha_hasta
            and self.fecha_asignada <= momento <= self.fecha_hasta
        )

    @property
    def esta_vencido(self):
        """Vencido = sigue abierto en campo y la fecha hasta ya pasó."""
        from django.utils import timezone

        return (
            self.estado in (self.Estado.ASIGNADO, self.Estado.EN_CURSO)
            and self.fecha_hasta is not None
            and self.fecha_hasta < timezone.now()
        )


#: Los 29 caracteres que ``str.strip()`` saca, escritos a mano para poder
#: mandárselos al motor. **No se usa ``\s`` ni ``[[:space:]]``**: MariaDB compila
#: el lookup ``regex`` como ``REGEXP BINARY`` con PCRE, donde las dos clases son
#: **ASCII**, así que un nombre de un solo NBSP (``\xa0``) o de un espacio ideográfico
#: quedaba *dentro* de :meth:`PadronHabilitadoQuerySet.con_identidad` mientras
#: ``tiene_identidad`` decía ``False`` —medido contra ``mariadb:10.11``—. Con la clase
#: literal los tres motores (PCRE en MariaDB, ICU en MySQL 8, ``re`` en SQLite)
#: contestan lo mismo que ``strip()``, y sin falsos positivos: lo fija
#: ``IdentidadDelPadronMotorRealTests``, y que la lista no se desfase de ``str.isspace()``
#: lo fija ``test_la_clase_cubre_exactamente_lo_que_saca_strip``.
#: Ninguno de los 29 es especial dentro de una clase de regex (``]``, ``^``, ``-``, ``\``).
CARACTERES_SIN_TEXTO = (
    "\t\n\v\f\r\x1c\x1d\x1e\x1f\x20"  # tab, LF, VT, FF, CR, los cuatro separadores ASCII y el espacio
    "\x85\xa0\u1680"  # NEL, NBSP, OGHAM SPACE MARK
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"  # EN QUAD … HAIR SPACE
    "\u2028\u2029\u202f\u205f\u3000"  # separadores de línea y párrafo, NNBSP, MMSP, IDEOGRAPHIC SPACE
)

#: Nombre o apellido que no aportan identidad: vacío o solo espacios. RED-77: la
#: RN-2 del Cambio 57 estaba escrita **cuatro** veces —la property ``tiene_identidad``,
#: con ``strip()``, y un ``.exclude(nombre="").exclude(apellido="")`` repetido en los
#: dos cruces masivos, en el diagnóstico y en el contador de la convocatoria, sin
#: ``strip()``—, y no coincidían: una fila con ``nombre="  "`` (cargada por admin,
#: fixture o migración) la validaba el cruce automático y la rechazaba el botón manual
#: de la revisión.
SIN_TEXTO_REGEX = f"^[{CARACTERES_SIN_TEXTO}]*$"


def q_con_identidad():
    """El ``Q`` de la RN-2, para reusar la **misma** regla en un ``filter``, en un
    ``Count(filter=…)`` o en cualquier otra expresión (RED-77).

    Es el equivalente de :attr:`PadronHabilitado.tiene_identidad` para la base:
    los dos tienen que decir lo mismo fila por fila.
    """
    return ~models.Q(nombre__regex=SIN_TEXTO_REGEX) & ~models.Q(apellido__regex=SIN_TEXTO_REGEX)


class PadronHabilitadoQuerySet(models.QuerySet):
    def con_identidad(self):
        """Las filas que cumplen RN-2: nombre **y** apellido con algo más que
        espacios. Es la misma regla que :attr:`PadronHabilitado.tiene_identidad`
        —y el único lugar donde se escribe para un queryset (RED-77)."""
        return self.filter(q_con_identidad())


class PadronHabilitado(TimeStamped):
    """Entrada del padrón de habilitados de una convocatoria (RN-P14, Cambio 57).

    Dos funciones: **lista blanca** del paso 1 del link (si la convocatoria
    tiene padrón, solo avanza quien figura con DNI **y** sexo coincidentes) y,
    desde el Cambio 57, **fuente de identidad**: si la fila trae nombre y
    apellido, la persona queda validada por padrón y sus datos se precargan,
    sin depender de Base de Personas. Se puebla parseando el Excel al
    cargar/reemplazar el padrón (``programas.services.padron``); el chequeo por
    request es una consulta indexada, nunca una lectura del archivo.
    """

    class Sexo(models.TextChoices):
        FEMENINO = "F", "Femenino"
        MASCULINO = "M", "Masculino"

    convocatoria = models.ForeignKey(
        Convocatoria,
        on_delete=models.CASCADE,
        related_name="padron",
        verbose_name="Convocatoria",
    )
    # Cambio 74: con valor, la fila pertenece SOLO a ese relevamiento (padron
    # propio, pisa al de la convocatoria); en NULL, es el padron de la
    # convocatoria y lo heredan los relevamientos sin padron propio.
    relevamiento = models.ForeignKey(
        "Relevamiento",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="padron_propio",
        verbose_name="Relevamiento (padron propio)",
    )
    dni = models.CharField(max_length=20, verbose_name="DNI")
    sexo = models.CharField(max_length=1, choices=Sexo.choices, verbose_name="Sexo")
    # Identidad (opcional por fila). Con nombre y apellido la fila valida;
    # fecha y localidad completan el legajo pero no condicionan.
    nombre = models.CharField(max_length=120, blank=True, verbose_name="Nombre")
    apellido = models.CharField(max_length=120, blank=True, verbose_name="Apellido")
    fecha_nacimiento = models.DateField(null=True, blank=True, verbose_name="Fecha de nacimiento")
    localidad = models.ForeignKey(
        "core.Localidad",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Localidad",
    )
    # Lo que decía el Excel, reconocida o no contra el catálogo.
    localidad_texto = models.CharField(max_length=120, blank=True, verbose_name="Localidad (texto del Excel)")

    objects = PadronHabilitadoQuerySet.as_manager()

    class Meta:
        verbose_name = "Habilitado del padrón"
        verbose_name_plural = "Habilitados del padrón"
        constraints = [
            # MySQL trata los NULL como distintos: la unicidad del nivel
            # convocatoria (relevamiento NULL) la garantiza la carga (reemplazo
            # total + dedupe del parser); la del nivel relevamiento, la base.
            models.UniqueConstraint(fields=["convocatoria", "relevamiento", "dni"], name="uniq_padron_dni_alcance"),
        ]
        indexes = [
            models.Index(fields=["convocatoria", "dni", "sexo"], name="programas_padron_conv_dni_idx"),
            models.Index(fields=["relevamiento", "dni", "sexo"], name="programas_padron_rel_dni_idx"),
        ]

    def __str__(self):
        return f"{self.dni} ({self.sexo})"

    @property
    def tiene_identidad(self):
        """RN-2 del Cambio 57: valida solo con nombre **y** apellido.

        El equivalente para un queryset es
        :meth:`PadronHabilitadoQuerySet.con_identidad`; los dos tienen que decir
        lo mismo fila por fila (RED-77).
        """
        return bool(self.nombre.strip() and self.apellido.strip())
