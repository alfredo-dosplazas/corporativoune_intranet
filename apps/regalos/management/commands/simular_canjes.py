import asyncio
import random
from asgiref.sync import sync_to_async
from channels.layers import get_channel_layer
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.regalos.models import Evento, Invitado, Regalo


def _construir_payload_pantalla(evento, regalo_lock, invitado_lock):
    regalos_entregados = list(
        Regalo.objects.filter(evento=evento, canjeado=True)
        .select_related("invitado")
        .order_by("-fecha_canje")[:6]
    )

    historial = [
        {
            "id": r.id,
            "ganador": r.ganador_nombre or "Sin Nombre",
            "premio": r.nombre,
            "numero": f"{r.numero:03d}",
            "destacado": r.destacado,
            "imagen_url": r.imagen.url if r.imagen else None,
            "invitado_foto_url": (
                r.invitado.foto.url
                if r.invitado and getattr(r.invitado, "foto", None)
                else None
            ),
        }
        for r in regalos_entregados
    ]

    ultimo_ganador = {
        "id": regalo_lock.id,
        "ganador": regalo_lock.ganador_nombre,
        "premio": regalo_lock.nombre,
        "numero": f"{regalo_lock.numero:03d}",
        "imagen_url": regalo_lock.imagen.url if regalo_lock.imagen else None,
        "destacado": regalo_lock.destacado,
        "invitado_foto_url": (
            invitado_lock.foto.url if getattr(invitado_lock, "foto", None) else None
        ),
    }

    return ultimo_ganador, historial


def _procesar_un_canje_sync(evento):
    with transaction.atomic():
        ganadores_ids = Regalo.objects.filter(
            evento=evento, canjeado=True, invitado__isnull=False
        ).values_list("invitado_id", flat=True)

        invitados_disponibles = list(
            Invitado.objects.filter(evento=evento).exclude(id__in=ganadores_ids)
        )
        regalos_disponibles = list(
            Regalo.objects.filter(evento=evento, canjeado=False)
        )

        if not invitados_disponibles or not regalos_disponibles:
            return None

        invitado_elegido = random.choice(invitados_disponibles)
        regalo_elegido = random.choice(regalos_disponibles)

        regalo_lock = (
            Regalo.objects.select_for_update()
            .filter(pk=regalo_elegido.pk, evento=evento, canjeado=False)
            .first()
        )
        invitado_lock = (
            Invitado.objects.select_for_update()
            .filter(pk=invitado_elegido.pk, evento=evento)
            .first()
        )

        if not regalo_lock or not invitado_lock:
            return False

        ahora = timezone.now()
        regalo_lock.invitado = invitado_lock
        regalo_lock.ganador_nombre = invitado_lock.nombre_completo
        regalo_lock.canjeado = True
        regalo_lock.fecha_canje = ahora
        regalo_lock.save()

        invitado_lock.asistio = True
        invitado_lock.save(update_fields=["asistio"])

        ultimo_ganador, historial = _construir_payload_pantalla(
            evento, regalo_lock, invitado_lock
        )

        return {
            "numero_str": f"{regalo_lock.numero:03d}",
            "premio": regalo_lock.nombre,
            "ganador": invitado_lock.nombre_completo,
            "ultimo_ganador": ultimo_ganador,
            "historial": historial,
        }


class Command(BaseCommand):
    help = "Simula canjes aleatorios de regalos para invitados de un evento y notifica por WebSocket."

    def add_arguments(self, parser):
        parser.add_argument("evento_slug", type=str, help="Slug del evento")
        parser.add_argument(
            "--cantidad",
            type=int,
            default=10,
            help="Número máximo de canjes a simular (por defecto: 10)",
        )
        parser.add_argument(
            "--delay",
            type=float,
            default=8,
            help="Segundos de pausa entre cada simulación (por defecto: 8)",
        )
        parser.add_argument(
            "--no-ws",
            action="store_true",
            help="No enviar notificación por WebSocket (solo prueba de BD)",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Limpia canjes previos del evento antes de simular",
        )

    async def _ejecutar_simulacion(self, evento, cantidad, delay, enviar_ws):
        channel_layer = get_channel_layer() if enviar_ws else None
        grupo = f"pantalla_evento_{evento.slug}"
        realizados = 0

        for i in range(cantidad):
            resultado = await sync_to_async(_procesar_un_canje_sync)(evento)

            if resultado is None:
                self.stdout.write(
                    self.style.WARNING(
                        "Se agotaron los invitados sin premio o los regalos disponibles."
                    )
                )
                break

            if resultado is False:
                continue

            if channel_layer:
                try:
                    await channel_layer.group_send(
                        grupo,
                        {
                            "type": "notificar_nuevo_ganador",
                            "ultimo_ganador": resultado["ultimo_ganador"],
                            "historial": resultado["historial"],
                        },
                    )
                except Exception as exc:
                    self.stderr.write(
                        self.style.ERROR(f"Error enviando WS en iteración {i + 1}: {exc}")
                    )

            realizados += 1
            self.stdout.write(
                self.style.SUCCESS(
                    f"[{realizados}/{cantidad}] #{resultado['numero_str']} "
                    f"{resultado['premio']} -> {resultado['ganador']}"
                )
            )

            if delay > 0 and i < cantidad - 1:
                await asyncio.sleep(delay)

        return realizados

    def handle(self, *args, **options):
        slug = options["evento_slug"]
        cantidad = max(1, options["cantidad"])
        delay = max(0.0, options["delay"])
        enviar_ws = not options["no_ws"]
        reset = options["reset"]

        try:
            evento = Evento.objects.get(slug=slug)
        except Evento.DoesNotExist as exc:
            raise CommandError(f"No existe un evento con slug '{slug}'.") from exc

        if reset:
            Regalo.objects.filter(evento=evento).update(
                canjeado=False,
                invitado=None,
                ganador_nombre=None,
                fecha_canje=None,
            )
            self.stdout.write(self.style.WARNING(f"Canjes reseteados para '{evento.slug}'."))

        realizados = asyncio.run(
            self._ejecutar_simulacion(evento, cantidad, delay, enviar_ws)
        )

        self.stdout.write(
            self.style.SUCCESS(f"Simulación finalizada: {realizados} canje(s) procesado(s).")
        )