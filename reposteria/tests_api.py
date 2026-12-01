"""
Pruebas automatizadas para la API RESTful, JWT y Sincronización Offline (Evaluación 4).
Ejecutar con:
    python manage.py test reposteria --settings=yummicatu_project.settings_test
"""

import json
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from .models import Cliente, Producto, Solicitud

User = get_user_model()


class APIRestfulYOfflineTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='api_tester',
            password='PasswordSegura123!',
            email='tester@yummicatu.cl',
        )
        self.producto = Producto.objects.create(
            nombre='Frutillas Clásicas',
            categoria='Frutillas con crema',
            descripcion='Frutillas frescas con crema Chantilly.',
            precio=4500,
            destacado=True,
        )
        self.cliente = Cliente.objects.create(
            run_cliente='18234567-9',
            nombre_cliente='Javiera',
            apellido='Soto',
            correo='javiera@ejemplo.cl',
            telefono='+56912345678',
        )

    def _autenticar(self):
        resp = self.client.post(
            '/api/token/',
            {'username': 'api_tester', 'password': 'PasswordSegura123!'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('access', resp.data)
        self.assertIn('refresh', resp.data)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {resp.data['access']}")
        return resp.data

    # ------------------------------------------------------------------
    # Seguridad JWT (Criterio 3.1.2)
    # ------------------------------------------------------------------
    def test_endpoints_protegidos_sin_token_retornan_401(self):
        for ruta in ['/api/productos/', '/api/clientes/', '/api/solicitudes/', '/api/sync/']:
            resp = self.client.get(ruta) if ruta != '/api/sync/' else self.client.post(ruta, {}, format='json')
            self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED, f'Falló protección en {ruta}')

    def test_token_obtain_y_refresh(self):
        tokens = self._autenticar()
        resp_refresh = self.client.post(
            '/api/token/refresh/',
            {'refresh': tokens['refresh']},
            format='json',
        )
        self.assertEqual(resp_refresh.status_code, status.HTTP_200_OK)
        self.assertIn('access', resp_refresh.data)

    # ------------------------------------------------------------------
    # CRUD RESTful (Criterios 3.1.3 y 3.1.4)
    # ------------------------------------------------------------------
    def test_crud_producto_y_proteccion_integridad(self):
        self._autenticar()

        # CREATE
        resp_post = self.client.post(
            '/api/productos/',
            {
                'nombre': 'Pie de Limón',
                'categoria': 'Tartas',
                'descripcion': 'Merengue italiano y limón de Pica.',
                'precio': 14900,
                'destacado': False,
            },
            format='json',
        )
        self.assertEqual(resp_post.status_code, status.HTTP_201_CREATED)
        prod_id = resp_post.data['id']

        # READ (list + detail)
        resp_list = self.client.get('/api/productos/')
        self.assertEqual(resp_list.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(resp_list.data['count'], 2)

        resp_detail = self.client.get(f'/api/productos/{prod_id}/')
        self.assertEqual(resp_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_detail.data['nombre'], 'Pie de Limón')

        # UPDATE (PUT y PATCH)
        resp_put = self.client.put(
            f'/api/productos/{prod_id}/',
            {
                'nombre': 'Pie de Limón Premium',
                'categoria': 'Tartas',
                'descripcion': 'Merengue italiano flameado.',
                'precio': 15900,
                'destacado': True,
            },
            format='json',
        )
        self.assertEqual(resp_put.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_put.data['precio'], 15900)

        # DELETE sin pedidos -> 204
        resp_del = self.client.delete(f'/api/productos/{prod_id}/')
        self.assertEqual(resp_del.status_code, status.HTTP_204_NO_CONTENT)

        # DELETE con pedido asociado -> 409 Conflict (ProtectedError)
        Solicitud.objects.create(
            run_cliente=self.cliente,
            id_producto=self.producto,
            detalle='Con crema extra',
            cantidad=2,
        )
        resp_del_protegido = self.client.delete(f'/api/productos/{self.producto.id}/')
        self.assertEqual(resp_del_protegido.status_code, status.HTTP_409_CONFLICT)

    def test_crud_cliente_valida_run(self):
        self._autenticar()

        # RUN inválido -> 400
        resp_bad = self.client.post(
            '/api/clientes/',
            {
                'run_cliente': '12345678-0',
                'nombre_cliente': 'Pedro',
                'apellido': 'Pérez',
                'correo': 'pedro@ejemplo.cl',
                'telefono': '+56911112222',
            },
            format='json',
        )
        self.assertEqual(resp_bad.status_code, status.HTTP_400_BAD_REQUEST)

        # RUN válido con puntos (normalizado a 19111222-9)
        resp_ok = self.client.post(
            '/api/clientes/',
            {
                'run_cliente': '19.111.222-9',
                'nombre_cliente': 'Camila',
                'apellido': 'Rojas',
                'correo': 'camila@ejemplo.cl',
                'telefono': '+56987654321',
            },
            format='json',
        )
        self.assertEqual(resp_ok.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp_ok.data['run_cliente'], '19111222-9')

        # PATCH y DELETE
        resp_patch = self.client.patch(
            '/api/clientes/19111222-9/',
            {'telefono': '+56999998888'},
            format='json',
        )
        self.assertEqual(resp_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_patch.data['telefono'], '+56999998888')

        resp_del = self.client.delete('/api/clientes/19111222-9/')
        self.assertEqual(resp_del.status_code, status.HTTP_204_NO_CONTENT)

    def test_crud_solicitud(self):
        self._autenticar()

        resp_post = self.client.post(
            '/api/solicitudes/',
            {
                'run_cliente': self.cliente.run_cliente,
                'id_producto': self.producto.id,
                'detalle': 'Entrega sábado 12:00',
                'cantidad': 3,
            },
            format='json',
        )
        self.assertEqual(resp_post.status_code, status.HTTP_201_CREATED)
        sol_id = resp_post.data['id']
        self.assertEqual(resp_post.data['precio_unitario'], 4500)
        self.assertEqual(resp_post.data['total'], 13500)

        resp_patch = self.client.patch(
            f'/api/solicitudes/{sol_id}/',
            {'estado': Solicitud.ESTADO_CONFIRMADA},
            format='json',
        )
        self.assertEqual(resp_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_patch.data['estado'], Solicitud.ESTADO_CONFIRMADA)

        resp_del = self.client.delete(f'/api/solicitudes/{sol_id}/')
        self.assertEqual(resp_del.status_code, status.HTTP_204_NO_CONTENT)

    # ------------------------------------------------------------------
    # Sincronización Offline (/api/sync/ y comando) (Criterio 3.1.3)
    # ------------------------------------------------------------------
    def test_sync_offline_archivo_json_valido(self):
        self._autenticar()
        ruta_ejemplo = Path(settings.BASE_DIR) / 'data' / 'datos_offline_ejemplo.json'
        contenido = ruta_ejemplo.read_bytes()
        archivo = SimpleUploadedFile('datos_offline.json', contenido, content_type='application/json')

        resp = self.client.post('/api/sync/', {'archivo': archivo}, format='multipart')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['productos']['creados'], 2)
        self.assertEqual(resp.data['clientes']['creados'], 2)
        self.assertEqual(resp.data['solicitudes']['creados'], 2)

        self.assertTrue(Producto.objects.filter(id=101).exists())
        self.assertTrue(Cliente.objects.filter(run_cliente='19111222-9').exists())
        sol = Solicitud.objects.get(run_cliente_id='19111222-9', id_producto_id=101)
        self.assertEqual(sol.precio_unitario, 5900)
        self.assertEqual(sol.total, 17700)

    def test_sync_offline_rechaza_json_corrupto_y_datos_invalidos(self):
        self._autenticar()

        # 1. JSON sintácticamente corrupto
        archivo_corrupto = SimpleUploadedFile('roto.json', b'{no es json valido', content_type='application/json')
        resp_corrupto = self.client.post('/api/sync/', {'archivo': archivo_corrupto}, format='multipart')
        self.assertEqual(resp_corrupto.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. Extensión distinta a .json
        archivo_txt = SimpleUploadedFile('datos.txt', b'{}', content_type='text/plain')
        resp_txt = self.client.post('/api/sync/', {'archivo': archivo_txt}, format='multipart')
        self.assertEqual(resp_txt.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Lote mixto con un cliente válido y otro con RUN inválido -> no inserta nada
        payload_invalido = {
            'clientes': [
                {
                    'run_cliente': '15666777-3',
                    'nombre_cliente': 'Luis',
                    'apellido': 'Garrido',
                    'correo': 'luis@ejemplo.cl',
                    'telefono': '+56955554444',
                },
                {
                    'run_cliente': '11111111-0',
                    'nombre_cliente': 'Corrupto',
                    'apellido': 'Test',
                    'correo': 'no-es-correo',
                    'telefono': '123',
                },
            ]
        }
        resp_invalido = self.client.post('/api/sync/', payload_invalido, format='json')
        self.assertEqual(resp_invalido.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Cliente.objects.filter(run_cliente='15666777-3').exists())

    def test_sync_offline_lista_plana_y_comando_cli(self):
        self._autenticar()

        # Lista plana auto-detectada de solicitudes
        lista = [
            {
                'run_cliente': self.cliente.run_cliente,
                'id_producto': self.producto.id,
                'detalle': 'Desde lista plana offline',
                'cantidad': 2,
            }
        ]
        resp = self.client.post('/api/sync/', lista, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['solicitudes']['creados'], 1)

        # Comando CLI manage.py sync_offline
        out = StringIO()
        ruta_ejemplo = str(Path(settings.BASE_DIR) / 'data' / 'datos_offline_ejemplo.json')
        call_command('sync_offline', ruta_ejemplo, stdout=out)
        resumen = json.loads(out.getvalue())
        self.assertEqual(resumen['total_procesados'], 6)
