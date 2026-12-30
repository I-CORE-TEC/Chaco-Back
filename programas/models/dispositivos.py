"""Instituciones: tipo, sede, horarios, equipo, edificios, sectores y plazas."""

import json

from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.models import TimeStamped

# ===========================================================================
# Programa Dispositivos (épica #127 / análisis #128)
# ===========================================================================


class TipoDispositivo(TimeStamped):
    """Catálogo de tipos de institución del Programa Dispositivos."""

    codigo = models.CharField(max_length=50, unique=True, db_index=True, verbose_name="Código")
    nombre = models.CharField(max_length=200, unique=True, verbose_name="Nombre")
    descripcion = models.TextField(blank=True, verbose_name="Descripción")
    maneja_camas = models.BooleanField(default=False, verbose_name="Maneja camas")
    # Reemplaza a `maneja_camas` en la v2: aquel es un si/no y acá hay tres tipos de
    # plaza. Vacío —o nulo, que es lo que ve el código viejo tras un rollback— quiere
    # decir «sin restricción declarada», no «no admite ninguna».
    tipos_plaza_admitidos = models.JSONField(
        default=list,
        blank=True,
        null=True,
        verbose_name="Tipos de plaza que admite",
    )
    plaza_obligatoria_al_ingresar = models.BooleanField(
        default=False,
        db_default=False,
        verbose_name="Exige asignar una plaza al ingresar",
    )
    umbral_ocupacion_amarillo = models.PositiveSmallIntegerField(
        default=50,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name="Ocupación desde la que el semáforo es amarillo (%)",
    )
    umbral_ocupacion_rojo = models.PositiveSmallIntegerField(
        default=80,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name="Ocupación desde la que el semáforo es rojo (%)",
    )
    # RN-009-13: los dispositivos de protección no se dibujan en mapas ni se nombran en
    # listados por distancia o tensión; sus camas siguen sumando en los totales.
    ubicacion_reservada = models.BooleanField(
        default=False,
        db_default=False,
        verbose_name="Ubicación reservada",
        help_text=(
            "Sus dispositivos no se muestran en mapas ni en listados por distancia o tensión. "
            "Sus camas siguen sumando en los totales."
        ),
    )
    # Análisis 010 (RN-010-01): independiente de `maneja_plazas`. `NOT NULL` con `DEFAULT` real en la base
    # (como `ubicacion_reservada`): el código viejo da de alta tipos sin conocerla.
    maneja_stock = models.BooleanField(
        default=False,
        db_default=False,
        verbose_name="Lleva stock de insumos",
        help_text=(
            "Sus instituciones llevan stock por edificio: lo recibido de la mesa, ingresos, entregas a "
            "personas, traspasos y ajustes."
        ),
    )
    activo = models.BooleanField(default=True, db_index=True, verbose_name="Activo")

    class Meta:
        verbose_name = "Tipo de dispositivo"
        verbose_name_plural = "Tipos de dispositivo"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre

    @property
    def tipos_de_plaza(self):
        """Los tipos de plaza que el tipo admite. Lista vacía = sin restricción."""

        valores = self.tipos_plaza_admitidos
        if not isinstance(valores, list):
            return []
        return [valor for valor in valores if isinstance(valor, str)]

    @property
    def maneja_plazas(self):
        """¿Las instituciones de este tipo tienen sectores y plazas, y el ingreso asigna una?"""

        return bool(self.plaza_obligatoria_al_ingresar or self.tipos_de_plaza)

    def admite_tipo_de_plaza(self, tipo):
        tipos = self.tipos_de_plaza
        return not tipos or tipo in tipos

    def clean(self):
        super().clean()
        if self.umbral_ocupacion_amarillo >= self.umbral_ocupacion_rojo:
            raise ValidationError({"umbral_ocupacion_rojo": "El umbral rojo debe ser mayor que el amarillo."})
        desconocidos = sorted(set(self.tipos_de_plaza) - set(Plaza.Tipo.values))
        if desconocidos:
            raise ValidationError({"tipos_plaza_admitidos": f"Tipos de plaza desconocidos: {', '.join(desconocidos)}."})


