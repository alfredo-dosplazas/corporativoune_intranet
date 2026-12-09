import base64
import json
import logging
import os
import random
import re
import uuid
from datetime import datetime, time
from io import BytesIO
from itertools import groupby
from typing import Any

import qrcode
from asgiref.sync import sync_to_async
from channels.layers import get_channel_layer
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import NOT_PROVIDED, Prefetch, Q, F
from django.http import JsonResponse, HttpRequest, Http404, HttpResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.core.cache import cache
from django.utils import timezone
from django.utils.text import slugify
from django.views import View
from django.views.generic import DetailView, TemplateView, CreateView, ListView
from django.views.generic.edit import UpdateView, DeleteView, FormView
from django_filters.views import FilterView
from django_tables2 import SingleTableMixin, SingleTableView
from django_tables2.export import ExportMixin
from django_weasyprint import WeasyTemplateResponseMixin
from extra_views import SearchableListMixin, CreateWithInlinesView, UpdateWithInlinesView, NamedFormsetsMixin
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment
from openpyxl.utils import get_column_letter
from tablib import Dataset

from apps.core.mixins.breadcrumbs import BreadcrumbsMixin
from apps.core.mixins.responsive_view import ResponsiveViewModeMixin
from apps.core.mixins.session_filter_state import SessionFilterStateMixin
from apps.core.mixins.title import PageTitleMixin
from apps.codigos_qr.utils import generar_qr_base64
from apps.regalos.forms import RegaloForm, EventoForm, InvitadoForm, ImportarRegalosForm, \
    ImportarInvitadoForm
from apps.regalos.helpers import generar_paleta_pastel_impresion, generar_paleta_categoria
from apps.regalos.inlines import CategoriaRegaloInline
from apps.regalos.mixins import SedePermissionMixin
from apps.regalos.models import Regalo, Evento, Invitado, CorridaSorteo, DetalleCorridaSorteo
from apps.regalos.resources import RegaloResource, InvitadoResource
from apps.regalos.services import asignar_regalo_aleatorio, _asignar_regalo_aleatorio
from apps.regalos.tables import RegaloTable, EventoTable, InvitadoTable, InvitadoSeguimientoTable
from apps.regalos.tasks import procesar_y_notificar_sorteo_task
from apps.whatsapp.tasks import enviar_qr_invitado_task

logger = logging.getLogger(__name__)


class RegaloModuloView(
    PermissionRequiredMixin,
    BreadcrumbsMixin,
    TemplateView,
):
    permission_required = 'regalos.acceder_modulo_regalos'
    template_name = 'apps/regalos/index.html'

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Regalos'},
        ]


class EventoListView(
    PermissionRequiredMixin,
    SessionFilterStateMixin,
    ResponsiveViewModeMixin,
    SearchableListMixin,
    PageTitleMixin,
    BreadcrumbsMixin,
    ExportMixin,
    SingleTableMixin,
    FilterView
):
    permission_required = 'regalos.view_evento'
    template_name = 'apps/regalos/eventos/list.html'
    page_title = 'Eventos'
    model = Evento
    table_class = EventoTable
    paginate_by = 12
    search_fields = ['nombre', 'slug']
    export_name = 'Eventos'
    filterset_fields = ['activo']

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user

        if user.is_superuser:
            return qs

        contacto = getattr(user, 'contacto', None)
        if contacto is None or not contacto.sede_administrativa:
            return qs.none()

        return qs.filter(sede=contacto.sede_administrativa)

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos'},
        ]


class EventoCreateView(
    PermissionRequiredMixin,
    PageTitleMixin,
    BreadcrumbsMixin,
    SuccessMessageMixin,
    NamedFormsetsMixin,
    CreateWithInlinesView,
):
    permission_required = 'regalos.add_evento'
    template_name = 'apps/regalos/eventos/create.html'
    page_title = 'Crear Evento'
    model = Evento
    form_class = EventoForm
    success_message = 'Evento creado correctamente.'
    inlines = [CategoriaRegaloInline]
    inlines_names = ['Categoria']

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_success_url(self) -> str:
        return reverse('regalos:eventos__update', args=[self.object.pk])

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos', 'url': reverse('regalos:eventos__list')},
            {'title': 'Crear'},
        ]


class EventoUpdateView(
    PermissionRequiredMixin,
    SedePermissionMixin,
    PageTitleMixin,
    BreadcrumbsMixin,
    SuccessMessageMixin,
    NamedFormsetsMixin,
    UpdateWithInlinesView,
):
    permission_required = 'regalos.change_evento'
    template_name = 'apps/regalos/eventos/update.html'
    page_title = 'Editar Evento'
    model = Evento
    form_class = EventoForm
    success_message = 'Evento actualizado correctamente.'
    inlines = [CategoriaRegaloInline]
    inlines_names = ['Categoria']

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_success_url(self) -> str:
        return reverse('regalos:eventos__update', args=[self.object.pk])

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos', 'url': reverse('regalos:eventos__list')},
            {'title': 'Editar'},
        ]


class EventoDetailView(
    PermissionRequiredMixin,
    SedePermissionMixin,
    PageTitleMixin,
    BreadcrumbsMixin,
    DetailView,
):
    permission_required = 'regalos.view_evento'
    template_name = 'apps/regalos/eventos/detail.html'
    page_title = 'Detalle del Evento'
    model = Evento

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['regalos_count'] = self.object.regalos.count()
        context['invitados_count'] = self.object.invitados.count()
        context['categorias'] = self.object.categorias.all()
        return context

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos', 'url': reverse('regalos:eventos__list')},
            {'title': self.object.nombre},
        ]


class EventoDeleteView(
    PermissionRequiredMixin,
    SedePermissionMixin,
    SuccessMessageMixin,
    DeleteView,
):
    permission_required = 'regalos.delete_evento'
    model = Evento
    success_message = 'Evento eliminado correctamente.'

    def get_success_url(self) -> str:
        return reverse('regalos:eventos__list')


class RegaloListView(
    PermissionRequiredMixin,
    SedePermissionMixin,
    SessionFilterStateMixin,
    ResponsiveViewModeMixin,
    SearchableListMixin,
    PageTitleMixin,
    BreadcrumbsMixin,
    ExportMixin,
    SingleTableMixin,
    FilterView
):
    permission_required = 'regalos.view_regalo'
    template_name = 'apps/regalos/list.html'
    page_title = 'Regalos'
    model = Regalo
    table_class = RegaloTable
    paginate_by = 12
    search_fields = ['numero', 'nombre', 'ganador_nombre']
    export_name = 'Regalos'
    filterset_fields = ['canjeado', 'destacado']

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['evento'] = self.evento
        return context

    def get_queryset(self):
        self.evento = get_object_or_404(Evento, slug=self.kwargs["evento_slug"])
        qs = super().get_queryset()
        qs = (
            qs.filter(evento=self.evento)
            .select_related("categoria", "invitado")
            .order_by("numero")
        )
        return qs

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos', 'url': reverse('regalos:eventos__list')},
            {'title': self.evento, 'url': reverse('regalos:eventos__detail', args=[self.evento.pk])},
            {'title': 'Regalos'},
        ]


class RegaloImportView(
    PermissionRequiredMixin,
    SedePermissionMixin,
    PageTitleMixin,
    BreadcrumbsMixin,
    FormView
):
    permission_required = 'regalos.add_regalo'
    template_name = 'apps/regalos/import.html'
    form_class = ImportarRegalosForm
    page_title = 'Importar Regalos'

    def dispatch(self, request, *args, **kwargs):
        self.evento = get_object_or_404(Evento, slug=self.kwargs['evento_slug'])
        return super().dispatch(request, *args, **kwargs)

    def get_campos_importacion(self):
        resource = RegaloResource(evento=self.evento)
        # Campos que el resource resuelve automáticamente y no hace falta pedir en el archivo
        campos_automaticos = {'id', 'evento'}

        campos = []
        for field in resource.get_fields():
            col_name = field.column_name
            if col_name in campos_automaticos:
                continue

            # Determinar si es opcional según el modelo (si existe en Regalo)
            opcional = False
            try:
                model_field = Regalo._meta.get_field(field.attribute or col_name)
                # BooleanField con default=False suele tratarse como opcional en importaciones
                # opcional = bool(model_field.blank or model_field.null or model_field.default is not NOT_PROVIDED)
            except Exception:
                opcional = True

            campos.append({
                'nombre': col_name,
                'opcional': opcional,
            })

        return campos

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['evento'] = self.evento
        context['campos_importacion'] = self.get_campos_importacion()
        return context

    def form_valid(self, form):
        archivo = form.cleaned_data['archivo']

        try:
            # Leer el archivo con Tablib (soporta xlsx, xls, csv)
            imported_data = Dataset().load(archivo.read(), format=archivo.name.split('.')[-1])

            # Instanciar el Resource pasando el evento actual
            resource = RegaloResource(evento=self.evento)

            # Ejecutar importación real
            result = resource.import_data(imported_data, dry_run=False, raise_errors=True)

            if result.has_errors():
                messages.error(self.request, "Hubo errores al importar algunos registros del archivo.")
            else:
                total_importados = result.totals.get('new', 0) + result.totals.get('update', 0)
                messages.success(self.request,
                                 f"¡Se importaron {total_importados} regalos correctamente para el evento '{self.evento.nombre}'!")

        except Exception as e:
            messages.error(self.request, f"Error al procesar el archivo: {e}")
            return self.form_invalid(form)

        return redirect(reverse('regalos:list', args=[self.evento.slug]))

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos', 'url': reverse('regalos:eventos__list')},
            {'title': self.evento, 'url': reverse('regalos:list', args=[self.evento.slug])},
            {'title': 'Importar Regalos'},
        ]


COLUMNAS_EXPORTACION_REGALOS = [
    "codigo_qr",
    "categoria",
    "numero",
    "nombre",
    "destacado",
    "canjeado",
    "fecha_canje",
    "ganador_nombre",
    "ganador_qr",
    "ganador_grupo",
    "ganador_telefono",
]


