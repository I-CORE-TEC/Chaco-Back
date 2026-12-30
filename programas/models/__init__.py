"""Los modelos de la app, partidos por producto.

Se importan siempre desde acá (`from programas.models import Formulario`): los módulos de
adentro son una división de archivos, no un contrato.
"""

from programas.models.apariencia import AparienciaLinkPublico
from programas.models.becas import (
    VINCULOS_LEGAJO,
    AliasLocalidadSiis,
    CanalFormulario,
    CatalogoSiisLocal,
    CupoSegmento,
    LocalidadSiis,
    OrigenRequisito,
    PresentacionCampo,
    ProgramaSiis,
    ProvinciaSiis,
    Segmento,
    Subsegmento,
    TipoCampo,
    _entero_o_none,
)
from programas.models.bitacora import (
    AdjuntoBitacora,
    EntradaBitacora,
    EntradaBitacoraManager,
    EntradaBitacoraQuerySet,
    FotoInspeccion,
    FotoInspeccionManager,
    FotoInspeccionQuerySet,
    InspeccionEdificio,
    TrazaInspeccion,
    TrazaInspeccionManager,
    TrazaInspeccionQuerySet,
    Turno,
    _relaciones_de_la_entrada_inmutables,
)
from programas.models.casos import (
    AdjuntoFormulario,
    AsignacionCoordinador,
    AsignacionReferente,
    AsignacionTerritorial,
    Formulario,
    ListaEspera,
    TracaFormulario,
)
from programas.models.comunes import (
    EliminableMixin,
    NoEliminadosManager,
    PausableMixin,
    RegistroPausa,
    ruta_adjunto_becas,
    ruta_padron_becas,
)
from programas.models.convocatorias import (
    CARACTERES_SIN_TEXTO,
    SIN_TEXTO_REGEX,
    Convocatoria,
    PadronHabilitado,
    PadronHabilitadoQuerySet,
    Relevamiento,
    q_con_identidad,
)
from programas.models.dispositivos import (
    AsignacionDispositivo,
    Dispositivo,
    Edificio,
    HorarioDispositivo,
    MiembroEquipoDispositivo,
    Pieza,
    Plaza,
    PlazaActivaManager,
    Sector,
    TipoDispositivo,
    TrazaDispositivo,
    TrazaDispositivoManager,
    TrazaDispositivoQuerySet,
)
from programas.models.emergencia_casos import (
    AdjuntoCaso,
    CasoEmergencia,
    ContactoCaso,
    Derivacion,
    DerivacionQuerySet,
    GrupoFamiliar,
    IntegranteGrupo,
    TrazaCaso,
    TrazaCasoManager,
    TrazaCasoQuerySet,
)
from programas.models.emergencia_configuracion import (
    SLAEmergencia,
    TipoKit,
    TrazaConfiguracion,
    TrazaConfiguracionManager,
    TrazaConfiguracionQuerySet,
)
from programas.models.emergencia_entregas import (
    EntregaKit,
    LineaEntrega,
    NumeradorEmergencia,
    TrazaEntrega,
    TrazaEntregaManager,
    TrazaEntregaQuerySet,
)
from programas.models.estadias import (
    Estadia,
    EstadiaQuerySet,
    MotivoEgreso,
    MovimientoEstadia,
    MovimientoEstadiaManager,
    MovimientoEstadiaQuerySet,
    ReservaPlaza,
    ReservaPlazaQuerySet,
)
from programas.models.formularios import (
    AdjuntoRespuestaAlta,
    AdjuntoRespuestaAltaEdificio,
    AdjuntoRespuestaEgreso,
    AdjuntoRespuestaIngreso,
    AdjuntoRespuestaRelevamiento,
    DisenoFormulario,
    ItemDiseno,
    MomentoFormulario,
    RespuestasAltaDispositivo,
    RespuestasAltaEdificio,
    RespuestasDeFormulario,
    RespuestasEgresoEstadia,
    RespuestasIngresoEstadia,
    RespuestasRelevamiento,
)
from programas.models.importacion import FilaImportacion, ImportacionRelevamiento
from programas.models.programa import DerivacionPrograma, InscripcionPrograma, Programa
from programas.models.requisitos import GrupoRequisito, PreguntaGlobal, RequisitoNativo
from programas.models.siis import AltaIntermediaSIIS, CorridaSiis, EnvioSIIS, ValidacionSIS
from programas.models.stock import MovimientoStock, OperacionStock, SaldoStock
