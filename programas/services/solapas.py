from ..models import InscripcionPrograma
from .inscripciones import activar_inscripcion


class SolapasService:
    """Alta y cierre de la inscripción de una persona a un programa.

    El nombre quedó de cuando armaba también las solapas del legajo; hoy las arma ``programas.services.legajo``.
    """

    @classmethod
    def crear_inscripcion_directa(cls, ciudadano, programa, responsable, notas=""):
        existe = InscripcionPrograma.objects.filter(
            ciudadano=ciudadano,
            programa=programa,
            estado__in=["ACTIVO", "EN_SEGUIMIENTO"],
        ).exists()
        if existe:
            raise ValueError(f"El ciudadano ya tiene una inscripción activa en {programa.nombre}")
        # Con una inscripción previa no activa la fila ya existe (`unique_together`):
        # se revive en vez de crear otra, que daba `IntegrityError` (LEG-02).
        return activar_inscripcion(ciudadano, programa, via="DIRECTO", usuario=responsable, notas=notas)

    @classmethod
    def cerrar_inscripcion(cls, inscripcion, motivo_cierre, usuario):
        from django.utils import timezone

        if inscripcion.estado == "CERRADO":
            raise ValueError("La inscripción ya está cerrada")
        inscripcion.estado = "CERRADO"
        inscripcion.fecha_cierre = timezone.localdate()
        inscripcion.motivo_cierre = motivo_cierre
        nota_cierre = (
            f"\n\n[{timezone.now().strftime('%d/%m/%Y %H:%M')}] "
            f"Cerrado por {usuario.get_full_name() or usuario.username}\n"
            f"Motivo: {motivo_cierre}"
        )
        inscripcion.notas += nota_cierre
        inscripcion.save()
