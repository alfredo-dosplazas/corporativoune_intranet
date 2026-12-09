from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('regalos', '0008_categoriaregalo_regalo_categoria'),
    ]

    operations = [
        migrations.AddField(
            model_name='invitado',
            name='foto',
            field=models.ImageField(blank=True, null=True, upload_to='invitados'),
        ),
        migrations.AddField(
            model_name='invitado',
            name='primer_apellido',
            field=models.CharField(default='', max_length=200),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='invitado',
            name='primer_nombre',
            field=models.CharField(default='', max_length=200),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='invitado',
            name='segundo_apellido',
            field=models.CharField(default='', max_length=200),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='invitado',
            name='segundo_nombre',
            field=models.CharField(default='', max_length=200),
            preserve_default=False,
        ),
        migrations.AlterUniqueTogether(
            name='categoriaregalo',
            unique_together={('evento', 'nombre')},
        ),
        # 1. Cambiar unique_together ANTES de eliminar 'nombre_completo'
        migrations.AlterUniqueTogether(
            name='invitado',
            unique_together={('evento', 'primer_nombre', 'segundo_nombre', 'primer_apellido', 'segundo_apellido')},
        ),
        # 2. Eliminar la columna 'nombre_completo' después de quitar su índice único
        migrations.RemoveField(
            model_name='invitado',
            name='nombre_completo',
        ),
    ]