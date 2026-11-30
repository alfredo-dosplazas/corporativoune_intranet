from django.db.models import Q
from import_export import fields, resources
from import_export.widgets import ForeignKeyWidget

from apps.regalos.models import CategoriaRegalo, Evento, Invitado, Regalo
from apps.regalos.tasks import descargar_imagen_regalo_task


def _limpiar_texto(valor) -> str:
    if valor is None:
        return ""
    return " ".join(str(valor).strip().split())


class CategoriaPorEventoWidget(ForeignKeyWidget):
    def __init__(self, model, field="nombre", evento=None, *args, **kwargs):
        super().__init__(model, field=field, *args, **kwargs)
        self.evento = evento

    def clean(self, value, row=None, **kwargs):
        nombre_limpio = _limpiar_texto(value)
        if not nombre_limpio:
            return None

        qs = self.get_queryset(value, row, **kwargs)
        if self.evento:
            qs = qs.filter(evento=self.evento)

        return qs.filter(nombre__iexact=nombre_limpio).first()


class RegaloResource(resources.ModelResource):
    evento = fields.Field(
        column_name="evento",
        attribute="evento",
        widget=ForeignKeyWidget(Evento, field="slug"),
    )
    categoria = fields.Field(
        column_name="categoria",
        attribute="categoria",
        widget=CategoriaPorEventoWidget(CategoriaRegalo, field="nombre"),
    )

    class Meta:
        model = Regalo
        fields = ("id", "evento", "numero", "nombre", "destacado", "categoria")
        export_order = fields
        # Solo campos presentes en el archivo; el alcance por evento se fuerza en get_instance
        import_id_fields = ("numero",)

    def __init__(self, evento=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.evento = evento
        if "categoria" in self.fields:
            self.fields["categoria"].widget.evento = evento

    def init_instance(self, row=None):
        instance = super().init_instance(row)
        if self.evento:
            instance.evento = self.evento
        return instance

    def get_instance(self, instance_loader, row):
        if not self.evento:
            return super().get_instance(instance_loader, row)

        numero = row.get("numero")
        if numero in (None, ""):
            return None

        return Regalo.objects.filter(
            evento=self.evento,
            numero=numero,
        ).first()

    def before_import_row(self, row, **kwargs):
        if self.evento:
            row["evento"] = self.evento.slug
        if "nombre" in row:
            row["nombre"] = _limpiar_texto(row["nombre"])

    def skip_row(self, instance, original, *args, **kwargs):
        if not getattr(instance, "numero", None) or not getattr(instance, "nombre", None):
            return True
        return super().skip_row(instance, original, *args, **kwargs)

    def after_save_instance(self, instance, original, *args, **kwargs):
        super().after_save_instance(instance, original, *args, **kwargs)
        if not original and not instance.imagen:
            descargar_imagen_regalo_task.delay(instance.pk, instance.nombre)


class InvitadoResource(resources.ModelResource):
    evento = fields.Field(
        column_name="evento",
        attribute="evento",
        widget=ForeignKeyWidget(Evento, field="slug"),
    )
    categoria = fields.Field(
        column_name="categoria",
        attribute="categoria",
        widget=CategoriaPorEventoWidget(CategoriaRegalo, field="nombre"),
    )

    class Meta:
        model = Invitado
        fields = (
            "id",
            "evento",
            "primer_nombre",
            "segundo_nombre",
            "primer_apellido",
            "segundo_apellido",
            "grupo",
            "observaciones",
            "categoria",
        )
        export_order = fields
        # Solo campos presentes en el archivo; el alcance por evento se fuerza en get_instance
        import_id_fields = (
            "primer_nombre",
            "segundo_nombre",
            "primer_apellido",
            "segundo_apellido",
        )

    def __init__(self, evento=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.evento = evento
        if "categoria" in self.fields:
            self.fields["categoria"].widget.evento = evento

    def init_instance(self, row=None):
        instance = super().init_instance(row)
        if self.evento:
            instance.evento = self.evento
        return instance

    def get_instance(self, instance_loader, row):
        if not self.evento:
            return super().get_instance(instance_loader, row)

        pn = _limpiar_texto(row.get("primer_nombre"))
        sn = _limpiar_texto(row.get("segundo_nombre"))
        pa = _limpiar_texto(row.get("primer_apellido"))
        sa = _limpiar_texto(row.get("segundo_apellido"))

        if not pn or not pa:
            return None

        qs = Invitado.objects.filter(
            evento=self.evento,
            primer_nombre__iexact=pn,
            primer_apellido__iexact=pa,
        )

        if sn:
            qs = qs.filter(segundo_nombre__iexact=sn)
        else:
            qs = qs.filter(Q(segundo_nombre="") | Q(segundo_nombre__isnull=True))

        if sa:
            qs = qs.filter(segundo_apellido__iexact=sa)
        else:
            qs = qs.filter(Q(segundo_apellido="") | Q(segundo_apellido__isnull=True))

        return qs.first()

    def before_import_row(self, row, **kwargs):
        if self.evento:
            row["evento"] = self.evento.slug

        for campo in ("primer_nombre", "segundo_nombre", "primer_apellido", "segundo_apellido"):
            if campo in row:
                row[campo] = _limpiar_texto(row[campo])

        for campo in ("grupo", "observaciones"):
            if campo in row and row[campo] is not None:
                row[campo] = _limpiar_texto(row[campo])

    def skip_row(self, instance, original, *args, **kwargs):
        if not getattr(instance, "primer_nombre", None) or not getattr(instance, "primer_apellido", None):
            return True
        return super().skip_row(instance, original, *args, **kwargs)