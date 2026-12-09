import logging

from django.contrib.auth.signals import user_logged_in
from django.db.models.signals import pre_save, post_save, pre_delete
from django.dispatch import receiver

from apps.core.utils.network import get_client_ip
from .middleware import get_current_user, get_current_ip
from .models import UserAccessLog, AuditLog
from .utils import model_to_dict_simple

logger = logging.getLogger("auditoria.signals")

EXCLUDED_MODELS = {
    AuditLog,
    UserAccessLog,
}

# Apps internas de Django (y librerías comunes como Celery) que no suelen auditarse
EXCLUDED_APP_LABELS = {
    "admin",
    "contenttypes",
    "sessions",
    "migrations",
    # "auth",  # Descomenta si tampoco quieres auditar Group/Permission/User
    # "django_celery_beat",
    # "django_celery_results",
}


def _should_skip_audit(sender, raw: bool = False) -> bool:
    """
    Determina si se debe omitir la auditoría para este modelo o ejecución.
    """
    if raw:
        return True

    if sender in EXCLUDED_MODELS:
        return True

    if sender._meta.app_label in EXCLUDED_APP_LABELS:
        return True

    # Ignora procesos automatizados (Celery, comandos, scripts) sin usuario autenticado
    user = get_current_user()
    if not user or not getattr(user, "is_authenticated", False):
        return True

    return False


@receiver(user_logged_in)
def log_user_login(sender, request, user, **kwargs):
    ip = get_client_ip(request)
    logger.info("User login | user=%s | ip=%s", user.pk, ip)

    UserAccessLog.objects.create(
        user=user,
        ip_address=ip,
        path="LOGIN",
        method="AUTH",
        user_agent=request.META.get("HTTP_USER_AGENT", ""),
    )


@receiver(pre_save)
def audit_pre_save(sender, instance, raw=False, **kwargs):
    if _should_skip_audit(sender, raw=raw):
        return

    if not instance.pk:
        instance._old_data = None
        return

    try:
        old_instance = sender.objects.get(pk=instance.pk)
        instance._old_data = model_to_dict_simple(old_instance)
    except sender.DoesNotExist:
        instance._old_data = None
    except Exception:
        logger.exception(
            "Error getting old_data | model=%s | pk=%s",
            sender.__name__,
            instance.pk,
        )
        instance._old_data = None


@receiver(post_save)
def audit_post_save(sender, instance, created, raw=False, **kwargs):
    if _should_skip_audit(sender, raw=raw):
        return

    action = "CREATE" if created else "UPDATE"
    user = get_current_user()
    ip = get_current_ip()

    logger.info(
        "%s | model=%s | pk=%s | user=%s | ip=%s",
        action,
        sender.__name__,
        instance.pk,
        user,
        ip,
    )

    try:
        AuditLog.objects.create(
            user=user,
            ip_address=ip,
            action=action,
            app_label=sender._meta.app_label,
            model_name=sender.__name__,
            object_id=str(instance.pk),
            old_data=getattr(instance, "_old_data", None),
            new_data=model_to_dict_simple(instance),
        )
    except Exception:
        logger.exception(
            "Error creating AuditLog | model=%s | pk=%s",
            sender.__name__,
            instance.pk,
        )


@receiver(pre_delete)
def audit_pre_delete(sender, instance, **kwargs):
    if _should_skip_audit(sender):
        return

    user = get_current_user()
    ip = get_current_ip()

    logger.warning(
        "DELETE | model=%s | pk=%s | user=%s | ip=%s",
        sender.__name__,
        instance.pk,
        user,
        ip,
    )

    try:
        AuditLog.objects.create(
            user=user,
            ip_address=ip,
            action="DELETE",
            app_label=sender._meta.app_label,
            model_name=sender.__name__,
            object_id=str(instance.pk),
            old_data=model_to_dict_simple(instance),
            new_data=None,
        )
    except Exception:
        logger.exception(
            "Error creating DELETE AuditLog | model=%s | pk=%s",
            sender.__name__,
            instance.pk,
        )