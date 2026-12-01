"""
Servicio optimizado de sincronización offline (Evaluación 4 - Criterios 3.1.3 y 3.1.4).
Permite procesar cargas masivas desde un archivo JSON o payload JSON, validando
estrictamente cada registro y evitando consultas N+1 mediante precarga en memoria
y operaciones bulk_create / bulk_update dentro de una transacción atómica.
"""

from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import ValidationError

from reposteria.models import Cliente, Producto, Solicitud

from .serializers import (
    SyncClienteItemSerializer,
    SyncProductoItemSerializer,
    SyncSolicitudItemSerializer,
)

MAX_RECORDS_DEFAULT = 1000


def normalizar_payload_offline(data):
    """
    Acepta tanto un objeto estructurado:
      {"productos": [...], "clientes": [...], "solicitudes": [...]}
    como una lista plana de registros (auto-detectando la entidad por sus claves).
    """
    if isinstance(data, list):
        if not data:
            raise ValidationError({'detail': 'El archivo JSON no contiene registros para sincronizar.'})
        primero = data[0]
        if not isinstance(primero, dict):
            raise ValidationError({'detail': 'Cada elemento de la lista JSON debe ser un objeto.'})

        if 'detalle' in primero and 'run_cliente' in primero:
            return {'productos': [], 'clientes': [], 'solicitudes': data}
        if 'run_cliente' in primero and 'nombre_cliente' in primero:
            return {'productos': [], 'clientes': data, 'solicitudes': []}
        if 'nombre' in primero and 'categoria' in primero:
            return {'productos': data, 'clientes': [], 'solicitudes': []}
        raise ValidationError({
            'detail': (
                'No se pudo inferir el tipo de entidad de la lista JSON. '
                'Usa un objeto con claves "productos", "clientes" y/o "solicitudes".'
            )
        })

    if not isinstance(data, dict):
        raise ValidationError({'detail': 'El JSON debe ser un objeto o una lista de registros.'})

    claves_validas = {'productos', 'clientes', 'solicitudes'}
    if not any(k in data for k in claves_validas):
        raise ValidationError({
            'detail': 'El JSON debe incluir al menos una clave: "productos", "clientes" o "solicitudes".'
        })

    resultado = {}
    for clave in claves_validas:
        valor = data.get(clave, [])
        if valor is None:
            valor = []
        if not isinstance(valor, list):
            raise ValidationError({clave: f'El campo "{clave}" debe ser una lista de objetos.'})
        resultado[clave] = valor

    return resultado


def _validar_lote(items, serializer_cls, nombre_entidad):
    validados = []
    errores = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            errores.append({'indice': idx, 'errores': 'El registro debe ser un objeto JSON.'})
            continue
        ser = serializer_cls(data=item)
        if ser.is_valid():
            validados.append(ser.validated_data)
        else:
            errores.append({'indice': idx, 'errores': ser.errors})
    return validados, errores


def ejecutar_sincronizacion_offline(data):
    """
    Valida e inserta/actualiza masivamente los registros del JSON offline.
    Retorna un diccionario con el resumen de operaciones realizadas.
    """
    payload = normalizar_payload_offline(data)

    total_registros = (
        len(payload['productos'])
        + len(payload['clientes'])
        + len(payload['solicitudes'])
    )
    if total_registros == 0:
        raise ValidationError({'detail': 'El JSON no contiene registros para sincronizar.'})

    max_registros = getattr(settings, 'SYNC_OFFLINE_MAX_RECORDS', MAX_RECORDS_DEFAULT)
    if total_registros > max_registros:
        raise ValidationError({
            'detail': f'El lote supera el límite permitido de {max_registros} registros ({total_registros} recibidos).'
        })

    # 1. Validación previa completa (si hay datos corruptos no se inserta nada)
    prods_val, err_prods = _validar_lote(payload['productos'], SyncProductoItemSerializer, 'productos')
    clis_val, err_clis = _validar_lote(payload['clientes'], SyncClienteItemSerializer, 'clientes')
    sols_val, err_sols = _validar_lote(payload['solicitudes'], SyncSolicitudItemSerializer, 'solicitudes')

    errores_validacion = {}
    if err_prods:
        errores_validacion['productos'] = err_prods
    if err_clis:
        errores_validacion['clientes'] = err_clis
    if err_sols:
        errores_validacion['solicitudes'] = err_sols

    if errores_validacion:
        raise ValidationError({
            'detail': 'Se encontraron registros inválidos o corruptos. No se realizaron inserciones.',
            'errores': errores_validacion,
        })

    # 2. Inserción/actualización masiva optimizada dentro de transacción atómica
    with transaction.atomic():
        resumen_prods = _sincronizar_productos(prods_val)
        resumen_clis = _sincronizar_clientes(clis_val)
        resumen_sols = _sincronizar_solicitudes(sols_val)

    return {
        'mensaje': 'Sincronización offline completada exitosamente.',
        'total_procesados': total_registros,
        'productos': resumen_prods,
        'clientes': resumen_clis,
        'solicitudes': resumen_sols,
    }