class RegalosExportarExcelView(View):
    def get(self, request, evento_slug: str):
        evento = get_object_or_404(Evento, slug=evento_slug)

        regalos = (
            Regalo.objects.filter(evento=evento)
            .select_related("categoria", "invitado")
            .order_by("numero", "id")
        )

        wb = Workbook()
        ws = wb.active
        ws.title = "Regalos"

        header_fill = PatternFill(start_color="FF1E293B", end_color="FF1E293B", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFFFF")
        header_alignment = Alignment(horizontal="left", vertical="center")

        ws.append(COLUMNAS_EXPORTACION_REGALOS)
        ws.row_dimensions[1].height = 24

        for col_idx in range(1, len(COLUMNAS_EXPORTACION_REGALOS) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_alignment

        row_font = Font(name="Calibri", size=10, color="FF0F172A")
        row_alignment = Alignment(horizontal="left", vertical="center", wrap_text=False)
        fill_cache: dict[str, PatternFill] = {}

        for reg in regalos:
            ganador = reg.invitado
            nombre_ganador = (
                ganador.nombre_completo
                if ganador
                else (reg.ganador_nombre or "")
            )

            valores = [
                str(reg.codigo_qr) if reg.codigo_qr else "",
                reg.categoria.nombre if reg.categoria else "",
                reg.numero,
                reg.nombre or "",
                "=TRUE" if reg.destacado else "=FALSE",
                "Sí" if reg.canjeado else "No",
                _excel_datetime(reg.fecha_canje),
                nombre_ganador,
                str(ganador.codigo_qr) if ganador and ganador.codigo_qr else "",
                ganador.grupo if ganador and ganador.grupo else "",
                ganador.telefono if ganador and ganador.telefono else "",
            ]
            ws.append(valores)
            fila_actual = ws.max_row
            ws.row_dimensions[fila_actual].height = 20

            color_raw = reg.categoria.color if reg.categoria else None
            argb = _color_pastel_argb(color_raw)
            row_fill = None
            if argb:
                if argb not in fill_cache:
                    fill_cache[argb] = PatternFill(start_color=argb, end_color=argb, fill_type="solid")
                row_fill = fill_cache[argb]

            for col_idx in range(1, len(COLUMNAS_EXPORTACION_REGALOS) + 1):
                cell = ws.cell(row=fila_actual, column=col_idx)
                cell.font = row_font
                cell.alignment = row_alignment
                if col_idx == 7 and cell.value:
                    cell.number_format = "yyyy-mm-dd hh:mm:ss"
                if row_fill:
                    cell.fill = row_fill

        # Congelar encabezado, activar autofiltro y ajustar ancho de columnas
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNAS_EXPORTACION_REGALOS))}{ws.max_row}"

        for col_idx, col_name in enumerate(COLUMNAS_EXPORTACION_REGALOS, start=1):
            max_len = len(col_name)
            for row_idx in range(2, ws.max_row + 1):
                val = ws.cell(row=row_idx, column=col_idx).value
                if val:
                    max_len = max(max_len, len(str(val)))
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 4, 45)

        nombre_archivo = f"regalos_{slugify(evento.slug) or evento.pk}.xlsx"
        response = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        response["Content-Disposition"] = f'attachment; filename="{nombre_archivo}"'
        wb.save(response)
        return response


class RegaloCreateView(
    PermissionRequiredMixin,
    SedePermissionMixin,
    PageTitleMixin,
    BreadcrumbsMixin,
    SuccessMessageMixin,
    CreateView,
):
    permission_required = 'regalos.add_regalo'
    template_name = 'apps/regalos/create.html'
    page_title = 'Crear Regalo'
    model = Regalo
    form_class = RegaloForm
    success_message = 'Regalo creado correctamente.'

    def dispatch(self, request, *args, **kwargs):
        self.evento = get_object_or_404(Evento, slug=self.kwargs['evento_slug'])
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        kwargs['evento'] = self.evento
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['evento'] = self.evento
        return context

    def get_success_url(self) -> str:
        return reverse('regalos:update', args=[self.object.pk])

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos', 'url': reverse('regalos:eventos__list')},
            {'title': self.evento, 'url': reverse('regalos:eventos__detail', args=[self.evento.pk])},
            {'title': 'Regalos', 'url': reverse('regalos:list', args=[self.evento.slug])},
            {'title': 'Crear'},
        ]


class RegaloDetailView(
    PermissionRequiredMixin,
    SedePermissionMixin,
    PageTitleMixin,
    BreadcrumbsMixin,
    DetailView,
):
    permission_required = 'regalos.view_regalo'
    template_name = 'apps/regalos/detail.html'
    page_title = 'Detalle del Regalo'
    model = Regalo
    context_object_name = 'regalo'

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .select_related('evento', 'categoria', 'invitado', 'invitado__categoria')
        )

    def dispatch(self, request, *args, **kwargs):
        self.object = self.get_object()
        self.evento = self.object.evento
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        ganador_nombre = (
            self.object.invitado.nombre_completo
            if self.object.invitado
            else (self.object.ganador_nombre or '')
        )

        corrida_actual = (
            self.evento.corridas_sorteo.filter(es_actual=True).first()
            if self.evento
            else None
        )
        asignacion_sorteo = None
        if corrida_actual:
            asignacion_sorteo = (
                DetalleCorridaSorteo.objects.filter(
                    corrida=corrida_actual,
                    regalo=self.object,
                )
                .select_related('invitado')
                .first()
            )

        context.update({
            'evento': self.evento,
            'ganador_nombre': ganador_nombre,
            'canjeo_url': self.object.get_canjeo_url(),
            'asignacion_sorteo': asignacion_sorteo,
        })
        return context

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos', 'url': reverse('regalos:eventos__list')},
            {'title': self.evento, 'url': reverse('regalos:eventos__detail', args=[self.evento.pk])},
            {'title': 'Regalos', 'url': reverse('regalos:list', args=[self.evento.slug])},
            {'title': f'#{self.object.numero:03d}'},
        ]


class RegaloUpdateView(
    PermissionRequiredMixin,
    SedePermissionMixin,
    PageTitleMixin,
    BreadcrumbsMixin,
    SuccessMessageMixin,
    UpdateView,
):
    permission_required = 'regalos.change_regalo'
    template_name = 'apps/regalos/update.html'
    page_title = 'Editar Regalo'
    model = Regalo
    form_class = RegaloForm
    success_message = 'Regalo editado correctamente.'

    def dispatch(self, request, *args, **kwargs):
        self.object = self.get_object()
        self.evento = self.object.evento
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['evento'] = self.evento
        return context

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        kwargs['evento'] = self.evento
        return kwargs

    def get_success_url(self) -> str:
        return reverse('regalos:update', args=[self.object.pk])

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos', 'url': reverse('regalos:eventos__list')},
            {'title': self.evento, 'url': reverse('regalos:eventos__detail', args=[self.evento.pk])},
            {'title': 'Regalos', 'url': reverse('regalos:list', args=[self.evento.slug])},
            {'title': 'Editar'},
        ]


class RegaloDeleteView(
    PermissionRequiredMixin,
    SedePermissionMixin,
    SuccessMessageMixin,
    DeleteView,
):
    permission_required = 'regalos.delete_regalo'
    model = Regalo
    success_message = 'Regalo eliminado correctamente.'

    def dispatch(self, request, *args, **kwargs):
        self.object = self.get_object()
        self.evento = self.object.evento
        return super().dispatch(request, *args, **kwargs)

    def get_success_url(self) -> str:
        return reverse('regalos:list', args=[self.evento.slug])


def generar_qr_rapido_base64(codigo: str) -> str:
    """Genera un PNG muy ligero (ideal para 24mm) y lo cachea."""
    cache_key = f"qr_fast_b64:{codigo}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=3,  # Suficiente para 24mm en impresión, 5x más liviano
        border=1,
    )
    qr.add_data(codigo)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")

    buffer = BytesIO()
    img.save(buffer, format="PNG", optimize=False)  # optimize=False es mucho más rápido en CPU
    b64 = base64.b64encode(buffer.getvalue()).decode("ascii")
    cache.set(cache_key, b64, timeout=86400)
    return b64


class RegaloPDFView(
    PermissionRequiredMixin,
    SedePermissionMixin,
    WeasyTemplateResponseMixin,
    TemplateView,
):
    permission_required = 'regalos.view_regalo'
    pdf_attachment = False
    template_name = 'apps/regalos/pdf.html'

    CARD_WIDTH_MM = 90
    CARD_HEIGHT_MM = 50
    MAX_COLS_LETTER_LANDSCAPE = 3
    MAX_ROWS_LETTER_LANDSCAPE = 4

    def dispatch(self, request, *args, **kwargs):
        self.evento = get_object_or_404(Evento, slug=self.kwargs['evento_slug'])
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        # Evita queries N+1 al acceder a categoria y evento
        queryset = (
            Regalo.objects.filter(evento=self.evento)
            .select_related('categoria', 'evento')
            .order_by('numero')
        )

        pk = self.kwargs.get('pk') or self.request.GET.get('pk')
        if pk:
            queryset = queryset.filter(pk=pk)

        codigo_qr = self.kwargs.get('codigo_qr') or self.request.GET.get('codigo_qr')
        if codigo_qr:
            queryset = queryset.filter(codigo_qr=codigo_qr)

        return queryset

    def _get_int_param(self, name, default, min_val, max_val):
        try:
            val = int(self.request.GET.get(name, default))
            return max(min_val, min(max_val, val))
        except (TypeError, ValueError):
            return default

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        regalos = list(self.get_queryset())

        cols = self._get_int_param('cols', self.MAX_COLS_LETTER_LANDSCAPE, 1, self.MAX_COLS_LETTER_LANDSCAPE)
        rows = self._get_int_param('rows', self.MAX_ROWS_LETTER_LANDSCAPE, 1, self.MAX_ROWS_LETTER_LANDSCAPE)
        per_page = cols * rows

        # Precalculamos datos planos para que la plantilla casi no tenga lógica
        items = []
        for r in regalos:
            cat = r.categoria
            raw_color = cat.color if cat and cat.color else None
            paleta = generar_paleta_pastel_impresion(raw_color, default_hex='#2563eb')

            items.append({
                'numero': f"{r.numero:03d}",
                'codigo_corto': (r.codigo_qr or '')[:8],
                'categoria_nombre': cat.nombre if cat else 'Boleto',
                'color': paleta['bg'],
                'border_color': paleta['border'],
                'text_color': paleta['text'],
                'subtext_color': paleta['subtext'],
                'qr_b64': generar_qr_rapido_base64(r.codigo_qr),
            })

        pages = [items[i:i + per_page] for i in range(0, len(items), per_page)]

        # Agrupamos cada página en filas para usar <table> nativo (mucho más rápido en WeasyPrint)
        grid_pages = [
            [page[j:j + cols] for j in range(0, len(page), cols)]
            for page in pages
        ]

        context.update({
            'evento': self.evento,
            'empresa_nombre': getattr(self.evento, 'empresa', None) or 'Corporativo',
            'evento_nombre': self.evento.nombre,
            'grid_pages': grid_pages,
            'cols': cols,
            'card_width_mm': self.CARD_WIDTH_MM,
            'card_height_mm': self.CARD_HEIGHT_MM,
            'qr_size_mm': 24 if cols <= 3 else 20,
        })
        return context

    def get_pdf_filename(self):
        pk = self.kwargs.get('pk') or self.request.GET.get('pk')
        codigo_qr = self.kwargs.get('codigo_qr') or self.request.GET.get('codigo_qr')
        if pk or codigo_qr:
            return f'ticket_regalo_{pk or codigo_qr}.pdf'
        return f'tickets_regalos_{self.evento.slug}_9x5cm.pdf'