class Dispositivo(TimeStamped):
    """Legajo institucional de un dispositivo del Ministerio."""

    class Estado(models.TextChoices):
        BORRADOR = "BORRADOR", "Borrador"
        PENDIENTE_VALIDACION = "PENDIENTE_VALIDACION", "Pendiente de validación"
        ACTIVO = "ACTIVO", "Activo"
        OBSERVADO = "OBSERVADO", "Observado"
        RECHAZADO = "RECHAZADO", "Rechazado"
        INACTIVO = "INACTIVO", "Inactivo"
        CERRADO = "CERRADO", "Cerrado"

    class Categoria(models.TextChoices):
        PUBLICO_ESTATAL = "PUBLICO_ESTATAL", "Público / Estatal"
        PRIVADO = "PRIVADO", "Privado"
        ONG = "ONG", "ONG"
        RELIGIOSO = "RELIGIOSO", "Religioso"

    class TitularidadInmueble(models.TextChoices):
        ESTADO_PROVINCIAL = "ESTADO_PROVINCIAL", "Estado provincial"
        MUNICIPIO = "MUNICIPIO", "Municipio"
        RELIGIOSA = "RELIGIOSA", "Iglesia o congregación religiosa"
        ONG = "ONG", "ONG o asociación civil"
        PARTICULAR = "PARTICULAR", "Particular (alquiler o préstamo)"
        OTRO = "OTRO", "Otro"

    class DependenciaGestion(models.TextChoices):
        MINISTERIO = "MINISTERIO", "Ministerio"
        MUNICIPIO = "MUNICIPIO", "Municipio"
        ONG = "ONG", "ONG o asociación civil"
        RELIGIOSA = "RELIGIOSA", "Iglesia o congregación religiosa"
        OTRO = "OTRO", "Otro"

    tipo = models.ForeignKey(
        TipoDispositivo,
        on_delete=models.PROTECT,
        related_name="dispositivos",
        verbose_name="Tipo de dispositivo",
    )
    codigo = models.CharField(max_length=100, unique=True, db_index=True, verbose_name="Código institucional")
    nombre = models.CharField(max_length=200, db_index=True, verbose_name="Nombre")
    # Encuadre (P3). Las columnas nacen nullable (contrato de migraciones: el código de la
    # release anterior no las conoce); `null=True` en un CharField es a propósito, para
    # distinguir «sin dato» de un valor, y la vista lo trata igual que el vacío.
    categoria = models.CharField(
        max_length=20, choices=Categoria.choices, null=True, blank=True, verbose_name="Categoría"
    )
    area_ministerio = models.ForeignKey(
        "core.Subsecretaria",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="dispositivos",
        verbose_name="Área del Ministerio",
    )
    titularidad_inmueble = models.CharField(
        max_length=20,
        choices=TitularidadInmueble.choices,
        null=True,
        blank=True,
        verbose_name="Titularidad del inmueble",
    )
    dependencia_gestion = models.CharField(
        max_length=20,
        choices=DependenciaGestion.choices,
        null=True,
        blank=True,
        verbose_name="Dependencia de la gestión",
    )
    domicilio = models.CharField(max_length=240, blank=True, verbose_name="Domicilio")
    localidad = models.CharField(max_length=120, blank=True, db_index=True, verbose_name="Localidad")
    latitud = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitud = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    responsable_nombre = models.CharField(max_length=200, blank=True, verbose_name="Responsable")
    responsable_documento = models.CharField(max_length=20, blank=True, verbose_name="DNI/CUIT del responsable")
    contacto_telefono = models.CharField(max_length=40, blank=True, verbose_name="Teléfono")
    contacto_email = models.EmailField(blank=True, verbose_name="Email")
    horarios = models.TextField(blank=True, verbose_name="Días y horarios")
    fuente_padron = models.CharField(max_length=240, blank=True, verbose_name="Fuente del padrón")
    fecha_padron = models.DateField(null=True, blank=True, verbose_name="Fecha de referencia del padrón")
    responsable_padron = models.CharField(max_length=200, blank=True, verbose_name="Responsable de la carga del padrón")
    camas_totales = models.PositiveIntegerField(default=0, verbose_name="Camas/plazas totales")
    estado = models.CharField(
        max_length=30,
        choices=Estado.choices,
        default=Estado.BORRADOR,
        db_index=True,
        verbose_name="Estado",
    )

    class Meta:
        verbose_name = "Dispositivo"
        verbose_name_plural = "Dispositivos"
        ordering = ["nombre"]
        indexes = [
            models.Index(fields=["tipo", "estado"]),
            models.Index(fields=["nombre", "estado"]),
            models.Index(fields=["nombre", "localidad"]),
        ]

    def __str__(self):
        return f"{self.codigo} · {self.nombre}"


