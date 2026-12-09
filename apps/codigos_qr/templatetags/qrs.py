from django import template

from apps.codigos_qr.utils import obtener_qr_data_uri

register = template.Library()


@register.filter
def qr_data_uri(codigo_qr):
    return obtener_qr_data_uri(codigo_qr)