class AccesoQrPantallaView(TemplateView):
    template_name = 'apps/regalos/acceso_qr_pantalla.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        evento = get_object_or_404(Evento, slug=self.kwargs.get('evento_slug'))

        scanner_path = reverse('regalos:canjear_regalo', kwargs={'evento_slug': evento.slug})
        scanner_url = self.request.build_absolute_uri(scanner_path)

        context['evento'] = evento
        context['empresas'] = evento.sede.empresas.all()
        context['scanner_url'] = scanner_url
        # Si tu modelo Evento tiene campos de Wi-Fi/hotspot, puedes pasarlos como defaults:
        context['wifi_ssid'] = getattr(evento, 'wifi_ssid', '') or 'Rifa_Evento_2026'
        context['wifi_password'] = getattr(evento, 'wifi_password', '') or ''
        context['wifi_security'] = getattr(evento, 'wifi_security', '') or 'WPA'
        return context


class RegaloPantallaView(TemplateView):
    template_name = 'apps/regalos/pantalla.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        evento_slug = self.kwargs.get('evento_slug')
        evento = get_object_or_404(Evento, slug=evento_slug)

        context['evento'] = evento
        context['empresas'] = evento.sede.empresas.all()

        # Últimos 6 regalos entregados filtrados por este evento específico
        regalos_entregados = Regalo.objects.filter(evento=evento, canjeado=True).order_by('-fecha_canje')[:6]

        context['historial'] = [
            {
                'id': r.id,
                'ganador': r.ganador_nombre or 'Sin Nombre',
                'premio': r.nombre,
                'numero': f"{r.numero:03d}",
                'destacado': r.destacado,
                'imagen_url': r.imagen.url if r.imagen else None,
                'invitado_foto_url': r.invitado.foto.url if r.invitado and hasattr(r.invitado,
                                                                                   'foto') and r.invitado.foto else None,
            }
            for r in regalos_entregados
        ]

        context['ultimo_ganador'] = context['historial'][0] if context['historial'] else None
        return context


class AllRegaloPantallaView(TemplateView):
    template_name = 'apps/regalos/all_pantalla.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        evento_slug = self.kwargs.get('evento_slug')
        evento = get_object_or_404(Evento, slug=evento_slug)

        context['evento'] = evento
        context['empresas'] = evento.sede.empresas.all()

        # Obtenemos TODOS los regalos entregados para rotarlos en el carrusel
        regalos_entregados = Regalo.objects.filter(
            evento=evento,
            canjeado=True
        ).order_by('numero')  # O '-fecha_canje' según prefieras

        context['historial_completo'] = [
            {
                'id': r.id,
                'ganador': r.ganador_nombre or 'Sin Nombre',
                'premio': r.nombre,
                'numero': f"{r.numero:03d}",
                'destacado': r.destacado,
                'imagen_url': r.imagen.url if r.imagen else None,
                'invitado_foto_url': r.invitado.foto.url if r.invitado and hasattr(r.invitado,
                                                                                   'foto') and r.invitado.foto else None,
            }
            for r in regalos_entregados
        ]

        return context


class UltimoGanadorApiView(View):
    def get(self, request, evento_slug, *args, **kwargs):
        evento = get_object_or_404(Evento, slug=evento_slug)
        regalos_entregados = Regalo.objects.filter(evento=evento, canjeado=True).order_by('-fecha_canje')[:5]

        if not regalos_entregados.exists():
            return JsonResponse({'ultimo_ganador': None, 'historial': []})

        ultimo = regalos_entregados[0]
        historial_data = [
            {
                'id': r.id,
                'ganador': r.ganador_nombre or 'Sin Nombre',
                'premio': r.nombre,
                'numero': f"{r.numero:03d}",
                'invitado_foto_url': r.invitado.foto.url if r.invitado and hasattr(r.invitado,
                                                                                   'foto') and r.invitado.foto else None,
            }
            for r in regalos_entregados
        ]

        return JsonResponse({
            'ultimo_ganador': {
                'id': ultimo.id,
                'ganador': ultimo.ganador_nombre or 'Sin Nombre',
                'premio': ultimo.nombre,
                'numero': f"{ultimo.numero:03d}",
                'imagen_url': ultimo.imagen.url if ultimo.imagen else None,
                'invitado_foto_url': ultimo.invitado.foto.url if ultimo.invitado and hasattr(ultimo.invitado,
                                                                                             'foto') and ultimo.invitado.foto else None,
            },
            'historial': historial_data
        })


class CanjearRegaloView(View):
    def get(self, request, evento_slug):
        """Muestra la interfaz de escaneo (pantalla de canje unificada)."""
        evento = get_object_or_404(Evento, slug=evento_slug)
        return render(request, 'apps/regalos/canjear.html', {'evento': evento})


class CanjearRegaloAleatorioView(TemplateView):
    """Muestra la interfaz de escaneo rápido exclusivo para la modalidad aleatoria."""
    template_name = 'apps/regalos/canjear_aleatorio.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        evento_slug = self.kwargs.get('evento_slug')
        context['evento'] = get_object_or_404(Evento, slug=evento_slug)
        return context


class SorteoMasivoView(TemplateView):
    """Muestra la pantalla de sorteo masivo lista para iniciar con un solo clic."""
    template_name = 'apps/regalos/sorteo_masivo.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        evento_slug = self.kwargs.get('evento_slug')
        evento = get_object_or_404(Evento, slug=evento_slug)
        context['evento'] = evento

        directorio_configs = os.path.join(settings.BASE_DIR, 'apps', 'regalos', 'config')
        archivo_esperado = os.path.join(directorio_configs, f"{evento_slug}.enc")

        context['modo_automatico_ofuscado'] = os.path.exists(archivo_esperado)

        context['nombres_invitados'] = [i.nombre_completo for i in Invitado.objects.filter(evento=evento)]
        context['nombres_regalos'] = list(
            Regalo.objects.filter(evento=evento, canjeado=False).values_list('nombre', flat=True)
        )
        context['url_redirect_pantalla'] = reverse('regalos:all_pantalla_gigante', args=[evento_slug])

        # ==========================================
        # METADATOS Y LOGS DE CORRIDAS (HISTORIAL)
        # ==========================================
        corridas_qs = evento.corridas_sorteo.all()
        total_corridas = corridas_qs.count()
        ultima_corrida = corridas_qs.first()  # Gracias al ordering = ['-numero_corrida']

        context['total_corridas'] = total_corridas
        context['siguiente_corrida'] = (ultima_corrida.numero_corrida + 1) if ultima_corrida else 1
        context['ultima_corrida'] = ultima_corrida

        return context


class ValidarInvitadoApiView(View):
    """API asíncrona para validar el código QR del invitado antes de pasar al paso 2."""

    async def post(self, request, evento_slug):
        evento = await sync_to_async(get_object_or_404)(Evento, slug=evento_slug)
        invitado_qr = request.POST.get('invitado_qr')

        if not invitado_qr:
            return JsonResponse({'status': 'error', 'message': 'Código QR de invitado no proporcionado.'}, status=400)

        # Buscar al invitado de forma asíncrona
        invitado = await sync_to_async(Invitado.objects.filter(evento=evento, codigo_qr=invitado_qr).first)()
        if not invitado:
            return JsonResponse(
                {'status': 'error', 'message': 'No se encontró ningún invitado con ese código QR o identificación.'},
                status=404)

        # Validar si ya tiene un regalo canjeado previamente
        regalo_previo = await sync_to_async(
            Regalo.objects.filter(evento=evento, invitado=invitado, canjeado=True).first)()
        if regalo_previo:
            return JsonResponse({
                'status': 'error',
                'message': f'¡El invitado "{invitado.nombre_completo}" ya canjeó el regalo #{regalo_previo.numero} ({regalo_previo.nombre}) anteriormente!'
            }, status=400)

        return JsonResponse({
            'status': 'success',
            'nombre_completo': invitado.nombre_completo
        })


