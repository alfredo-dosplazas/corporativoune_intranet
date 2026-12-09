from unittest.mock import MagicMock, AsyncMock, patch

from django.contrib.auth.models import User, Permission
from django.test import AsyncClient, TestCase
from django.urls import reverse
from django.utils.timezone import now

from apps.regalos.models import Evento, Invitado, Regalo


class RegalosFlujoBaseMixin:
    """Helpers reutilizables para construir datos de prueba."""

    @classmethod
    def crear_usuario_con_permisos(cls, username, codenames):
        user = User.objects.create_user(username=username, password="password123")
        perms = Permission.objects.filter(codename__in=codenames)
        user.user_permissions.add(*perms)
        return user


class CanjeManualApiTests(RegalosFlujoBaseMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        # Ajusta 'sede' si es FK obligatoria en tu modelo Evento
        cls.evento = Evento.objects.create(nombre="Posada 2026", slug="posada-2026", fecha_evento=now(), activo=True)
        cls.invitado = Invitado.objects.create(
            evento=cls.evento,
            primer_nombre="Juan",
            primer_apellido="Perez",
            codigo_qr="INV-001",
        )
        cls.regalo = Regalo.objects.create(
            evento=cls.evento,
            numero=1,
            nombre="Pantalla 55",
            codigo_qr="REG-001",
            canjeado=False,
        )
        cls.regalo_extra = Regalo.objects.create(
            evento=cls.evento,
            numero=2,
            nombre="Cafetera",
            codigo_qr="REG-002",
            canjeado=False,
        )

    async def test_validar_invitado_y_canje_manual_exitoso(self):
        async_client = AsyncClient()
        # 1. Validar invitado
        url_validar = reverse("regalos:api_validar_invitado", args=[self.evento.slug])
        resp_val = await async_client.post(url_validar, {"invitado_qr": "INV-001"})
        self.assertEqual(resp_val.status_code, 200)
        self.assertEqual(resp_val.json()["status"], "success")
        # 2. Procesar canje mockeando Channels (sin Redis)
        mock_layer = MagicMock()
        mock_layer.group_send = AsyncMock()
        url_canje = reverse("regalos:api_procesar_canje", args=[self.evento.slug])
        with patch("apps.regalos.views.get_channel_layer", return_value=mock_layer):
            resp_canje = await async_client.post(
                url_canje,
                {"invitado_qr": "INV-001", "regalo_qr": "REG-001"},
            )
        self.assertEqual(resp_canje.status_code, 200)
        self.assertEqual(resp_canje.json()["status"], "success")
        mock_layer.group_send.assert_awaited_once()
        # Verificar estado en BD
        await self.regalo.arefresh_from_db()
        await self.invitado.arefresh_from_db()
        self.assertTrue(self.regalo.canjeado)
        self.assertEqual(self.regalo.invitado_id, self.invitado.id)
        self.assertTrue(self.invitado.asistio)

    async def test_canje_manual_bloquea_duplicados(self):
        async_client = AsyncClient()
        url_canje = reverse("regalos:api_procesar_canje", args=[self.evento.slug])
        with patch("apps.regalos.views.get_channel_layer", return_value=None):
            # Primer canje exitoso
            r1 = await async_client.post(url_canje, {"invitado_qr": "INV-001", "regalo_qr": "REG-001"})
            self.assertEqual(r1.status_code, 200)
            # Segundo intento del mismo invitado debe fallar con 400
            r2 = await async_client.post(url_canje, {"invitado_qr": "INV-001", "regalo_qr": "REG-002"})
            self.assertEqual(r2.status_code, 400)
            self.assertEqual(r2.json()["status"], "error")
