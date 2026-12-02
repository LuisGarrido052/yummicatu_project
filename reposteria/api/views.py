"""
Vistas de la API RESTful de Yummi Catu (Evaluación 4 - Criterios 3.1.2, 3.1.3 y 3.1.4).
- ModelViewSet CRUD completo para Producto, Cliente y Solicitud.
- SyncOfflineAPIView (/api/sync/) para carga masiva desde archivo JSON offline.
Todos los endpoints están protegidos con JWTAuthentication e IsAuthenticated.
"""

import json

from django.conf import settings
from django.db import DatabaseError
from django.db.models import ProtectedError
from rest_framework import status, viewsets
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from reposteria.models import Cliente, Producto, Solicitud
from reposteria.resilience import database_available, queue_encargo_fallback

from .serializers import ClienteSerializer, ProductoSerializer, SolicitudSerializer
from .sync_service import ejecutar_sincronizacion_offline


class ProductoViewSet(viewsets.ModelViewSet):
    """CRUD RESTful para Productos de Yummi Catu."""

    queryset = Producto.objects.all().order_by('id')
    serializer_class = ProductoSerializer
    permission_classes = [IsAuthenticated]

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
        except ProtectedError:
            return Response(
                {
                    'detail': (
                        f'No se puede eliminar "{instance.nombre}" porque tiene '
                        'solicitudes de encargo asociadas.'
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ClienteViewSet(viewsets.ModelViewSet):
    """CRUD RESTful para Clientes de Yummi Catu."""

    queryset = Cliente.objects.all().order_by('nombre_cliente', 'apellido')
    serializer_class = ClienteSerializer
    permission_classes = [IsAuthenticated]


class SolicitudViewSet(viewsets.ModelViewSet):
    """CRUD RESTful para Solicitudes de Encargo."""

    queryset = Solicitud.objects.select_related('run_cliente', 'id_producto').order_by('-fecha')
    serializer_class = SolicitudSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if not database_available():
            cliente = serializer.validated_data['run_cliente']
            producto = serializer.validated_data['id_producto']
            operacion, creada = queue_encargo_fallback(
                run=cliente.run_cliente,
                nombre=cliente.nombre_cliente,
                apellido=cliente.apellido,
                correo=cliente.correo,
                telefono=cliente.telefono,
                producto_id=producto.pk,
                detalle=serializer.validated_data['detalle'],
                cantidad=serializer.validated_data['cantidad'],
            )
            return Response({
                'detail': 'Pedido recibido temporalmente y pendiente de sincronización.',
                'contingency_key': str(operacion.pk),
                'creada': creada,
            }, status=status.HTTP_201_CREATED)

        try:
            self.perform_create(serializer)
            headers = self.get_success_headers(serializer.data)
            return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)
        except DatabaseError:
            cliente = serializer.validated_data['run_cliente']
            producto = serializer.validated_data['id_producto']
            operacion, creada = queue_encargo_fallback(
                run=cliente.run_cliente,
                nombre=cliente.nombre_cliente,
                apellido=cliente.apellido,
                correo=cliente.correo,
                telefono=cliente.telefono,
                producto_id=producto.pk,
                detalle=serializer.validated_data['detalle'],
                cantidad=serializer.validated_data['cantidad'],
            )
            return Response({
                'detail': 'Pedido recibido temporalmente y pendiente de sincronización.',
                'contingency_key': str(operacion.pk),
                'creada': creada,
            }, status=status.HTTP_201_CREATED)


class SyncOfflineAPIView(APIView):
    """
    Endpoint de Sincronización Offline (/api/sync/).
    Recibe un archivo .json (campo 'archivo' o 'file' en multipart/form-data)
    o un cuerpo JSON directo (application/json), valida su estructura y
    ejecuta la inserción masiva atómica en la base de datos.
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, *args, **kwargs):
        archivo = request.FILES.get('archivo') or request.FILES.get('file')

        if archivo is not None:
            max_bytes = getattr(settings, 'SYNC_OFFLINE_MAX_BYTES', 5 * 1024 * 1024)
            if archivo.size > max_bytes:
                return Response(
                    {'detail': f'El archivo excede el tamaño máximo permitido ({max_bytes} bytes).'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            nombre = (archivo.name or '').lower()
            if nombre and not nombre.endswith('.json'):
                return Response(
                    {'detail': 'El archivo debe tener extensión .json.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                contenido = archivo.read().decode('utf-8')
                data = json.loads(contenido)
            except UnicodeDecodeError:
                return Response(
                    {'detail': 'El archivo debe estar codificado en UTF-8 válido.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            except json.JSONDecodeError as exc:
                return Response(
                    {'detail': f'El archivo no contiene un JSON válido: {exc.msg}.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            data = request.data

        resultado = ejecutar_sincronizacion_offline(data)
        return Response(resultado, status=status.HTTP_201_CREATED)
