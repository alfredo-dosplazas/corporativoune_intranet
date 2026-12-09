import base64
from io import BytesIO

from django.core.cache import cache

import qrcode


def generar_qr_base64(contenido):
    qr = qrcode.QRCode(box_size=10, border=2)
    qr.add_data(contenido)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode()


def obtener_qr_data_uri(codigo_qr: str, box_size: int = 5, border: int = 2, timeout: int = 86400 * 30) -> str:
    """
    Genera un QR en PNG base64 listo para <img src="..."> y lo cachea
    para no depender de servicios externos ni recalcular en cada render.
    """
    valor = str(codigo_qr or "").strip()
    if not valor:
        return ""

    cache_key = f"regalo_qr_b64:{valor}:s{box_size}:b{border}"

    def _build():
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=box_size,
            border=border,
        )
        qr.add_data(valor)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")

        buf = BytesIO()
        img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/png;base64,{b64}"

    return cache.get_or_set(cache_key, _build, timeout=timeout)
