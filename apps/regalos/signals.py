from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from apps.regalos.models import Regalo
from apps.regalos.tasks import descargar_imagen_regalo_task


@receiver(post_save, sender=Regalo)
def auto_descargar_imagen(sender, instance, created, **kwargs):
    """
    Lanza la descarga de imagen en Celery cuando:
    1) Se crea un Regalo sin imagen.
    2) Se actualiza un Regalo sin imagen y cambia su 'nombre'.
    """
    update_fields = kwargs.get('update_fields')
    if update_fields and 'imagen' in update_fields:
        return

    if not instance.nombre:
        return

    if not instance.imagen:
        transaction.on_commit(
            lambda: descargar_imagen_regalo_task.delay(instance.pk, instance.nombre)
        )
