"""
Serializadores DRF para la API RESTful de Yummi Catu (Evaluación 4 - Criterio 3.1.3).
Exponen y validan los modelos Producto, Cliente y Solicitud en formato JSON,
además de validar los registros recibidos en la sincronización offline.
"""

import re

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from reposteria.models import Cliente, Producto, Solicitud
from reposteria.validators import normalizar_run, validar_run


class ProductoSerializer(serializers.ModelSerializer):
    url_imagen = serializers.ReadOnlyField()

    class Meta:
        model = Producto
        fields = [
            'id',
            'nombre',
            'categoria',
            'descripcion',
            'foto',
            'imagen_subida',
            'precio',
            'destacado',
            'url_imagen',
        ]
        read_only_fields = ['id', 'url_imagen']

    def validate_nombre(self, value):
        limpio = (value or '').strip()
        if not limpio:
            raise serializers.ValidationError('El nombre del producto no puede estar vacío.')
        return limpio

    def validate_categoria(self, value):
        limpio = (value or '').strip()
        if not limpio:
            raise serializers.ValidationError('La categoría no puede estar vacía.')
        return limpio

    def validate_precio(self, value):
        if value is None or value <= 0:
            raise serializers.ValidationError('El precio debe ser mayor a 0 CLP.')
        return value


class ClienteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Cliente
        fields = [
            'run_cliente',
            'nombre_cliente',
            'apellido',
            'correo',
            'telefono',
            'usuario',
        ]
        read_only_fields = ['usuario']

    def to_internal_value(self, data):
        if isinstance(data, dict) and 'run_cliente' in data:
            data = data.copy()
            data['run_cliente'] = normalizar_run(data.get('run_cliente'))
        return super().to_internal_value(data)

    def validate_run_cliente(self, value):
        try:
            return validar_run(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)

    def validate_nombre_cliente(self, value):
        limpio = (value or '').strip()
        if not limpio:
            raise serializers.ValidationError('El nombre del cliente es obligatorio.')
        return limpio

    def validate_apellido(self, value):
        limpio = (value or '').strip()
        if not limpio:
            raise serializers.ValidationError('El apellido del cliente es obligatorio.')
        return limpio

    def validate_telefono(self, value):
        limpio = (value or '').strip()
        digitos = re.sub(r'\D', '', limpio)
        if len(digitos) < 8:
            raise serializers.ValidationError('El teléfono debe contener al menos 8 dígitos.')
        return limpio


class SolicitudSerializer(serializers.ModelSerializer):
    total = serializers.ReadOnlyField()
    estado_display = serializers.CharField(source='get_estado_display', read_only=True)
    producto_nombre = serializers.CharField(source='id_producto.nombre', read_only=True)
    cliente_nombre = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Solicitud
        fields = [
            'id',
            'run_cliente',
            'cliente_nombre',
            'id_producto',
            'producto_nombre',
            'detalle',
            'fecha',
            'estado',
            'estado_display',
            'cantidad',
            'fecha_entrega',
            'precio_unitario',
            'total',
        ]
        read_only_fields = ['id', 'fecha', 'total', 'estado_display', 'producto_nombre', 'cliente_nombre']

    def get_cliente_nombre(self, obj):
        return f"{obj.run_cliente.nombre_cliente} {obj.run_cliente.apellido}"

    def validate_cantidad(self, value):
        if value is None or value < 1:
            raise serializers.ValidationError('La cantidad debe ser al menos 1.')
        return value

    def validate_detalle(self, value):
        limpio = (value or '').strip()
        if not limpio:
            raise serializers.ValidationError('El detalle del encargo es obligatorio.')
        return limpio


# ---------------------------------------------------------------------------
# Serializadores para Sincronización Offline (/api/sync/)
# ---------------------------------------------------------------------------

class SyncProductoItemSerializer(serializers.Serializer):
    id = serializers.IntegerField(required=False, min_value=1)
    nombre = serializers.CharField(max_length=100)
    categoria = serializers.CharField(max_length=100)
    descripcion = serializers.CharField()
    foto = serializers.CharField(
        max_length=255,
        required=False,
        default='img/productos/frutillas_tradicionales.jpg',
    )
    precio = serializers.IntegerField(min_value=1, default=4500)
    destacado = serializers.BooleanField(required=False, default=True)

    def validate_nombre(self, value):
        limpio = value.strip()
        if not limpio:
            raise serializers.ValidationError('El nombre del producto no puede estar vacío.')
        return limpio

    def validate_categoria(self, value):
        limpio = value.strip()
        if not limpio:
            raise serializers.ValidationError('La categoría no puede estar vacía.')
        return limpio


class SyncClienteItemSerializer(serializers.Serializer):
    run_cliente = serializers.CharField(max_length=12)
    nombre_cliente = serializers.CharField(max_length=100)
    apellido = serializers.CharField(max_length=100)
    correo = serializers.EmailField()
    telefono = serializers.CharField(max_length=12)

    def validate_run_cliente(self, value):
        try:
            return validar_run(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)

    def validate_telefono(self, value):
        limpio = value.strip()
        if len(re.sub(r'\D', '', limpio)) < 8:
            raise serializers.ValidationError('El teléfono debe contener al menos 8 dígitos.')
        return limpio


class SyncSolicitudItemSerializer(serializers.Serializer):
    run_cliente = serializers.CharField(max_length=12)
    id_producto = serializers.IntegerField(min_value=1)
    detalle = serializers.CharField()
    cantidad = serializers.IntegerField(min_value=1, default=1)
    estado = serializers.ChoiceField(
        choices=[c[0] for c in Solicitud.ESTADOS],
        required=False,
        default=Solicitud.ESTADO_PENDIENTE,
    )
    fecha_entrega = serializers.DateField(required=False, allow_null=True, default=None)
    precio_unitario = serializers.IntegerField(min_value=1, required=False, allow_null=True, default=None)

    def validate_run_cliente(self, value):
        try:
            return validar_run(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)

    def validate_detalle(self, value):
        limpio = value.strip()
        if not limpio:
            raise serializers.ValidationError('El detalle del encargo es obligatorio.')
        return limpio
