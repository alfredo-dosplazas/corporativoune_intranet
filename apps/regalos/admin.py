import uuid
from django.contrib import admin, messages
from django.db.models import Count
from django.utils import timezone
from django.utils.html import format_html

from .models import (
    CategoriaRegalo,
    CorridaSorteo,
    DetalleCorridaSorteo,
    Evento,
    Invitado,
    Regalo,
)


class CategoriaRegaloInline(admin.TabularInline):
    model = CategoriaRegalo
    extra = 0
    fields = ("nombre", "color", "descripcion")
    show_change_link = True


class DetalleCorridaSorteoInline(admin.TabularInline):
    model = DetalleCorridaSorteo
    extra = 0
    can_delete = False
    readonly_fields = (
        "numero_regalo",
        "nombre_regalo",
        "categoria_nombre",
        "destacado",
        "ganador_nombre",
        "regalo",
        "invitado",
    )
    fields = (
        "numero_regalo",
        "nombre_regalo",
        "categoria_nombre",
        "ganador_nombre",
        "destacado",
    )

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Evento)
class EventoAdmin(admin.ModelAdmin):
    list_display = (
        "nombre",
        "slug",
        "empresa",
        "sede",
        "fecha_evento",
        "activo",
        "total_regalos",
        "total_invitados",
    )
    list_filter = ("activo", "empresa", "sede", "fecha_evento")
    search_fields = ("nombre", "slug", "empresa__nombre", "empresa__nombre_corto", "sede__nombre")
    prepopulated_fields = {"slug": ("nombre",)}
    ordering = ("-fecha_evento", "nombre")
    list_select_related = ("empresa", "sede")
    inlines = [CategoriaRegaloInline]
    actions = ["activar_eventos", "desactivar_eventos"]

    fieldsets = (
        (
            "Información del Evento",
            {
                "fields": ("nombre", "slug", "activo", "fecha_evento"),
            },
        ),
        (
            "Organización y Ubicación",
            {
                "fields": ("empresa", "sede"),
            },
        ),
    )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.annotate(
            _regalos_count=Count("regalos", distinct=True),
            _invitados_count=Count("invitados", distinct=True),
        )

    @admin.display(description="Regalos", ordering="_regalos_count")
    def total_regalos(self, obj):
        return obj._regalos_count

    @admin.display(description="Invitados", ordering="_invitados_count")
    def total_invitados(self, obj):
        return obj._invitados_count

    @admin.action(description="Marcar eventos seleccionados como Activos")
    def activar_eventos(self, request, queryset):
        updated = queryset.update(activo=True)
        self.message_user(request, f"{updated} evento(s) activado(s).", messages.SUCCESS)

    @admin.action(description="Marcar eventos seleccionados como Inactivos")
    def desactivar_eventos(self, request, queryset):
        updated = queryset.update(activo=False)
        self.message_user(request, f"{updated} evento(s) desactivado(s).", messages.WARNING)


@admin.register(CategoriaRegalo)
class CategoriaRegaloAdmin(admin.ModelAdmin):
    list_display = (
        "nombre",
        "evento",
        "muestra_color",
        "color",
        "total_regalos",
        "total_invitados",
    )
    list_filter = ("evento", "evento__empresa")
    search_fields = ("nombre", "descripcion", "evento__nombre", "evento__slug")
    ordering = ("evento__nombre", "nombre")
    list_select_related = ("evento", "evento__empresa")

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.annotate(
            _regalos_count=Count("regalos", distinct=True),
            _invitados_count=Count("invitados", distinct=True),
        )

    @admin.display(description="Color")
    def muestra_color(self, obj):
        color = obj.color or "#3b82f6"
        return format_html(
            '<span style="display:inline-block;width:16px;height:16px;border-radius:9999px;'
            'background:{};border:1px solid rgba(0,0,0,0.2);vertical-align:middle;"></span>',
            color,
        )

    @admin.display(description="Regalos", ordering="_regalos_count")
    def total_regalos(self, obj):
        return obj._regalos_count

    @admin.display(description="Invitados", ordering="_invitados_count")
    def total_invitados(self, obj):
        return obj._invitados_count