class HorarioDispositivo(TimeStamped):
    """Una franja de atención del dispositivo: un día de la semana, desde y hasta (P3).

    Un día puede tener varias franjas («lunes 9 a 12 y 13 a 18»). Que no se superpongan y
    que el inicio sea anterior al fin **no** lo dice el esquema: lo sostiene
    `programas.services.horarios_dispositivo`, que reemplaza el conjunto entero dentro del
    guardado del legajo. `Dispositivo.horarios` queda como el resumen en texto de estas
    franjas, que es lo que leen P4 y el padrón.
    """

    class Dia(models.IntegerChoices):
        LUNES = 1, "Lunes"
        MARTES = 2, "Martes"
        MIERCOLES = 3, "Miércoles"
        JUEVES = 4, "Jueves"
        VIERNES = 5, "Viernes"
        SABADO = 6, "Sábado"
        DOMINGO = 7, "Domingo"

    dispositivo = models.ForeignKey(
        Dispositivo,
        on_delete=models.CASCADE,
        related_name="franjas_horarias",
        verbose_name="Dispositivo",
    )
    dia = models.PositiveSmallIntegerField(choices=Dia.choices, verbose_name="Día")
    hora_desde = models.TimeField(verbose_name="Desde")
    hora_hasta = models.TimeField(verbose_name="Hasta")

    class Meta:
        verbose_name = "Franja horaria del dispositivo"
        verbose_name_plural = "Franjas horarias del dispositivo"
        # Por `dispositivo_id`: ver el comentario del ordering de Sector.
        ordering = ["dispositivo_id", "dia", "hora_desde"]

    def __str__(self):
        return f"{self.get_dia_display()} {self.hora_desde:%H:%M}–{self.hora_hasta:%H:%M}"


class AsignacionDispositivo(TimeStamped):
    """Alcance fino de un rol sobre un dispositivo concreto (vía vieja, retirada).

    Ya no se lee ni se escribe desde esta release: el alcance lo da el Equipo
    (``MiembroEquipoDispositivo``). El modelo y la tabla quedan hasta el DeleteModel de dos
    releases después (expand/contract).
    """

    dispositivo = models.ForeignKey(
        Dispositivo,
        on_delete=models.CASCADE,
        related_name="asignaciones_roles",
        verbose_name="Dispositivo",
    )
    rol = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name="asignaciones_dispositivos",
        verbose_name="Rol",
    )
    activo = models.BooleanField(default=True, db_index=True, verbose_name="Activo")

    class Meta:
        verbose_name = "Asignación a dispositivo"
        verbose_name_plural = "Asignaciones a dispositivos"
        ordering = ["dispositivo", "rol"]
        constraints = [
            models.UniqueConstraint(
                fields=["dispositivo", "rol"],
                name="asignacion_dispositivo_unica_por_rol",
            )
        ]

    def __str__(self):
        return f"{self.rol} → {self.dispositivo}"