class ProcesarCanjeApiView(View):
    """API asíncrona que procesa los dos escaneos de forma segura y compatible con Channels."""

    async def post(self, request, evento_slug):
        evento = await sync_to_async(get_object_or_404)(Evento, slug=evento_slug)

        invitado_qr = (request.POST.get('invitado_qr') or '').strip()
        regalo_qr = (request.POST.get('regalo_qr') or '').strip()

        if not invitado_qr or not regalo_qr:
            return JsonResponse(
                {'status': 'error', 'message': 'Faltan datos de escaneo (Invitado o Regalo).'},
                status=400,
            )

        # 1. Buscar y validar al invitado
        invitado = await sync_to_async(
            Invitado.objects.filter(evento=evento, codigo_qr=invitado_qr).first
        )()
        if not invitado:
            return JsonResponse(
                {'status': 'error', 'message': 'No se encontró ningún invitado con ese código QR o identificación.'},
                status=404,
            )

        # 2. VALIDACIÓN ANTI-DUPLICADOS
        regalo_previo = await sync_to_async(
            Regalo.objects.filter(evento=evento, invitado=invitado, canjeado=True).first
        )()
        if regalo_previo:
            return JsonResponse(
                {
                    'status': 'error',
                    'message': (
                        f'¡El invitado "{invitado.nombre_completo}" ya canjeó un regalo anteriormente '
                        f'(Premio #{regalo_previo.numero}: {regalo_previo.nombre}). '
                        f'No se permiten canjes duplicados.'
                    ),
                },
                status=400,
            )

        # 3. Buscar y validar el regalo/boleto
        regalo = await sync_to_async(
            Regalo.objects.filter(evento=evento, codigo_qr=regalo_qr).first
        )()
        if not regalo:
            return JsonResponse(
                {'status': 'error', 'message': 'El código de boleto o regalo escaneado no es válido para este evento.'},
                status=404,
            )

        if regalo.canjeado:
            return JsonResponse(
                {
                    'status': 'error',
                    'message': f'El regalo #{regalo.numero} ({regalo.nombre}) ya fue canjeado previamente por {regalo.ganador_nombre}.',
                },
                status=400,
            )

        # 4. Registrar el canje en base de datos y construir payload de pantalla en contexto síncrono
        def registrar_canje_manual():
            with transaction.atomic():
                regalo_lock = Regalo.objects.select_for_update().filter(pk=regalo.pk, evento=evento).first()
                invitado_lock = Invitado.objects.select_for_update().filter(pk=invitado.pk, evento=evento).first()

                if not regalo_lock or not invitado_lock:
                    return {'error': 'No se pudo bloquear el registro para el canje.', 'status_code': 404}

                if regalo_lock.canjeado:
                    return {
                        'error': (
                            f'El regalo #{regalo_lock.numero} ({regalo_lock.nombre}) ya fue canjeado '
                            f'previamente por {regalo_lock.ganador_nombre}.'
                        ),
                        'status_code': 400,
                    }

                if Regalo.objects.filter(evento=evento, invitado=invitado_lock, canjeado=True).exists():
                    return {
                        'error': (
                            f'¡El invitado "{invitado_lock.nombre_completo}" ya canjeó un regalo anteriormente. '
                            f'No se permiten canjes duplicados.'
                        ),
                        'status_code': 400,
                    }

                ahora = timezone.now()
                regalo_lock.invitado = invitado_lock
                regalo_lock.ganador_nombre = invitado_lock.nombre_completo
                regalo_lock.canjeado = True
                regalo_lock.fecha_canje = ahora
                regalo_lock.save()

                invitado_lock.asistio = True
                invitado_lock.save()

                regalos_entregados = list(
                    Regalo.objects.filter(evento=evento, canjeado=True)
                    .select_related('invitado')
                    .order_by('-fecha_canje')[:6]
                )

                historial = [
                    {
                        'id': r.id,
                        'ganador': r.ganador_nombre or 'Sin Nombre',
                        'premio': r.nombre,
                        'numero': f"{r.numero:03d}",
                        'destacado': r.destacado,
                        'imagen_url': r.imagen.url if r.imagen else None,
                        'invitado_foto_url': (
                            r.invitado.foto.url
                            if r.invitado and getattr(r.invitado, 'foto', None)
                            else None
                        ),
                    }
                    for r in regalos_entregados
                ]

                ultimo_ganador = {
                    'id': regalo_lock.id,
                    'ganador': regalo_lock.ganador_nombre,
                    'premio': regalo_lock.nombre,
                    'numero': f"{regalo_lock.numero:03d}",
                    'imagen_url': regalo_lock.imagen.url if regalo_lock.imagen else None,
                    'destacado': regalo_lock.destacado,
                    'invitado_foto_url': (
                        invitado_lock.foto.url
                        if getattr(invitado_lock, 'foto', None)
                        else None
                    ),
                }

                return {
                    'ultimo_ganador': ultimo_ganador,
                    'historial': historial,
                    'ganador_nombre': invitado_lock.nombre_completo,
                    'premio_nombre': regalo_lock.nombre,
                    'numero_str': f"{regalo_lock.numero:03d}",
                }

        resultado = await sync_to_async(registrar_canje_manual)()
        if 'error' in resultado:
            return JsonResponse(
                {'status': 'error', 'message': resultado['error']},
                status=resultado['status_code'],
            )

        # 5. Notificar por WebSocket de forma asíncrona
        try:
            channel_layer = get_channel_layer()
            if channel_layer:
                await channel_layer.group_send(
                    f"pantalla_evento_{evento_slug}",
                    {
                        "type": "notificar_nuevo_ganador",
                        "ultimo_ganador": resultado['ultimo_ganador'],
                        "historial": resultado['historial'],
                    },
                )
        except Exception as e:
            logger.exception("Error al notificar por WebSocket: %s", e)

        return JsonResponse(
            {
                'status': 'success',
                'message': f"¡Canje exitoso para {resultado['ganador_nombre']}!",
                'ganador': resultado['ganador_nombre'],
                'premio': resultado['premio_nombre'],
                'numero': resultado['numero_str'],
                'ultimo_ganador': resultado['ultimo_ganador'],
            }
        )


import json
import random
from asgiref.sync import sync_to_async
from channels.layers import get_channel_layer
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views import View

MAX_CAMBIOS_ALEATORIOS = 2


class ProcesarCanjeAleatorioApiView(View):
    """
    Maneja dos fases en el canje aleatorio:
    1) accion='sortear' (default): busca una opción aleatoria según categoría del invitado
       excluyendo candidatos descartados en el turno (máx. 2 cambios), sin guardar aún.
    2) accion='confirmar': confirma definitivamente el regalo elegido, guarda en BD
       y notifica por WebSocket a la pantalla gigante.
    """

    async def post(self, request, evento_slug):
        evento = await sync_to_async(get_object_or_404)(Evento, slug=evento_slug)
        invitado_qr = (request.POST.get('invitado_qr') or '').strip()
        accion = (request.POST.get('accion') or 'sortear').strip()

        if not invitado_qr:
            return JsonResponse(
                {'status': 'error', 'message': 'Código QR de invitado no proporcionado.'},
                status=400,
            )

        try:
            cambios_realizados = int(request.POST.get('cambios_realizados', 0))
        except (TypeError, ValueError):
            cambios_realizados = 0

        if cambios_realizados < 0 or cambios_realizados > MAX_CAMBIOS_ALEATORIOS:
            return JsonResponse(
                {'status': 'error', 'message': 'Se excedió el límite de cambios permitidos.'},
                status=400,
            )

        # Parsear IDs excluidos en este turno
        excluir_raw = request.POST.get('excluir_ids') or '[]'
        try:
            excluir_ids = [
                int(x) for x in json.loads(excluir_raw)
                if str(x).isdigit()
            ]
        except (ValueError, TypeError):
            excluir_ids = []

        # ------------------------------------------------------------------
        # FASE A: CONFIRMAR EL REGALO ELEGIDO (GUARDA EN BD + WEBSOCKET)
        # ------------------------------------------------------------------
        if accion == 'confirmar':
            regalo_id = request.POST.get('regalo_id')
            if not regalo_id or not str(regalo_id).isdigit():
                return JsonResponse(
                    {'status': 'error', 'message': 'No se indicó el regalo a confirmar.'},
                    status=400,
                )

            def confirmar_en_bd():
                with transaction.atomic():
                    invitado = (
                        Invitado.objects.select_for_update()
                        .select_related('categoria')
                        .filter(evento=evento, codigo_qr=invitado_qr)
                        .first()
                    )
                    if not invitado:
                        return None, 'No se encontró ningún invitado con ese código QR.', 404

                    regalo_previo = Regalo.objects.filter(
                        evento=evento, invitado=invitado, canjeado=True
                    ).first()
                    if regalo_previo:
                        return (
                            None,
                            f'El invitado "{invitado.nombre_completo}" ya tiene asignado el Premio #{regalo_previo.numero:03d} ({regalo_previo.nombre}).',
                            400,
                        )

                    regalo = (
                        Regalo.objects.select_for_update()
                        .select_related('categoria', 'evento')
                        .filter(evento=evento, pk=int(regalo_id), canjeado=False)
                        .first()
                    )
                    if not regalo:
                        return None, 'El regalo seleccionado ya no está disponible.', 400

                    regalo.invitado = invitado
                    regalo.ganador_nombre = invitado.nombre_completo
                    regalo.canjeado = True
                    regalo.fecha_canje = timezone.now()
                    regalo.save()

                    invitado.asistio = True
                    invitado.save()

                    historial = list(
                        Regalo.objects.filter(evento=evento, canjeado=True)
                        .select_related('invitado', 'categoria')
                        .order_by('-fecha_canje')[:8]
                    )
                    return (invitado, regalo, historial), None, 200

            resultado, error_msg, status_code = await sync_to_async(confirmar_en_bd)()
            if error_msg:
                return JsonResponse({'status': 'error', 'message': error_msg}, status=status_code)

            invitado, regalo, regalos_entregados = resultado

            historial_data = [
                {
                    'id': r.id,
                    'ganador': r.ganador_nombre or 'Sin Nombre',
                    'premio': r.nombre,
                    'numero': f"{r.numero:03d}",
                    'destacado': r.destacado,
                    'imagen_url': r.imagen.url if r.imagen else None,
                    'invitado_foto_url': (
                        r.invitado.foto.url
                        if r.invitado and hasattr(r.invitado, 'foto') and r.invitado.foto
                        else None
                    ),
                }
                for r in regalos_entregados
            ]

            ultimo_ganador_payload = {
                'id': regalo.id,
                'ganador': regalo.ganador_nombre,
                'premio': regalo.nombre,
                'numero': f"{regalo.numero:03d}",
                'imagen_url': regalo.imagen.url if regalo.imagen else None,
                'destacado': regalo.destacado,
                'invitado_foto_url': (
                    invitado.foto.url if hasattr(invitado, 'foto') and invitado.foto else None
                ),
            }

            try:
                channel_layer = get_channel_layer()
                if channel_layer:
                    await channel_layer.group_send(
                        f"pantalla_evento_{evento_slug}",
                        {
                            "type": "notificar_nuevo_ganador",
                            "ultimo_ganador": ultimo_ganador_payload,
                            "historial": historial_data,
                        },
                    )
            except Exception as e:
                print(f"Error al notificar por WebSocket: {e}")

            return JsonResponse({
                'status': 'success',
                'message': f'¡Canje confirmado para {invitado.nombre_completo}!',
                'id': regalo.id,
                'ganador': invitado.nombre_completo,
                'premio': regalo.nombre,
                'numero': f"{regalo.numero:03d}",
                'destacado': regalo.destacado,
                'imagen_url': regalo.imagen.url if regalo.imagen else None,
                'invitado_foto_url': (
                    invitado.foto.url if hasattr(invitado, 'foto') and invitado.foto else None
                ),
            })

        # ------------------------------------------------------------------
        # FASE B: SORTEAR / RE-SORTEAR CANDIDATO (NO GUARDA HASTA CONFIRMAR)
        # ------------------------------------------------------------------
        def buscar_candidato():
            invitado = (
                Invitado.objects.select_related('categoria')
                .filter(evento=evento, codigo_qr=invitado_qr)
                .first()
            )
            if not invitado:
                return None, 'No se encontró ningún invitado con ese código QR.', 404

            regalo_previo = Regalo.objects.filter(
                evento=evento, invitado=invitado, canjeado=True
            ).first()
            if regalo_previo:
                return (
                    None,
                    f'¡El invitado "{invitado.nombre_completo}" ya canjeó un regalo anteriormente (Premio #{regalo_previo.numero:03d}: {regalo_previo.nombre}).',
                    400,
                )

            base_qs = Regalo.objects.select_related('categoria').filter(
                evento=evento, canjeado=False
            )
            if excluir_ids:
                base_qs = base_qs.exclude(pk__in=excluir_ids)

            candidatos = []
            if invitado.categoria:
                candidatos = list(base_qs.filter(categoria=invitado.categoria))

            # Fallback a disponibles generales si no hay más en su categoría
            if not candidatos:
                candidatos = list(base_qs)

            if not candidatos:
                return (
                    None,
                    'No hay más regalos disponibles para ofrecer en este sorteo.',
                    400,
                )

            elegido = random.choice(candidatos)
            return (invitado, elegido), None, 200

        resultado, error_msg, status_code = await sync_to_async(buscar_candidato)()
        if error_msg:
            return JsonResponse({'status': 'error', 'message': error_msg}, status=status_code)

        invitado, elegido = resultado

        return JsonResponse({
            'status': 'success',
            'id': elegido.id,
            'codigo_qr': elegido.codigo_qr,
            'ganador': invitado.nombre_completo,
            'premio': elegido.nombre,
            'numero': f"{elegido.numero:03d}",
            'categoria': elegido.categoria.nombre if elegido.categoria else 'General',
            'destacado': elegido.destacado,
            'imagen_url': elegido.imagen.url if elegido.imagen else None,
            'cambios_realizados': cambios_realizados,
            'cambios_restantes': max(0, MAX_CAMBIOS_ALEATORIOS - cambios_realizados),
        })