@admin.register(Regalo)
class RegaloAdmin(admin.ModelAdmin):
    list_display = (
        "numero",
        "nombre",
        "evento",
        "categoria",
        "destacado",
        "canjeado",
        "ganador_visible",
        "fecha_canje",
        "vista_imagen",
    )
    list_display_links = ("numero", "nombre")
    list_filter = ("canjeado", "destacado", "evento", "categoria")
    search_fields = (
        "nombre",
        "codigo_qr",
        "ganador_nombre",
        "invitado__primer_nombre",
        "invitado__segundo_nombre",
        "invitado__primer_apellido",
        "invitado__segundo_apellido",
        "evento__nombre",
    )
    ordering = ("evento__nombre", "numero")
    list_select_related = ("evento", "categoria", "invitado")
    autocomplete_fields = ("evento", "categoria", "invitado")
    readonly_fields = ("ganador_nombre", "fecha_canje", "vista_imagen_grande")
    list_per_page = 25
    actions = [
        "marcar_destacado",
        "quitar_destacado",
        "resetear_canje",
        "regenerar_codigo_qr",
    ]

    fieldsets = (
        (
            "Datos del Premio",
            {
                "fields": ("evento", "categoria", "numero", "nombre", "codigo_qr", "destacado"),
            },
        ),
        (
            "Imagen",
            {
                "fields": ("imagen", "vista_imagen_grande"),
            },
        ),
        (
            "Asignación y Canje",
            {
                "fields": ("canjeado", "invitado", "ganador_nombre", "fecha_canje"),
            },
        ),
    )

    @admin.display(description="Ganador")
    def ganador_visible(self, obj):
        if obj.invitado:
            return obj.invitado.nombre_completo
        return obj.ganador_nombre or "—"

    @admin.display(description="Img")
    def vista_imagen(self, obj):
        if not obj.imagen:
            return "—"
        return format_html(
            '<img src="{}" alt="{}" style="width:36px;height:36px;object-fit:cover;border-radius:6px;" />',
            obj.imagen.url,
            obj.nombre,
        )

    @admin.display(description="Vista previa")
    def vista_imagen_grande(self, obj):
        if not obj.imagen:
            return "Sin imagen cargada"
        return format_html(
            '<img src="{}" alt="{}" style="max-width:180px;max-height:180px;object-fit:contain;border-radius:8px;" />',
            obj.imagen.url,
            obj.nombre,
        )

    @admin.action(description="Marcar regalos seleccionados como Destacados")
    def marcar_destacado(self, request, queryset):
        updated = queryset.update(destacado=True)
        self.message_user(request, f"{updated} regalo(s) marcado(s) como destacado(s).", messages.SUCCESS)

    @admin.action(description="Quitar marca de Destacado")
    def quitar_destacado(self, request, queryset):
        updated = queryset.update(destacado=False)
        self.message_user(request, f"Se quitó destacado a {updated} regalo(s).", messages.INFO)

    @admin.action(description="Resetear canje (liberar premio y limpiar ganador)")
    def resetear_canje(self, request, queryset):
        updated = queryset.update(
            canjeado=False,
            fecha_canje=None,
            invitado=None,
            ganador_nombre=None,
        )
        self.message_user(request, f"Se reseteó el canje de {updated} regalo(s).", messages.WARNING)

    @admin.action(description="Regenerar código QR único")
    def regenerar_codigo_qr(self, request, queryset):
        count = 0
        for regalo in queryset:
            regalo.codigo_qr = str(uuid.uuid4())
            regalo.save(update_fields=["codigo_qr"])
            count += 1
        self.message_user(request, f"Se regeneró el QR de {count} regalo(s).", messages.SUCCESS)


