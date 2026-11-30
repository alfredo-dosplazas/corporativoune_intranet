import base64
from io import BytesIO
import logging
import qrcode
import requests
from django.conf import settings

logger = logging.getLogger(__name__)


def generar_qr_png_bytes(codigo: str) -> bytes:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=8,
        border=2,
    )
    qr.add_data(str(codigo))
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")

    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def normalizar_chat_id(telefono: str) -> str:
    digits = "".join(ch for ch in (telefono or "") if ch.isdigit())
    if len(digits) == 10:
        digits = f"521{digits}"
    return f"{digits}@c.us"


def _waha_headers() -> dict:
    headers = {"Content-Type": "application/json"}
    if getattr(settings, "WAHA_API_KEY", None):
        headers["X-Api-Key"] = settings.WAHA_API_KEY
    return headers


def extraer_lid_de_respuesta_waha(data: dict) -> str | None:
    if not isinstance(data, dict):
        return None
    for clave in ("lid", "to", "chatId"):
        val = data.get(clave)
        if isinstance(val, str) and val.endswith("@lid"):
            return val
    inner = data.get("_data") or {}
    if isinstance(inner, dict):
        for clave in ("lid", "to", "remoteJidAlt", "participantAlt"):
            val = inner.get(clave)
            if isinstance(val, str) and val.endswith("@lid"):
                return val
    return None


def resolver_telefono_desde_lid_waha(lid: str, session: str | None = None) -> list[str]:
    """
    Intenta consultar WAHA para obtener el número o chatId (@c.us) asociado a un @lid.
    Devuelve una lista de candidatos numéricos si la versión/motor de WAHA lo expone.
    """
    if not lid or not lid.endswith("@lid"):
        return []

    base_url = settings.WAHA_API_URL.rstrip("/")
    sess = session or getattr(settings, "WAHA_SESSION", "default")
    verify_ssl = getattr(settings, "WAHA_VERIFY_SSL", True)
    candidatos: list[str] = []

    endpoints = [
        f"{base_url}/api/{sess}/lids/{lid}",
        f"{base_url}/api/contacts",
    ]

    for url in endpoints:
        try:
            params = {"session": sess, "contactId": lid} if url.endswith("/contacts") else None
            r = requests.get(
                url,
                params=params,
                headers=_waha_headers(),
                timeout=8,
                verify=verify_ssl,
            )
            if r.status_code != 200:
                continue
            body = r.json()
            texto = str(body)
            # Busca identificadores tipo 5214611234567@c.us o números en el payload
            for token in texto.replace("'", '"').split('"'):
                if "@c.us" in token or "@s.whatsapp.net" in token:
                    dig = "".join(ch for ch in token.split("@")[0] if ch.isdigit())
                    if len(dig) >= 10 and dig not in candidatos:
                        candidatos.append(dig)
            if isinstance(body, dict):
                for campo in ("pn", "phoneNumber", "number", "jid", "id"):
                    val = body.get(campo)
                    if isinstance(val, str):
                        dig = "".join(ch for ch in val.split("@")[0] if ch.isdigit())
                        if len(dig) >= 10 and dig not in candidatos:
                            candidatos.append(dig)
        except requests.RequestException as exc:
            logger.debug("No se pudo resolver LID %s en %s: %s", lid, url, exc)

    return candidatos


def enviar_qr_whatsapp_waha(invitado) -> dict:
    if not invitado.telefono:
        raise ValueError(f"Invitado {invitado.pk} sin teléfono")

    png_bytes = generar_qr_png_bytes(invitado.codigo_qr)
    b64_data = base64.b64encode(png_bytes).decode("ascii")

    chat_id = normalizar_chat_id(invitado.telefono)
    caption = (
        f"Hola *{invitado.nombre_completo}*, este es tu código QR de acceso para "
        f"*{invitado.evento.nombre}*.\n\n"
        f"Por favor, responde *OK* a este mensaje para confirmar que lo recibiste."
    )

    url = f"{settings.WAHA_API_URL.rstrip('/')}/api/sendImage"
    payload = {
        "session": getattr(settings, "WAHA_SESSION", "default"),
        "chatId": chat_id,
        "file": {
            "mimetype": "image/png",
            "filename": f"qr_{invitado.codigo_qr}.png",
            "data": b64_data,
        },
        "caption": caption,
    }

    verify_ssl = getattr(settings, "WAHA_VERIFY_SSL", True)

    resp = requests.post(url, json=payload, headers=_waha_headers(), timeout=20, verify=verify_ssl)
    resp.raise_for_status()
    return resp.json()