class ProcesarSorteoMasivoApiView(View):

    def post(self, request, evento_slug):
        evento = get_object_or_404(Evento, slug=evento_slug)

        try:
            with transaction.atomic():
                Regalo.objects.filter(evento=evento).update(
                    invitado=None,
                    ganador_nombre=None,
                    canjeado=False,
                    fecha_canje=None
                )
                Invitado.objects.filter(evento=evento).update(asistio=False)

                invitados = list(Invitado.objects.filter(evento=evento))
                regalos_disponibles = list(Regalo.objects.filter(evento=evento, canjeado=False))

                if not invitados:
                    return JsonResponse(
                        {'status': 'error', 'message': 'No hay invitados registrados para este evento.'}, status=400)

                directorio_configs = os.path.join(settings.BASE_DIR, 'apps', 'regalos', 'config')
                archivo_esperado = os.path.join(directorio_configs, f"{evento_slug}.enc")

                contenido_json = None
                if os.path.exists(archivo_esperado):
                    try:
                        with open(archivo_esperado, 'r', encoding='utf-8') as f:
                            contenido_json = json.loads(base64.b64decode(f.read()).decode('utf-8'))
                    except Exception:
                        pass

                if contenido_json:
                    _asignar_regalo_aleatorio(evento, contenido_json, regalos_disponibles, invitados)

                regalos_disponibles_restantes = list(Regalo.objects.filter(evento=evento, canjeado=False))
                asignar_regalo_aleatorio(regalos_disponibles_restantes, invitados)

            procesar_y_notificar_sorteo_task.delay(
                evento_id=evento.id,
                ejecutor_id=request.user.id if request.user.is_authenticated else None
            )

            return JsonResponse({
                'status': 'success',
                'message': '¡Sorteo re-ejecutado con éxito e informe actualizado!'
            })

        except Exception as e:
            return JsonResponse({'status': 'error', 'message': f'Error interno en el sorteo: {str(e)}'}, status=500)


class RegalosCanjeadosView(TemplateView):
    template_name = "apps/regalos/canjeados.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        evento_slug = self.kwargs.get('evento_slug')
        evento = get_object_or_404(Evento, slug=evento_slug)

        corridas = evento.corridas_sorteo.all()

        corrida_id = self.request.GET.get('corrida')
        if corrida_id:
            corrida_seleccionada = get_object_or_404(CorridaSorteo, id=corrida_id, evento=evento)
        else:
            corrida_seleccionada = corridas.filter(es_actual=True).first() or corridas.first()

        if corrida_seleccionada:
            origen = "corrida"
            regalo_list = [
                {
                    "id": detalle.regalo_id or detalle.id,
                    "numero": detalle.numero_regalo,
                    "nombre": detalle.nombre_regalo,
                    "ganador_nombre": (
                        detalle.ganador_nombre.strip()
                        if detalle.ganador_nombre and detalle.ganador_nombre.strip()
                        else (detalle.invitado.nombre_completo if detalle.invitado else "Sin Nombre")
                    ),
                    "destacado": detalle.destacado,
                    "fecha_canje": corrida_seleccionada.fecha_ejecucion,
                }
                for detalle in corrida_seleccionada.detalles.select_related("invitado").all()
            ]
        else:
            origen = "regalos"
            regalos_query = (
                evento.regalos.filter(canjeado=True)
                .select_related("invitado")
                .order_by("-fecha_canje", "numero")
            )
            regalo_list = [
                {
                    "id": r.id,
                    "numero": r.numero,
                    "nombre": r.nombre,
                    "ganador_nombre": (
                        r.ganador_nombre.strip()
                        if r.ganador_nombre and r.ganador_nombre.strip()
                        else (r.invitado.nombre_completo if r.invitado else "Sin Nombre")
                    ),
                    "destacado": r.destacado,
                    "fecha_canje": r.fecha_canje,
                }
                for r in regalos_query
            ]

        context.update({
            "evento": evento,
            "corridas": corridas,
            "corrida_activa": corrida_seleccionada,
            "origen_datos": origen,
            "regalo_list": regalo_list,
        })
        return context


class RegalosCanjeadosPDFView(WeasyTemplateResponseMixin, TemplateView):
    template_name = 'apps/regalos/pdf/reporte_canjeados.html'

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any):
        self.evento = get_object_or_404(Evento, slug=self.kwargs['evento_slug'])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        corrida_id = self.request.GET.get('corrida')
        if corrida_id:
            corrida = get_object_or_404(CorridaSorteo, id=corrida_id, evento=self.evento)
        else:
            corrida = self.evento.corridas_sorteo.filter(es_actual=True).first() or self.evento.corridas_sorteo.first()

        if corrida:
            detalles_regalos = [
                {
                    "numero": f"{d.numero_regalo:03d}",
                    "regalo": d.nombre_regalo,
                    "ganador": d.ganador_nombre,
                    "destacado": d.destacado,
                    "fecha_canje": (d.regalo.fecha_canje if d.regalo and d.regalo.fecha_canje else corrida.fecha_ejecucion),
                }
                for d in corrida.detalles.select_related('regalo').all()
            ]
            contexto_reporte = {
                "evento": self.evento.nombre,
                "es_corrida": True,
                "fecha_ejecucion": corrida.fecha_ejecucion,
                "ejecutor": corrida.ejecutado_por.get_full_name() if corrida.ejecutado_por else "Operador de Evento",
                "total_asignados": corrida.total_regalos_asignados,
                "numero_corrida": corrida.numero_corrida,
                "hash_integridad": corrida.hash_integridad or "N/A",
                "detalles": detalles_regalos,
            }
        else:
            regalos_canjeados = list(
                Regalo.objects.filter(evento=self.evento, canjeado=True)
                .select_related('invitado')
                .order_by('numero')
            )
            if not regalos_canjeados:
                raise Http404("No existen corridas ni regalos canjeados para este evento.")

            operador = self.request.user.get_full_name() if getattr(self.request.user, "is_authenticated", False) else "Operador de Evento"
            ultima_fecha = max(
                (r.fecha_canje for r in regalos_canjeados if r.fecha_canje),
                default=self.evento.fecha_evento,
            )

            detalles_regalos = [
                {
                    "numero": f"{r.numero:03d}",
                    "regalo": r.nombre,
                    "ganador": r.ganador_nombre or (r.invitado.nombre_completo if r.invitado else "Sin Nombre"),
                    "destacado": r.destacado,
                    "fecha_canje": r.fecha_canje,
                }
                for r in regalos_canjeados
            ]

            contexto_reporte = {
                "evento": self.evento.nombre,
                "es_corrida": False,
                "fecha_ejecucion": ultima_fecha,
                "ejecutor": operador or "Operador de Evento",
                "total_asignados": len(detalles_regalos),
                "numero_corrida": "Directo (Sin Corrida)",
                "hash_integridad": "CANJE DIRECTO (REGISTROS)",
                "detalles": detalles_regalos,
            }

        context.update(contexto_reporte)
        return context