@admin.register(Invitado)
class InvitadoAdmin(admin.ModelAdmin):
    list_display = (
        "nombre_completo",
        "evento",
        "categoria",
        "grupo",
        "telefono",
        "asistio",
        "confirmacion_recibida",
        "qr_enviado_en",
        "codigo_qr_corto",
        "vista_foto",
    )
    list_filter = (
        "asistio",
        "confirmacion_recibida",
        "evento",
        "categoria",
        "grupo",
    )
    search_fields = (
        "primer_nombre",
        "segundo_nombre",
        "primer_apellido",
        "segundo_apellido",
        "telefono",
        "grupo",
        "codigo_qr",
        "evento__nombre",
    )
    ordering = ("evento__nombre", "primer_apellido", "primer_nombre")
    list_select_related = ("evento", "categoria")
    autocomplete_fields = ("evento", "categoria")
    readonly_fields = ("codigo_qr", "vista_foto_grande")
    list_per_page = 25
    actions = [
        "marcar_asistencia",
        "quitar_asistencia",
        "marcar_confirmacion_recibida",
    ]

    fieldsets = (
        (
            "Identidad del Invitado",
            {
                "fields": (
                    "evento",
                    "categoria",
                    "primer_nombre",
                    "segundo_nombre",
                    "primer_apellido",
                    "segundo_apellido",
                    "grupo",
                ),
            },
        ),
        (
            "Fotografía y Código QR",
            {
                "fields": ("foto", "vista_foto_grande", "codigo_qr"),
            },
        ),
        (
            "WhatsApp y Asistencia",
            {
                "fields": (
                    "telefono",
                    "qr_enviado_en",
                    "confirmacion_recibida",
                    "confirmacion_recibida_en",
                    "asistio",
                ),
            },
        ),
        (
            "Observaciones",
            {
                "fields": ("observaciones",),
            },
        ),
    )

    @admin.display(description="QR")
    def codigo_qr_corto(self, obj):
        return str(obj.codigo_qr)[:8]

    @admin.display(description="Foto")
    def vista_foto(self, obj):
        if not obj.foto:
            return "—"
        return format_html(
            '<img src="{}" alt="{}" style="width:34px;height:34px;object-fit:cover;border-radius:9999px;" />',
            obj.foto.url,
            obj.nombre_completo,
        )

    @admin.display(description="Vista previa")
    def vista_foto_grande(self, obj):
        if not obj.foto:
            return "Sin fotografía"
        return format_html(
            '<img src="{}" alt="{}" style="max-width:150px;max-height:150px;object-fit:cover;border-radius:12px;" />',
            obj.foto.url,
            obj.nombre_completo,
        )

    @admin.action(description="Marcar asistencia de invitados seleccionados")
    def marcar_asistencia(self, request, queryset):
        updated = queryset.update(asistio=True)
        self.message_user(request, f"Asistencia registrada para {updated} invitado(s).", messages.SUCCESS)

    @admin.action(description="Quitar asistencia de invitados seleccionados")
    def quitar_asistencia(self, request, queryset):
        updated = queryset.update(asistio=False)
        self.message_user(request, f"Asistencia removida para {updated} invitado(s).", messages.INFO)

    @admin.action(description="Marcar confirmación de WhatsApp como recibida")
    def marcar_confirmacion_recibida(self, request, queryset):
        now = timezone.now()
        updated = queryset.update(confirmacion_recibida=True, confirmacion_recibida_en=now)
        self.message_user(request, f"Confirmación marcada para {updated} invitado(s).", messages.SUCCESS)


@admin.register(CorridaSorteo)
class CorridaSorteoAdmin(admin.ModelAdmin):
    list_display = (
        "evento",
        "numero_corrida",
        "es_actual",
        "es_remezcla",
        "total_invitados_participantes",
        "total_regalos_asignados",
        "ejecutado_por",
        "fecha_ejecucion",
        "hash_corto",
    )
    list_filter = ("es_actual", "es_remezcla", "evento", "fecha_ejecucion")
    search_fields = ("evento__nombre", "evento__slug", "hash_integridad", "ip_origen", "notas")
    ordering = ("evento__nombre", "-numero_corrida")
    list_select_related = ("evento", "ejecutado_por")
    inlines = [DetalleCorridaSorteoInline]
    readonly_fields = (
        "evento",
        "numero_corrida",
        "ejecutado_por",
        "fecha_ejecucion",
        "es_remezcla",
        "total_invitados_participantes",
        "total_regalos_asignados",
        "hash_integridad",
        "ip_origen",
    )

    @admin.display(description="Hash")
    def hash_corto(self, obj):
        if not obj.hash_integridad:
            return "—"
        return obj.hash_integridad[:12]

    def has_add_permission(self, request):
        return False


@admin.register(DetalleCorridaSorteo)
class DetalleCorridaSorteoAdmin(admin.ModelAdmin):
    list_display = (
        "corrida",
        "numero_regalo",
        "nombre_regalo",
        "categoria_nombre",
        "ganador_nombre",
        "destacado",
        "regalo",
        "invitado",
    )
    list_filter = ("destacado", "categoria_nombre", "corrida__evento")
    search_fields = (
        "nombre_regalo",
        "ganador_nombre",
        "categoria_nombre",
        "corrida__evento__nombre",
    )
    ordering = ("corrida__evento__nombre", "-corrida__numero_corrida", "numero_regalo")
    list_select_related = ("corrida", "corrida__evento", "regalo", "invitado")
    readonly_fields = (
        "corrida",
        "regalo",
        "invitado",
        "numero_regalo",
        "nombre_regalo",
        "categoria_nombre",
        "destacado",
        "ganador_nombre",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False