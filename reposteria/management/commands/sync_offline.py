"""
Comando de gestión para sincronizar un archivo JSON offline desde consola.
Uso: python manage.py sync_offline data/datos_offline_ejemplo.json
"""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import ValidationError

from reposteria.api.sync_service import ejecutar_sincronizacion_offline


class Command(BaseCommand):
    help = 'Carga e inserta masivamente registros desde un archivo JSON offline.'

    def add_arguments(self, parser):
        parser.add_argument('ruta_json', type=str, help='Ruta al archivo .json generado offline')

    def handle(self, *args, **options):
        ruta = Path(options['ruta_json'])
        if not ruta.exists() or not ruta.is_file():
            raise CommandError(f'No se encontró el archivo: {ruta}')

        try:
            with open(ruta, mode='r', encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CommandError(f'Error leyendo archivo JSON: {exc}')

        try:
            resumen = ejecutar_sincronizacion_offline(data)
        except ValidationError as exc:
            raise CommandError(f'Datos inválidos en JSON offline: {exc.detail}')

        self.stdout.write(self.style.SUCCESS(json.dumps(resumen, ensure_ascii=False, indent=2)))