class InvitadoListView(
    PermissionRequiredMixin,
    SessionFilterStateMixin,
    ResponsiveViewModeMixin,
    SearchableListMixin,
    PageTitleMixin,
    BreadcrumbsMixin,
    ExportMixin,
    SingleTableMixin,
    FilterView
):
    permission_required = 'regalos.view_invitado'
    template_name = 'apps/regalos/invitados/list.html'
    page_title = 'Invitados'
    model = Invitado
    table_class = InvitadoTable
    paginate_by = 12
    search_fields = ['primer_nombre', 'segundo_nombre', 'primer_apellido', 'segundo_apellido']
    export_name = 'Invitados'
    filterset_fields = ['asistio']

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['evento'] = self.evento
        return context

    def get_queryset(self):
        self.evento = get_object_or_404(Evento, slug=self.kwargs['evento_slug'])
        qs = super().get_queryset()
        qs = qs.filter(evento=self.evento)
        return qs

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos', 'url': reverse('regalos:eventos__list')},
            {'title': self.evento, 'url': reverse('regalos:eventos__detail', args=[self.evento.pk])},
            {'title': 'Invitados'},
        ]


class InvitadoSeguimientoInvitadosView(BreadcrumbsMixin, SingleTableView):
    model = Invitado
    table_class = InvitadoSeguimientoTable
    template_name = "apps/regalos/invitados/rh_seguimiento.html"
    paginate_by = 50

    def dispatch(self, request, *args, **kwargs):
        self.evento = get_object_or_404(Evento, slug=self.kwargs["evento_slug"])
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        regalos_prefetch = Prefetch(
            "regalos_ganados",
            queryset=Regalo.objects.filter(evento=self.evento, canjeado=True).order_by("-fecha_canje"),
            to_attr="regalos_canjeados_list",
        )
        qs = (
            Invitado.objects.filter(evento=self.evento)
            .select_related("categoria")
            .prefetch_related(regalos_prefetch)
        )

        estado = (self.request.GET.get("estado") or "").strip()
        if estado == "escaneado":
            qs = qs.filter(asistio=True)
        elif estado == "faltante":
            qs = qs.filter(asistio=False)
        elif estado == "con_regalo":
            qs = qs.filter(regalos_ganados__evento=self.evento, regalos_ganados__canjeado=True).distinct()

        q = (self.request.GET.get("q") or "").strip()
        if q:
            qs = qs.filter(
                Q(primer_nombre__icontains=q)
                | Q(segundo_nombre__icontains=q)
                | Q(primer_apellido__icontains=q)
                | Q(segundo_apellido__icontains=q)
                | Q(codigo_qr__icontains=q)
            )

        return qs.order_by("asistio", "primer_nombre", "primer_apellido")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        base_qs = Invitado.objects.filter(evento=self.evento)
        total = base_qs.count()
        escaneados = base_qs.filter(asistio=True).count()
        faltantes = total - escaneados
        con_regalo = (
            base_qs.filter(regalos_ganados__evento=self.evento, regalos_ganados__canjeado=True)
            .distinct()
            .count()
        )

        context.update({
            "evento": self.evento,
            "estado_filtro": self.request.GET.get("estado", ""),
            "total_invitados": total,
            "total_escaneados": escaneados,
            "total_faltantes": faltantes,
            "total_con_regalo": con_regalo,
        })
        return context

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos', 'url': reverse('regalos:eventos__list')},
            {'title': self.evento, 'url': reverse('regalos:eventos__detail', args=[self.evento.pk])},
            {'title': 'Invitados', 'url': reverse('regalos:invitados__list', args=[self.evento.slug])},
            {'title': 'Seguimiento RH'}
        ]


class InvitadoCreateView(
    PermissionRequiredMixin,
    PageTitleMixin,
    BreadcrumbsMixin,
    SuccessMessageMixin,
    CreateView,
):
    permission_required = 'regalos.add_invitado'
    template_name = 'apps/regalos/invitados/create.html'
    page_title = 'Crear Invitado'
    model = Invitado
    form_class = InvitadoForm
    success_message = 'Invitado registrado correctamente.'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['evento'] = self.evento
        return kwargs

    def dispatch(self, request, *args, **kwargs):
        self.evento = get_object_or_404(Evento, slug=self.kwargs['evento_slug'])
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        form.instance.evento = self.evento
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['evento'] = self.evento
        return context

    def get_success_url(self) -> str:
        return reverse('regalos:invitados__list', args=[self.evento.slug])

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos', 'url': reverse('regalos:eventos__list')},
            {'title': self.evento, 'url': reverse('regalos:eventos__detail', args=[self.evento.pk])},
            {'title': 'Invitados', 'url': reverse('regalos:invitados__list', args=[self.evento.slug])},
            {'title': 'Crear'},
        ]


def enviar_qr_invitado(request, pk):
    invitado = get_object_or_404(Invitado, pk=pk)

    if not invitado.telefono:
        messages.error(request, 'El invitado no tiene número de teléfono')
        return redirect('regalos:invitados__list', invitado.evento.slug)

    enviar_qr_invitado_task.delay(pk)
    messages.info(request, f'Enviando qr al invitado: {invitado}')
    return redirect('regalos:invitados__list', invitado.evento.slug)


class InvitadoUpdateView(
    PermissionRequiredMixin,
    PageTitleMixin,
    BreadcrumbsMixin,
    SuccessMessageMixin,
    UpdateView,
):
    permission_required = 'regalos.change_invitado'
    template_name = 'apps/regalos/invitados/update.html'
    page_title = 'Editar Invitado'
    model = Invitado
    form_class = InvitadoForm
    success_message = 'Invitado actualizado correctamente.'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['evento'] = self.evento
        return kwargs

    def dispatch(self, request, *args, **kwargs):
        self.object = self.get_object()
        self.evento = self.object.evento
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['evento'] = self.evento
        return context

    def get_success_url(self) -> str:
        return reverse('regalos:invitados__list', args=[self.evento.slug])

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos', 'url': reverse('regalos:eventos__list')},
            {'title': self.evento, 'url': reverse('regalos:eventos__detail', args=[self.evento.pk])},
            {'title': 'Invitados', 'url': reverse('regalos:invitados__list', args=[self.evento.slug])},
            {'title': 'Editar'},
        ]


class InvitadoDetailView(
    PermissionRequiredMixin,
    SedePermissionMixin,
    PageTitleMixin,
    BreadcrumbsMixin,
    DetailView,
):
    permission_required = 'regalos.view_invitado'
    template_name = 'apps/regalos/invitados/detail.html'
    page_title = 'Detalle del Invitado'
    model = Invitado

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['evento'] = self.object.evento
        context['regalos_ganados'] = self.object.regalos_ganados.all()
        return context

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos', 'url': reverse('regalos:eventos__list')},
            {'title': self.evento, 'url': reverse('regalos:eventos__detail', args=[self.evento.pk])},
            {'title': 'Invitados', 'url': reverse('regalos:invitados__list', args=[self.object.evento.slug])},
            {'title': self.object.nombre_completo},
        ]


class InvitadoDeleteView(
    PermissionRequiredMixin,
    SuccessMessageMixin,
    DeleteView,
):
    permission_required = 'regalos.delete_invitado'
    model = Invitado
    success_message = 'Invitado eliminado correctamente.'

    def dispatch(self, request, *args, **kwargs):
        self.object = self.get_object()
        self.evento = self.object.evento
        return super().dispatch(request, *args, **kwargs)

    def get_success_url(self) -> str:
        return reverse('regalos:invitados__list', args=[self.evento.slug])


COLUMNAS_EXPORTACION_INVITADOS = [
    "codigo_qr",
    "categoria",
    "primer_nombre",
    "segundo_nombre",
    "primer_apellido",
    "segundo_apellido",
    "grupo",
    "observaciones",
    "telefono",
    "qr_enviado_en",
    "confirmacion_recibida",
    "confirmacion_recibida_en",
    "asistio",
    "regalo_numero",
    "regalo_nombre",
    "regalo_canjeado",
    "regalo_fecha_canje",

]

HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")
CSS_NAMED_COLORS = {
    "red": "EF4444",
    "blue": "3B82F6",
    "green": "22C55E",
    "yellow": "EAB308",
    "orange": "F97316",
    "purple": "A855F7",
    "pink": "EC4899",
    "cyan": "06B6D4",
    "teal": "14B8A6",
    "indigo": "6366F1",
    "gray": "6B7280",
    "grey": "6B7280",
}


def _excel_datetime(dt):
    """Convierte cualquier datetime o time (aware o naive) a naive en hora local para openpyxl."""
    if not dt:
        return ""
    if isinstance(dt, datetime):
        if timezone.is_aware(dt):
            dt = timezone.localtime(dt)
        return dt.replace(tzinfo=None)
    if isinstance(dt, time):
        return dt.replace(tzinfo=None)
    return dt


def _color_pastel_argb(color_valor: str | None) -> str | None:
    """
    Convierte un color hex o nombre CSS a un tono pastel suave en formato ARGB (FFRRGGBB)
    para que los rows en Excel sean legibles con texto oscuro.
    """
    if not color_valor:
        return None

    valor = str(color_valor).strip().lower()
    match = HEX_RE.match(valor)
    if match:
        hex6 = match.group(1).upper()
    else:
        hex6 = CSS_NAMED_COLORS.get(valor)
        if not hex6:
            return None

    r = int(hex6[0:2], 16)
    g = int(hex6[2:4], 16)
    b = int(hex6[4:6], 16)

    # Mezcla con blanco (82% blanco / 18% color) para lograr un fondo pastel limpio
    r_pastel = round(r * 0.18 + 255 * 0.82)
    g_pastel = round(g * 0.18 + 255 * 0.82)
    b_pastel = round(b * 0.18 + 255 * 0.82)

    return f"FF{r_pastel:02X}{g_pastel:02X}{b_pastel:02X}"