class MiembroEquipoDispositivo(TimeStamped):
    """Una persona del Equipo de un dispositivo, con el rol con el que trabaja ahí (Cambio 410).

    Es el alcance fino por **persona**: varias filas por dispositivo, y una misma persona puede
    estar con roles distintos en dispositivos distintos. La baja es ``activo=False`` (volver a
    sumarla reactiva la fila). ``es_responsable`` marca a quienes arman el Equipo.

    ``alcance`` y ``edificios`` (alcance por edificio, PR 1: solo los datos, ninguna regla los lee todavía):
    ``alcance`` NULL equivale a ``INSTITUCION`` (todas las filas existentes) y ``edificios`` solo
    tiene sentido con ``EDIFICIOS``. ``tipo_contratacion`` es del puesto (la fila), no del perfil de la
    persona; NULL se muestra como «Sin dato».
    """

    class Alcance(models.TextChoices):
        INSTITUCION = "INSTITUCION", "Toda la institución"
        EDIFICIOS = "EDIFICIOS", "Edificios"

    class TipoContratacion(models.TextChoices):
        BECADO = "BECADO", "Becado"
        LOCACION = "LOCACION", "Contrato de locación"
        SERVICIO = "SERVICIO", "Contrato de servicio"
        PLANTA_PERMANENTE = "PLANTA_PERMANENTE", "Planta permanente"

    dispositivo = models.ForeignKey(
        Dispositivo,
        on_delete=models.CASCADE,
        related_name="equipo",
        verbose_name="Dispositivo",
    )
    usuario = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="equipos_dispositivos",
        verbose_name="Persona",
    )
    rol = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name="miembros_equipo_dispositivos",
        verbose_name="Rol",
    )
    es_responsable = models.BooleanField(default=False, verbose_name="Es responsable")
    activo = models.BooleanField(default=True, db_index=True, verbose_name="Activo")
    alcance = models.CharField(max_length=12, choices=Alcance.choices, null=True, blank=True, verbose_name="Alcance")
    edificios = models.ManyToManyField("Edificio", blank=True, related_name="miembros_equipo", verbose_name="Edificios")
    tipo_contratacion = models.CharField(
        max_length=20, choices=TipoContratacion.choices, null=True, blank=True, verbose_name="Tipo de contratación"
    )

    class Meta:
        verbose_name = "Miembro del equipo de un dispositivo"
        verbose_name_plural = "Miembros del equipo de dispositivos"
        ordering = ["dispositivo", "usuario", "rol"]
        constraints = [
            # No condicional: MySQL/MariaDB no soportan las condicionales.
            models.UniqueConstraint(
                fields=["dispositivo", "usuario", "rol"],
                name="miembro_equipo_dispositivo_unico",
            )
        ]

    def __str__(self):
        return f"{self.usuario} · {self.rol} → {self.dispositivo}"


class TrazaDispositivoQuerySet(models.QuerySet):
    """Evita vías masivas de mutación para una auditoría solo-aditiva."""

    def update(self, **kwargs):
        raise ValidationError("Las trazas de dispositivos son inmutables.")

    def delete(self):
        raise ValidationError("Las trazas de dispositivos no se eliminan.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Las trazas de dispositivos son inmutables.")


class TrazaDispositivoManager(models.Manager.from_queryset(TrazaDispositivoQuerySet)):
    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Las trazas de dispositivos son inmutables.")

    def registrar(
        self, dispositivo, usuario, accion, *, estado_anterior="", estado_nuevo="", detalle="", edificio_id=None
    ):
        """La única forma de escribir una traza: aditiva e inmutable. ``edificio_id`` atribuye la traza al edificio (Cambio 573)."""

        return self.create(
            dispositivo=dispositivo,
            usuario=usuario,
            accion=accion,
            estado_anterior=estado_anterior,
            estado_nuevo=estado_nuevo,
            detalle=detalle,
            edificio_id=edificio_id,
        )


class TrazaDispositivo(models.Model):
    """Historial inmutable de altas, cambios y validaciones del dispositivo."""

    dispositivo = models.ForeignKey(
        Dispositivo,
        on_delete=models.PROTECT,
        related_name="trazas",
        verbose_name="Dispositivo",
    )
    usuario = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="trazas_dispositivos",
        verbose_name="Usuario",
    )
    creado_en = models.DateTimeField(auto_now_add=True, verbose_name="Fecha")
    accion = models.CharField(max_length=40, verbose_name="Acción")
    estado_anterior = models.CharField(max_length=30, blank=True, verbose_name="Estado anterior")
    estado_nuevo = models.CharField(max_length=30, blank=True, verbose_name="Estado nuevo")
    detalle = models.TextField(blank=True, verbose_name="Detalle")
    # El edificio del sector de la plaza o del sector en el momento del evento (Cambio 573): atribuye la traza sin
    # depender del nombre del sector. NULL en las anteriores (se atribuyen por el texto) y en las que no son de edificio.
    edificio = models.ForeignKey(
        "Edificio",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="trazas_dispositivo",
        verbose_name="Edificio",
    )
    objects = TrazaDispositivoManager()

    class Meta:
        verbose_name = "Traza de dispositivo"
        verbose_name_plural = "Trazas de dispositivos"
        ordering = ["creado_en", "id"]
        indexes = [
            # El feed del historial cuenta y filtra por dispositivo y acción (Cambio 573): sin esto, full scan.
            models.Index(fields=["dispositivo", "accion"], name="traza_disp_dispositivo_accion"),
        ]
        base_manager_name = "objects"
        default_manager_name = "objects"

    def __str__(self):
        return f"{self.dispositivo} · {self.accion}"

    @property
    def detalle_legible(self):
        """Presenta cambios de campos sin exponer el JSON de auditoría."""

        try:
            cambios = json.loads(self.detalle)
        except (TypeError, json.JSONDecodeError):
            return self.detalle
        if not isinstance(cambios, dict):
            return self.detalle
        return " · ".join(
            f"{campo}: {valores.get('anterior', '—')} → {valores.get('nuevo', '—')}"
            for campo, valores in cambios.items()
            if isinstance(valores, dict)
        )

    @staticmethod
    def _estado_legible(estado):
        if not estado:
            return "—"
        try:
            return Dispositivo.Estado(estado).label
        except ValueError:
            return estado

    @property
    def estado_anterior_legible(self):
        return self._estado_legible(self.estado_anterior)

    @property
    def estado_nuevo_legible(self):
        return self._estado_legible(self.estado_nuevo)

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Las trazas de dispositivos son inmutables.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Las trazas de dispositivos no se eliminan.")