def _sincronizar_productos(items):
    if not items:
        return {'creados': 0, 'actualizados': 0}

    ids_con_id = [item['id'] for item in items if 'id' in item]
    existentes = Producto.objects.in_bulk(ids_con_id) if ids_con_id else {}

    por_crear = []
    por_actualizar = []

    for item in items:
        prod_id = item.get('id')
        if prod_id and prod_id in existentes:
            obj = existentes[prod_id]
            obj.nombre = item['nombre']
            obj.categoria = item['categoria']
            obj.descripcion = item['descripcion']
            obj.foto = item['foto']
            obj.precio = item['precio']
            obj.destacado = item['destacado']
            por_actualizar.append(obj)
        else:
            kwargs = {
                'nombre': item['nombre'],
                'categoria': item['categoria'],
                'descripcion': item['descripcion'],
                'foto': item['foto'],
                'precio': item['precio'],
                'destacado': item['destacado'],
            }
            if prod_id:
                kwargs['id'] = prod_id
            por_crear.append(Producto(**kwargs))

    if por_crear:
        Producto.objects.bulk_create(por_crear)
    if por_actualizar:
        Producto.objects.bulk_update(
            por_actualizar,
            ['nombre', 'categoria', 'descripcion', 'foto', 'precio', 'destacado'],
        )

    return {'creados': len(por_crear), 'actualizados': len(por_actualizar)}


def _sincronizar_clientes(items):
    if not items:
        return {'creados': 0, 'actualizados': 0}

    # Deduplicar por RUN dentro del mismo lote (prevalece el último registro)
    por_run = {item['run_cliente']: item for item in items}
    runs = list(por_run.keys())
    existentes = Cliente.objects.in_bulk(runs)

    por_crear = []
    por_actualizar = []

    for run, item in por_run.items():
        if run in existentes:
            obj = existentes[run]
            obj.nombre_cliente = item['nombre_cliente']
            obj.apellido = item['apellido']
            obj.correo = item['correo']
            obj.telefono = item['telefono']
            por_actualizar.append(obj)
        else:
            por_crear.append(
                Cliente(
                    run_cliente=run,
                    nombre_cliente=item['nombre_cliente'],
                    apellido=item['apellido'],
                    correo=item['correo'],
                    telefono=item['telefono'],
                )
            )

    if por_crear:
        Cliente.objects.bulk_create(por_crear)
    if por_actualizar:
        Cliente.objects.bulk_update(
            por_actualizar,
            ['nombre_cliente', 'apellido', 'correo', 'telefono'],
        )

    return {'creados': len(por_crear), 'actualizados': len(por_actualizar)}


def _sincronizar_solicitudes(items):
    if not items:
        return {'creados': 0}

    runs_necesarios = {item['run_cliente'] for item in items}
    prods_necesarios = {item['id_producto'] for item in items}

    # Precarga en memoria para evitar consultas N+1
    clientes_map = Cliente.objects.in_bulk(runs_necesarios)
    productos_map = Producto.objects.in_bulk(prods_necesarios)

    errores_fk = []
    por_crear = []

    for idx, item in enumerate(items):
        cliente = clientes_map.get(item['run_cliente'])
        producto = productos_map.get(item['id_producto'])
        errores_item = {}
        if not cliente:
            errores_item['run_cliente'] = f"No existe el cliente con RUN {item['run_cliente']}."
        if not producto:
            errores_item['id_producto'] = f"No existe el producto con ID {item['id_producto']}."
        if errores_item:
            errores_fk.append({'indice': idx, 'errores': errores_item})
            continue

        # bulk_create no invoca Model.save(), por lo que congelamos precio_unitario aquí
        precio_unitario = item['precio_unitario'] if item['precio_unitario'] is not None else producto.precio
        por_crear.append(
            Solicitud(
                run_cliente=cliente,
                id_producto=producto,
                detalle=item['detalle'],
                cantidad=item['cantidad'],
                estado=item['estado'],
                fecha_entrega=item['fecha_entrega'],
                precio_unitario=precio_unitario,
            )
        )

    if errores_fk:
        raise ValidationError({
            'detail': 'Referencias inexistentes en solicitudes. No se realizaron inserciones.',
            'errores': {'solicitudes': errores_fk},
        })

    Solicitud.objects.bulk_create(por_crear)
    return {'creados': len(por_crear)}