class InvitadosExportarExcelView(View):
    def get(self, request, evento_slug: str):
        evento = get_object_or_404(Evento, slug=evento_slug)

        regalos_prefetch = Prefetch(
            "regalos_ganados",
            queryset=Regalo.objects.filter(evento=evento).order_by("-canjeado", "-fecha_canje", "numero"),
            to_attr="regalos_evento_list",
        )

        invitados = (
            Invitado.objects.filter(evento=evento)
            .select_related("categoria")
            .prefetch_related(regalos_prefetch)
            .order_by(
                "categoria__nombre",
                "primer_nombre",
                "segundo_nombre",
                "primer_apellido",
                "segundo_apellido",
            )
        )

        wb = Workbook()
        ws = wb.active
        ws.title = "Invitados"

        header_fill = PatternFill(start_color="FF1E293B", end_color="FF1E293B", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFFFF")
        header_alignment = Alignment(horizontal="left", vertical="center")

        ws.append(COLUMNAS_EXPORTACION_INVITADOS)
        ws.row_dimensions[1].height = 24

        for col_idx in range(1, len(COLUMNAS_EXPORTACION_INVITADOS) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_alignment

        default_font = Font(name="Calibri", size=10, color="FF0F172A")
        row_alignment = Alignment(horizontal="left", vertical="center", wrap_text=False)
        style_cache: dict[str, tuple[PatternFill, Font]] = {}

        idx_fecha_canje = COLUMNAS_EXPORTACION_INVITADOS.index("regalo_fecha_canje") + 1
        columnas_fecha = {10, 12, idx_fecha_canje}

        for inv in invitados:
            regalos_inv = getattr(inv, "regalos_evento_list", [])
            regalo = regalos_inv[0] if regalos_inv else None

            valores = [
                str(inv.codigo_qr) if inv.codigo_qr else "",
                inv.categoria.nombre if inv.categoria else "",
                inv.primer_nombre or "",
                inv.segundo_nombre or "",
                inv.primer_apellido or "",
                inv.segundo_apellido or "",
                inv.grupo or "",
                inv.observaciones or "",
                inv.telefono or "",
                _excel_datetime(inv.qr_enviado_en),
                "Sí" if inv.confirmacion_recibida else "No",
                _excel_datetime(inv.confirmacion_recibida_en),
                "Sí" if inv.asistio else "No",
                regalo.numero if regalo else "",
                regalo.nombre if regalo else "",
                ("Sí" if regalo.canjeado else "Asignado (sin canjear)") if regalo else "",
                _excel_datetime(regalo.fecha_canje) if regalo else None,
            ]
            ws.append(valores)
            fila_actual = ws.max_row
            ws.row_dimensions[fila_actual].height = 20

            color_raw = inv.categoria.color if inv.categoria else None
            row_fill = None
            row_font = default_font

            if color_raw:
                paleta = generar_paleta_categoria(color_raw)
                cache_key = paleta["excel_bg"]
                if cache_key not in style_cache:
                    style_cache[cache_key] = (
                        PatternFill(
                            start_color=paleta["excel_bg"],
                            end_color=paleta["excel_bg"],
                            fill_type="solid",
                        ),
                        Font(name="Calibri", size=10, color=paleta["excel_text"]),
                    )
                row_fill, row_font = style_cache[cache_key]

            for col_idx in range(1, len(COLUMNAS_EXPORTACION_INVITADOS) + 1):
                cell = ws.cell(row=fila_actual, column=col_idx)
                cell.font = row_font
                cell.alignment = row_alignment
                if col_idx in columnas_fecha and cell.value:
                    cell.number_format = "yyyy-mm-dd hh:mm:ss"
                if row_fill:
                    cell.fill = row_fill

        # Congelar encabezado, activar autofiltro y ajustar ancho de columnas
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNAS_EXPORTACION_INVITADOS))}{ws.max_row}"

        for col_idx, col_name in enumerate(COLUMNAS_EXPORTACION_INVITADOS, start=1):
            max_len = len(col_name)
            for row_idx in range(2, ws.max_row + 1):
                val = ws.cell(row=row_idx, column=col_idx).value
                if val:
                    max_len = max(max_len, len(str(val)))
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 4, 45)

        nombre_archivo = f"invitados_{slugify(evento.slug) or evento.pk}.xlsx"
        response = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        response["Content-Disposition"] = f'attachment; filename="{nombre_archivo}"'
        wb.save(response)
        return response


class InvitadoImportView(
    PermissionRequiredMixin,
    SedePermissionMixin,
    PageTitleMixin,
    BreadcrumbsMixin,
    View
):
    permission_required = 'regalos.add_invitado'
    template_name = 'apps/regalos/invitados/import.html'
    form_class = ImportarInvitadoForm
    page_title = 'Importar Invitados'

    def get_success_url(self) -> str:
        return reverse('regalos:invitados__list', args=[self.evento.slug])

    def get_import_url(self) -> str:
        return reverse('regalos:invitados__import', args=[self.evento.slug])

    def dispatch(self, request, *args, **kwargs):
        self.evento = get_object_or_404(Evento, slug=self.kwargs['evento_slug'])
        return super().dispatch(request, *args, **kwargs)

    def get_campos_importacion(self):
        resource = InvitadoResource(evento=self.evento)
        campos_automaticos = {'id', 'evento'}

        campos_archivo = []
        automaticos = []

        for field in resource.get_fields():
            col_name = field.column_name
            if col_name in campos_automaticos:
                automaticos.append(col_name)
                continue

            opcional = False
            try:
                model_field = Invitado._meta.get_field(field.attribute or col_name)
                opcional = bool(
                    model_field.blank
                    or model_field.null
                    or model_field.default is not NOT_PROVIDED
                )
            except Exception:
                opcional = True

            campos_archivo.append({
                'nombre': col_name,
                'opcional': opcional,
            })

        return {
            'columnas': campos_archivo,
            'automaticos': automaticos,
        }

    def _build_context(self, form=None, **extra):
        info_campos = self.get_campos_importacion()
        context = {
            'form': form or self.form_class(),
            'evento': self.evento,
            'campos_importacion': info_campos['columnas'],
            'campos_automaticos': info_campos['automaticos'],
        }
        context.update(extra)
        return context

    def _cargar_dataset(self, raw_bytes: bytes, filename: str) -> Dataset:
        ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else 'xlsx'
        return Dataset().load(raw_bytes, format=ext)

    def _safe_delete(self, path: str | None):
        if path and default_storage.exists(path):
            default_storage.delete(path)

    def get(self, request, *args, **kwargs):
        return render(self.request, self.template_name, self._build_context())

    def post(self, request, *args, **kwargs):
        confirmar = request.POST.get('confirmar') == '1'
        cancelar = request.POST.get('cancelar') == '1'
        tmp_path = request.POST.get('tmp_file_path')

        # Cancelar preview y limpiar temporal
        if cancelar:
            self._safe_delete(tmp_path)
            messages.info(request, 'Previsualización cancelada.')
            return redirect(self.get_import_url())

        # PASO 2: Confirmar e importar definitivamente el archivo previamente validado
        if confirmar and tmp_path:
            if not default_storage.exists(tmp_path):
                messages.error(request, 'El archivo temporal expiró. Súbelo nuevamente.')
                return redirect(self.get_import_url())

            try:
                with default_storage.open(tmp_path, 'rb') as f:
                    raw_bytes = f.read()
                dataset = self._cargar_dataset(raw_bytes, os.path.basename(tmp_path))
                resource = InvitadoResource(evento=self.evento)
                result = resource.import_data(dataset, dry_run=False, raise_errors=False)
            except Exception as e:
                self._safe_delete(tmp_path)
                messages.error(request, f'Error al importar el archivo: {e}')
                return redirect(self.get_import_url())

            self._safe_delete(tmp_path)

            if result.has_errors() or result.has_validation_errors():
                messages.error(
                    request,
                    f"Hubo errores al importar para '{self.evento.nombre}'. Revisa el detalle."
                )
                return render(
                    request,
                    self.template_name,
                    self._build_context(result=result)
                )

            total_importados = result.totals.get('new', 0) + result.totals.get('update', 0)
            messages.success(
                request,
                f"¡Se importaron {total_importados} invitados "
                f"({result.totals.get('new', 0)} nuevos, {result.totals.get('update', 0)} actualizados) "
                f"para el evento '{self.evento.nombre}'!"
            )
            return redirect(self.get_success_url())

        # PASO 1: Validar formulario, ejecutar dry_run=True y generar preview
        form = self.form_class(request.POST, request.FILES)
        if not form.is_valid():
            return render(
                request,
                self.template_name,
                self._build_context(form=form)
            )

        archivo = form.cleaned_data['archivo']
        raw_bytes = archivo.read()

        try:
            dataset = self._cargar_dataset(raw_bytes, archivo.name)
        except Exception as e:
            messages.error(request, f'No se pudo leer el archivo: {e}')
            return render(
                request,
                self.template_name,
                self._build_context(form=form)
            )

        # Limpia cualquier temporal anterior si el usuario reenvió el formulario
        self._safe_delete(tmp_path)

        resource = InvitadoResource(evento=self.evento)
        result = resource.import_data(dataset, dry_run=True, raise_errors=False)

        raw_rows = list(dataset.dict)
        preview_rows = []
        for idx, row in enumerate(result.rows):
            raw = raw_rows[idx] if idx < len(raw_rows) else {}
            preview_rows.append({
                'num': idx + 1,
                'row': row,
                'raw': raw,
            })

        ext = archivo.name.rsplit('.', 1)[-1].lower() if '.' in archivo.name else 'xlsx'
        saved_path = default_storage.save(
            f"tmp_imports/invitados_{self.evento.pk}_{uuid.uuid4().hex}.{ext}",
            ContentFile(raw_bytes)
        )
        headers = list(dataset.headers) if dataset.headers else [
            c['nombre'] for c in self.get_campos_importacion()['columnas']
        ]

        resource = InvitadoResource(evento=self.evento)
        result = resource.import_data(dataset, dry_run=False, raise_errors=False)

        base_errors_list = [str(err.error) for err in result.base_errors]
        invalid_rows_list = [(r.number, r.error_dict) for r in result.invalid_rows]
        row_errors_list = [
            (line, [str(e.error) for e in errs])
            for line, errs in result.row_errors()
        ]

        return render(
            request,
            self.template_name,
            self._build_context(
                form=form,
                result=result,
                headers=headers,
                tmp_file_path=saved_path,
                preview_mode=True,
                preview_rows=preview_rows,
                base_errors_list=base_errors_list,
                invalid_rows_list=invalid_rows_list,
                row_errors_list=row_errors_list,
            )
        )

    def get_breadcrumbs(self):
        return [
            {'title': 'Inicio', 'url': reverse('home')},
            {'title': 'Eventos', 'url': reverse('regalos:eventos__list')},
            {'title': self.evento, 'url': reverse('regalos:list', args=[self.evento.slug])},
            {'title': 'Invitados', 'url': reverse('regalos:invitados__list', args=[self.evento.slug])},
            {'title': 'Importar Invitados'},
        ]