class Edificio(TimeStamped):
    """El inmueble donde funcionan una o más instituciones (MVP v2, etapa 1).

    Es la unidad del **relevamiento edilicio**: un predio compartido se releva una vez y
    el resultado lo ven todas las instituciones que lo ocupan (decisión del PM del
    08/10/2026). Por eso la relación con `Dispositivo` es de varios a varios: el predio
    relevado en Resistencia aloja al parador, al geriátrico y a Sotai, y una misma
    institución puede ocupar más de un inmueble.

    Lo que **no** entra acá, porque es de la Versión 2 completa y no del MVP: tenencia,
    servicios, estado físico y plano.
    """

    codigo = models.CharField(max_length=50, unique=True, verbose_name="Código del edificio")
    nombre = models.CharField(max_length=200, db_index=True, verbose_name="Nombre")
    # Domicilio normalizado: `Dispositivo.domicilio` es una sola línea libre, que no se
    # puede buscar ni comparar entre instituciones del mismo predio. Acá cada parte va en
    # su campo.
    calle = models.CharField(max_length=160, blank=True, verbose_name="Calle")
    numero = models.CharField(max_length=20, blank=True, verbose_name="Número")
    piso_departamento = models.CharField(max_length=40, blank=True, verbose_name="Piso/Departamento")
    localidad = models.CharField(max_length=120, blank=True, db_index=True, verbose_name="Localidad")
    provincia = models.CharField(max_length=120, blank=True, default="Chaco", verbose_name="Provincia")
    codigo_postal = models.CharField(max_length=10, blank=True, verbose_name="Código postal")
    latitud = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, verbose_name="Latitud")
    longitud = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, verbose_name="Longitud")
    activo = models.BooleanField(default=True, verbose_name="Activo")
    # Varios a varios sin modelo intermedio: el vínculo no tiene atributos propios. Todo
    # lo que se podría colgar de él —tenencia, servicios, relevamiento— es del edificio,
    # no del par (edificio, institución).
    dispositivos = models.ManyToManyField(
        Dispositivo,
        blank=True,
        related_name="edificios",
        verbose_name="Instituciones que lo ocupan",
    )

    class Meta:
        verbose_name = "Edificio"
        verbose_name_plural = "Edificios"
        ordering = ["nombre"]

    def __str__(self):
        return f"{self.codigo} · {self.nombre}"

    @property
    def domicilio_completo(self):
        """El domicilio normalizado en una línea, salteando las partes vacías."""

        calle_y_numero = " ".join(parte for parte in (self.calle, self.numero) if parte)
        partes = (calle_y_numero, self.piso_departamento, self.localidad, self.provincia)
        return " · ".join(parte for parte in partes if parte)


