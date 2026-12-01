import colorsys
import re

CSS_NAMED_COLORS = {
    "red": "FF0000",
    "blue": "3B82F6",
    "green": "009900",
    "yellow": "FFFF00",
    "orange": "F25C05",
    "purple": "A855F7",
    "pink": "EC4899",
    "cyan": "00B0F0",
    "teal": "14B8A6",
    "indigo": "6366F1",
    "gray": "767171",
    "grey": "767171",
}


def normalizar_hex6(color_valor: str | None, default_hex: str = "0284C7") -> str:
    """Devuelve 6 caracteres hexadecimales en mayúsculas (sin #), p. ej. '00B0F0'."""
    raw = (color_valor or "").strip().lstrip("#")
    if len(raw) == 3 and re.fullmatch(r"[0-9a-fA-F]{3}", raw):
        return "".join(c * 2 for c in raw).upper()
    if len(raw) == 6 and re.fullmatch(r"[0-9a-fA-F]{6}", raw):
        return raw.upper()
    named = CSS_NAMED_COLORS.get(raw.lower())
    if named:
        return named
    return default_hex.lstrip("#").upper()


def generar_paleta_categoria(hex_color: str | None, default_hex: str = "#0284c7") -> dict[str, str]:
    """
    Usa el color sólido real de la categoría y calcula el color de letra
    (negro o blanco) con mayor contraste según luminancia relativa WCAG.
    Incluye formatos #RRGGBB (HTML/PDF) y FFRRGGBB (openpyxl/Excel).
    """
    hex6 = normalizar_hex6(hex_color, default_hex=default_hex)
    r = int(hex6[0:2], 16) / 255.0
    g = int(hex6[2:4], 16) / 255.0
    b = int(hex6[4:6], 16) / 255.0

    # Borde ligeramente más oscuro del mismo tono para delimitar la tarjeta PDF
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    br, bg, bb = colorsys.hls_to_rgb(h, max(0.15, l * 0.78), s)
    border_hex6 = f"{round(br * 255):02X}{round(bg * 255):02X}{round(bb * 255):02X}"

    def channel_lum(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    luminance = (
        0.2126 * channel_lum(r)
        + 0.7152 * channel_lum(g)
        + 0.0722 * channel_lum(b)
    )

    # Umbral exacto de contraste WCAG (sqrt(1.05 * 0.05) - 0.05 ≈ 0.179)
    if luminance > 0.179:
        text_hex6 = "000000"
        subtext_hex6 = "1E293B"
    else:
        text_hex6 = "FFFFFF"
        subtext_hex6 = "F1F5F9"

    return {
        "bg": f"#{hex6.lower()}",
        "border": f"#{border_hex6.lower()}",
        "text": f"#{text_hex6.lower()}",
        "subtext": f"#{subtext_hex6.lower()}",
        # Formatos ARGB para openpyxl (Excel)
        "excel_bg": f"FF{hex6}",
        "excel_text": f"FF{text_hex6}",
    }

def _hex_a_rgb(color_str: str):
    if not color_str:
        return None
    s = color_str.strip()
    if not s.startswith('#'):
        s = f'#{s}'
    if re.fullmatch(r'#[0-9a-fA-F]{6}', s):
        return tuple(int(s[i:i + 2], 16) for i in (1, 3, 5))
    return None


def _estilo_fila_categoria(record):
    categoria = getattr(record, 'categoria', None)
    if not categoria or not categoria.color:
        return {}

    rgb = _hex_a_rgb(categoria.color)
    if rgb:
        r, g, b = rgb
        # Mezcla ~22% del color de categoría con 78% blanco para mantener buen contraste con texto oscuro
        sr = int(r * 0.22 + 255 * 0.78)
        sg = int(g * 0.22 + 255 * 0.78)
        sb = int(b * 0.22 + 255 * 0.78)
        bg_suave = f'rgb({sr}, {sg}, {sb})'
        borde = f'rgb({r}, {g}, {b})'
        return {
            'style': f'background-color: {bg_suave}; border-left: 4px solid {borde};',
            'data-categoria-color': categoria.color,
        }

    # Fallback si guardaron un nombre de color en lugar de hex
    return {
        'style': f'border-left: 4px solid {categoria.color};',
        'data-categoria-color': categoria.color,
    }

def generar_paleta_pastel_impresion(hex_color: str | None, default_hex: str = '#2563eb') -> dict[str, str]:
    """
    Transforma un color hexadecimal en una variante pastel apta para impresión
    y calcula dinámicamente el color de texto con mayor legibilidad (WCAG).
    """
    raw = (hex_color or '').strip().lstrip('#')
    if len(raw) == 3:
        raw = ''.join(c * 2 for c in raw)

    if len(raw) != 6:
        raw = default_hex.lstrip('#')

    try:
        r = int(raw[0:2], 16) / 255.0
        g = int(raw[2:4], 16) / 255.0
        b = int(raw[4:6], 16) / 255.0
    except ValueError:
        r, g, b = (37 / 255.0, 99 / 255.0, 235 / 255.0)

    # Convertir RGB -> HLS para suavizar saturación y subir luminosidad a tono pastel
    h, l, s = colorsys.rgb_to_hls(r, g, b)

    # Si es prácticamente gris/negro/blanco, mantenemos baja saturación
    pastel_s = min(s, 0.55) if s > 0.08 else s
    # Llevamos la luminosidad a un rango pastel claro (entre 0.80 y 0.88)
    pastel_l = max(0.82, min(0.88, 0.78 + (l * 0.10)))

    pr, pg, pb = colorsys.hls_to_rgb(h, pastel_l, pastel_s)

    # Color de borde un poco más marcado del mismo matiz para delimitar la tarjeta
    border_l = max(0.45, pastel_l - 0.32)
    br, bg, bb = colorsys.hls_to_rgb(h, border_l, min(s, 0.65))

    def to_hex(red: float, green: float, blue: float) -> str:
        return f"#{round(red * 255):02x}{round(green * 255):02x}{round(blue * 255):02x}"

    # Luminancia relativa sRGB (WCAG 2.1) para elegir texto oscuro o claro
    def channel_lum(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    luminance = (
        0.2126 * channel_lum(pr)
        + 0.7152 * channel_lum(pg)
        + 0.0722 * channel_lum(pb)
    )

    # Umbral de contraste: si luminance > 0.42 el fondo es claro -> texto oscuro
    if luminance > 0.42:
        text_color = '#0f172a'       # Slate 900 (alto contraste sobre pastel/amarillo)
        subtext_color = '#334155'    # Slate 700 para etiquetas secundarias
    else:
        text_color = '#ffffff'
        subtext_color = '#e2e8f0'

    return {
        'bg': to_hex(pr, pg, pb),
        'border': to_hex(br, bg, bb),
        'text': text_color,
        'subtext': subtext_color,
    }