class InvitadoPDFView(
    PermissionRequiredMixin,
    SedePermissionMixin,
    WeasyTemplateResponseMixin,
    TemplateView,
):
    permission_required = 'regalos.view_invitado'
    pdf_attachment = False
    template_name = 'apps/regalos/invitados/pdf.html'

    card_width_mm = 90
    card_height_mm = 47   # Ajustado de 50 a 47mm para dejar espacio al encabezado de grupo sin desbordar la hoja
    qr_size_mm = 23
    cols_per_page = 3
    rows_per_page = 3

    def dispatch(self, request, *args, **kwargs):
        self.evento = get_object_or_404(Evento, slug=self.kwargs['evento_slug'])
        return super().dispatch(request, *args, **kwargs)

    def _parse_id_list(self, raw_values):
        ids = []
        for val in raw_values:
            if not val:
                continue
            for part in str(val).split(','):
                part = part.strip()
                if part.isdigit():
                    ids.append(int(part))
        return ids

    def get_queryset(self):
        queryset = (
            Invitado.objects
            .filter(evento=self.evento)
            .select_related('categoria')
        )

        # 1. Filtro por uno o múltiples IDs (?pk=1,2,3 o ?pks=1,2,3 o ?pk=1&pk=2)
        raw_pks = []
        if self.kwargs.get('pk'):
            raw_pks.append(self.kwargs['pk'])
        raw_pks.extend(self.request.GET.getlist('pk'))
        raw_pks.extend(self.request.GET.getlist('pks'))
        pk_list = self._parse_id_list(raw_pks)
        if pk_list:
            queryset = queryset.filter(pk__in=pk_list)

        # 2. Filtro por uno o múltiples códigos QR (?codigo_qr=uuid1,uuid2)
        raw_qrs = []
        if self.kwargs.get('codigo_qr'):
            raw_qrs.append(self.kwargs['codigo_qr'])
        raw_qrs.extend(self.request.GET.getlist('codigo_qr'))
        qr_list = [q.strip() for item in raw_qrs for q in str(item).split(',') if q.strip()]
        if qr_list:
            queryset = queryset.filter(codigo_qr__in=qr_list)

        # 3. Filtro por grupo(s) (?grupo=VENTAS o ?grupos=BBH,OBRA)
        raw_grupos = self.request.GET.getlist('grupo') + self.request.GET.getlist('grupos')
        grupos_list = [g.strip() for item in raw_grupos for g in str(item).split(',') if g.strip()]
        if grupos_list:
            q_grupos = Q()
            for g in grupos_list:
                if g.lower() == 'sin_grupo':
                    q_grupos |= Q(grupo__isnull=True) | Q(grupo__exact='')
                else:
                    q_grupos |= Q(grupo__iexact=g)
            queryset = queryset.filter(q_grupos)

        # 4. Búsqueda opcional por texto (?q=garcia)
        q_text = (self.request.GET.get('q') or '').strip()
        if q_text:
            queryset = queryset.filter(
                Q(primer_nombre__icontains=q_text)
                | Q(segundo_nombre__icontains=q_text)
                | Q(primer_apellido__icontains=q_text)
                | Q(segundo_apellido__icontains=q_text)
            )

        # Ordenar agrupando por 'grupo' (los nulos/vacíos al final) y luego alfabéticamente
        return queryset.order_by(
            F('grupo').asc(nulls_last=True),
            'primer_nombre',
            'segundo_nombre',
            'primer_apellido',
            'segundo_apellido',
        )

    def _build_grouped_grid_pages(self, items):
        """
        Construye páginas independientes por cada grupo.
        Cada elemento de `pages` representa una hoja física con:
        - grupo: nombre del grupo
        - page_num: página actual dentro de ese grupo
        - total_pages: total de páginas de ese grupo
        - rows: matriz de filas x columnas de tarjetas
        """
        per_page = self.cols_per_page * self.rows_per_page
        pages = []

        for grupo_nombre, group_iter in groupby(items, key=lambda x: x['grupo']):
            group_items = list(group_iter)
            total_group_pages = (len(group_items) + per_page - 1) // per_page

            for page_idx, page_start in enumerate(range(0, len(group_items), per_page), start=1):
                page_items = group_items[page_start:page_start + per_page]
                rows = [
                    page_items[row_start:row_start + self.cols_per_page]
                    for row_start in range(0, len(page_items), self.cols_per_page)
                ]
                pages.append({
                    'grupo': grupo_nombre,
                    'page_num': page_idx,
                    'total_pages': total_group_pages,
                    'total_invitados': len(group_items),
                    'rows': rows,
                })

        return pages

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        invitados = self.get_queryset()

        items = []
        for invitado in invitados:
            categoria = getattr(invitado, 'categoria', None)
            categoria_nombre = (
                getattr(categoria, 'nombre', None)
                or (str(categoria) if categoria else '')
            )
            categoria_descripcion = (
                (getattr(categoria, 'descripcion', None) or '').strip()
                if categoria else ''
            )
            raw_color = getattr(categoria, 'color', None) if categoria else None
            paleta = generar_paleta_categoria(raw_color, default_hex='#0284c7')
            grupo_limpio = (invitado.grupo or '').strip() or 'SIN GRUPO'

            items.append({
                'invitado': invitado,
                'grupo': grupo_limpio,
                'categoria_nombre': categoria_nombre,
                'categoria_descripcion': categoria_descripcion,
                'color': paleta['bg'],
                'border_color': paleta['border'],
                'text_color': paleta['text'],
                'subtext_color': paleta['subtext'],
                'qr_code_base64': generar_qr_base64(invitado.codigo_qr),
            })

        context['evento'] = self.evento
        context['items'] = items
        context['grid_pages'] = self._build_grouped_grid_pages(items)
        context['es_individual'] = len(items) == 1
        context['card_width_mm'] = self.card_width_mm
        context['card_height_mm'] = self.card_height_mm
        context['qr_size_mm'] = self.qr_size_mm
        return context

    def get_pdf_filename(self):
        pk = self.kwargs.get('pk') or self.request.GET.get('pk')
        grupo = self.request.GET.get('grupo')
        if pk and ',' not in str(pk):
            return f'credencial_invitado_{pk}.pdf'
        if grupo:
            return f'credenciales_{self.evento.slug}_{grupo}.pdf'
        return f'credenciales_invitados_{self.evento.slug}.pdf'


# =============================================================================
# BULK ACTIONS — Acciones masivas sobre regalos de un evento
# =============================================================================

class RegaloBulkActionView(PermissionRequiredMixin, View):
    """
    API endpoint para ejecutar acciones masivas sobre regalos seleccionados.

    POST body:
      - action   : str  — 'delete' | 'marcar_destacado' | 'quitar_destacado' | 'resetear_canje'
      - ids[]    : list — PKs de los regalos a procesar (deben pertenecer al evento)

    Responde con JSON: { status, message, affected }
    """
    permission_required = 'regalos.change_regalo'

    # Para delete se requiere permiso adicional; lo chequeamos dentro del handler.
    ALLOWED_ACTIONS = {
        'delete',
        'marcar_destacado',
        'quitar_destacado',
        'resetear_canje',
    }

    def post(self, request, evento_slug):
        evento = get_object_or_404(Evento, slug=evento_slug)

        action = request.POST.get('action', '').strip()
        raw_ids = request.POST.getlist('ids[]')

        # --- Validaciones básicas ---
        if action not in self.ALLOWED_ACTIONS:
            return JsonResponse(
                {'status': 'error', 'message': f'Acción "{action}" no reconocida.'},
                status=400
            )

        try:
            ids = [int(pk) for pk in raw_ids if pk]
        except ValueError:
            return JsonResponse({'status': 'error', 'message': 'IDs inválidos.'}, status=400)

        if not ids:
            return JsonResponse(
                {'status': 'error', 'message': 'No se seleccionaron registros.'},
                status=400
            )

        # Restringir siempre al evento para evitar escalada de privilegios
        qs = Regalo.objects.filter(pk__in=ids, evento=evento)

        if not qs.exists():
            return JsonResponse(
                {'status': 'error', 'message': 'Los registros seleccionados no pertenecen a este evento.'},
                status=404
            )

        try:
            with transaction.atomic():
                if action == 'delete':
                    if not request.user.has_perm('regalos.delete_regalo'):
                        return JsonResponse(
                            {'status': 'error', 'message': 'No tienes permiso para eliminar regalos.'},
                            status=403
                        )
                    # Proteger regalos ya canjeados: advertir pero no impedir (opcional)
                    canjeados = qs.filter(canjeado=True).count()
                    affected, _ = qs.delete()
                    msg = f'{affected} regalo(s) eliminado(s).'
                    if canjeados:
                        msg += f' ({canjeados} ya estaban canjeados)'

                elif action == 'marcar_destacado':
                    affected = qs.update(destacado=True)
                    msg = f'{affected} regalo(s) marcado(s) como destacado.'

                elif action == 'quitar_destacado':
                    affected = qs.update(destacado=False)
                    msg = f'{affected} regalo(s) quitado(s) de destacados.'

                elif action == 'resetear_canje':
                    # Solo permitir si tiene permiso de cambio sobre el modelo
                    affected = qs.update(
                        canjeado=False,
                        invitado=None,
                        ganador_nombre=None,
                        fecha_canje=None,
                    )
                    msg = f'Canje reseteado en {affected} regalo(s).'

                else:
                    return JsonResponse({'status': 'error', 'message': 'Acción inválida.'}, status=400)

        except Exception as exc:
            return JsonResponse(
                {'status': 'error', 'message': f'Error al ejecutar la acción: {exc}'},
                status=500
            )

        return JsonResponse({'status': 'success', 'message': msg, 'affected': affected})