class Sector(TimeStamped):
    """La organización operativa de la institución: una habitación, un pabellón, un servicio o un turno.

    Cuelga del **dispositivo** —el edificio es el inmueble, el sector es cómo la institución
    ordena su capacidad adentro— y además **se ubica en uno de los edificios que ese
    dispositivo ocupa** (`edificio`, Cambio 429). Dos instituciones del mismo predio tienen
    sectores propios: el sector es del dispositivo, el edificio solo dice dónde está.

    `capacidad` es la cifra **declarada** —la que dice el legajo—, no la real: la
    capacidad operativa sale de contar las plazas y la deriva el servicio único de
    cálculo. Tenerlas separadas es lo que permite ver dónde el papel y el mapa no
    coinciden.
    """

    class Tipo(models.TextChoices):
        HABITACION = "HABITACION", "Habitación"
        PABELLON = "PABELLON", "Pabellón"
        SERVICIO = "SERVICIO", "Servicio"
        TURNO = "TURNO", "Turno"
        OTRO = "OTRO", "Otro"

    dispositivo = models.ForeignKey(
        Dispositivo,
        on_delete=models.PROTECT,
        related_name="sectores",
        verbose_name="Dispositivo",
    )
    # Nulo en la base (contrato de migraciones: la release vieja sigue dando de alta sectores sin
    # edificio) y obligatorio en el alta, que lo exige `programas.services.plazas`. Sale de los
    # edificios vinculados al dispositivo: un sector no puede estar en un inmueble que la
    # institución no ocupa. Un sector anterior al campo queda sin edificio hasta que un
    # administrador lo asigne (Cambio 429).
    edificio = models.ForeignKey(
        "Edificio",
        on_delete=models.PROTECT,
        related_name="sectores",
        null=True,
        blank=True,
        verbose_name="Edificio",
    )
    nombre = models.CharField(max_length=120, verbose_name="Nombre")
    tipo = models.CharField(
        max_length=20,
        choices=Tipo.choices,
        default=Tipo.OTRO,
        verbose_name="Tipo de sector",
    )
    perfil = models.CharField(max_length=120, blank=True, verbose_name="Perfil de la población")
    capacidad = models.PositiveIntegerField(default=0, verbose_name="Capacidad declarada")
    condiciones_uso = models.TextField(blank=True, verbose_name="Condiciones de uso")
    activo = models.BooleanField(default=True, verbose_name="Activo")
    # La zona se organiza en piezas (`Pieza`) y no en camas sueltas. Se elige al crearla.
    por_piezas = models.BooleanField(default=False, db_default=False, verbose_name="Organizado en piezas")

    class Meta:
        verbose_name = "Sector"
        verbose_name_plural = "Sectores"
        # Por `dispositivo_id`, no por `dispositivo`: ordenar por la FK hace que Django
        # use el `Meta.ordering` del modelo relacionado y encadene JOINs (Plaza ->
        # Sector -> Dispositivo), con lo que cada listado paga dos JOIN de mas y termina
        # ordenado por el nombre del dispositivo, que nadie pidio.
        ordering = ["dispositivo_id", "nombre"]
        # El nombre es unico solo entre los sectores ACTIVOS del dispositivo: uno dado de baja libera
        # el suyo. MySQL y MariaDB no tienen UNIQUE condicional (Django descarta la `condition` en
        # silencio y SQLite si la crea), asi que la regla vive en `programas.services.plazas`
        # (`_exigir_nombre_libre`), bajo el bloqueo de la fila del dispositivo.
        indexes = [models.Index(fields=["dispositivo", "activo"])]

    def __str__(self):
        return f"{self.dispositivo.codigo} · {self.nombre}"


class Pieza(TimeStamped):
    """Una pieza dentro de un sector organizado en piezas: agrupa camas.

    ``compartida`` decide qué pasa con las camas que sobran cuando alguien ocupa una: en una pieza
    compartida siguen libres; en una que no se comparte quedan **bloqueadas** para otra familia. El
    bloqueo no se guarda: lo deriva `programas.services.ocupacion`, igual que «ocupada».
    """

    sector = models.ForeignKey(Sector, on_delete=models.PROTECT, related_name="piezas", verbose_name="Sector")
    numero = models.PositiveIntegerField(verbose_name="Número")
    compartida = models.BooleanField(default=False, db_default=False, verbose_name="Se comparte")

    class Meta:
        verbose_name = "Pieza"
        verbose_name_plural = "Piezas"
        ordering = ["sector_id", "numero"]
        constraints = [models.UniqueConstraint(fields=["sector", "numero"], name="pieza_numero_unico_por_sector")]

    def __str__(self):
        return f"Pieza {self.numero}"


