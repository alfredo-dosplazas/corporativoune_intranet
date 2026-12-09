from django.core.management.base import BaseCommand
from apps.core.tasks import enviar_correo_task


class Command(BaseCommand):
    help = "Ejecuta enviar_correo_task de forma síncrona para probar plantillas en Mailpit/Outlook"

    def add_arguments(self, parser):
        parser.add_argument("--to", nargs="+", required=True, help="Destinatario(s)")
        parser.add_argument("--subject", default="Test Outlook Template", help="Asunto")
        parser.add_argument("--template", default=None, help="Ruta del template HTML")
        parser.add_argument("--html", default=None, help="HTML directo")
        parser.add_argument("--text", default=None, help="Texto plano")

    def handle(self, *args, **options):
        result = enviar_correo_task.apply(kwargs={
            "subject": options["subject"],
            "to": options["to"],
            "template_name": options["template"],
            "html_content": options["html"],
            "text_content": options["text"],
        })
        if result.failed():
            self.stderr.write(self.style.ERROR(f"Falló: {result.result}"))
        else:
            self.stdout.write(self.style.SUCCESS("Task ejecutada correctamente."))