class PlazaActivaManager(models.Manager):
    """El manager por defecto de `Plaza`: solo las plazas activas (Cambio 479).

    Una plaza dada de baja no existe para la operación —mapa, censo, ingreso, reservas,
    Emergencia—, así que se la saca en el manager y no en cada consulta: una lectura que se
    olvidara del filtro la volvería a ofrecer para alojar. Lo que sí la necesita (la unicidad
    del código, la lista de bajas, la reactivación, el admin) usa `Plaza.todas`. Las relaciones
    hacia la plaza (`estadia.plaza`, `movimiento.plaza_origen`) van por el manager base, que no
    filtra: la historia sigue viendo la plaza dada de baja.
    """

    def get_queryset(self):
        return super().get_queryset().filter(activa=True)


class Plaza(TimeStamped):
    """La unidad de capacidad dentro del sector: una cama, un cupo o un turno.

    **El estado que se guarda es el operativo —en servicio o fuera de servicio con su
    motivo—, que es lo único que alguien decide.** La ocupación no se tipea: ocupada,
    reservada y prestada se derivan de las estadías y sus movimientos, y las calcula el
    servicio único de cálculo de la etapa 1 (F5 del mockup: «todo lo numérico es
    derivado»). Guardar acá un estado «OCUPADA» sería un segundo origen de verdad, que se
    desincroniza con el primer egreso que falle a mitad de camino.
    """

    class Tipo(models.TextChoices):
        CAMA = "CAMA", "Cama"
        CUPO = "CUPO", "Cupo"
        TURNO = "TURNO", "Turno"

    class Estado(models.TextChoices):
        OPERATIVA = "OPERATIVA", "Operativa"
        FUERA_SERVICIO = "FUERA_SERVICIO", "Fuera de servicio"

    sector = models.ForeignKey(
        Sector,
        on_delete=models.PROTECT,
        related_name="plazas",
        verbose_name="Sector",
    )
    # La pieza de la cama, solo en sectores organizados en piezas. Nula en el resto.
    pieza = models.ForeignKey(
        Pieza,
        on_delete=models.PROTECT,
        related_name="plazas",
        null=True,
        blank=True,
        verbose_name="Pieza",
    )
    codigo = models.CharField(max_length=50, verbose_name="Código")
    tipo = models.CharField(
        max_length=10,
        choices=Tipo.choices,
        default=Tipo.CAMA,
        verbose_name="Tipo de plaza",
    )
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.OPERATIVA,
        verbose_name="Estado operativo",
    )
    motivo_fuera_servicio = models.CharField(
        max_length=200,
        blank=True,
        verbose_name="Motivo del fuera de servicio",
    )
    # Baja lógica (Cambio 479): la plaza desmantelada sale del mapa y del total sin perder su
    # historia. Con estadías y movimientos que la apuntan con `PROTECT`, borrarla no es opción.
    activa = models.BooleanField(default=True, db_default=True, verbose_name="Activa")

    objects = PlazaActivaManager()
    todas = models.Manager()

    class Meta:
        verbose_name = "Plaza"
        verbose_name_plural = "Plazas"
        # Por `sector_id`: ver el comentario del ordering de Sector.
        ordering = ["sector_id", "codigo"]
        constraints = [
            models.UniqueConstraint(fields=["sector", "codigo"], name="plaza_codigo_unico_por_sector"),
            models.CheckConstraint(
                condition=~models.Q(estado="FUERA_SERVICIO") | ~models.Q(motivo_fuera_servicio=""),
                name="plaza_fuera_de_servicio_con_motivo",
            ),
        ]
        indexes = [models.Index(fields=["sector", "estado"])]

    def __str__(self):
        return f"{self.sector} · {self.codigo}"

    @property
    def operativa(self):
        return self.estado == self.Estado.OPERATIVA

    def clean(self):
        super().clean()
        if self.estado == self.Estado.FUERA_SERVICIO and not self.motivo_fuera_servicio.strip():
            raise ValidationError({"motivo_fuera_servicio": "Sacar una plaza de servicio exige un motivo."})
        tipo_dispositivo = self.sector.dispositivo.tipo if self.sector_id else None
        if tipo_dispositivo is not None and not tipo_dispositivo.admite_tipo_de_plaza(self.tipo):
            raise ValidationError(
                {"tipo": f"El tipo «{tipo_dispositivo.nombre}» no admite plazas de tipo {self.get_tipo_display()}."}
            )
