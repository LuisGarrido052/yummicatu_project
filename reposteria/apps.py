from django.apps import AppConfig


class ReposteriaConfig(AppConfig):
    name = 'reposteria'

    def ready(self):
        import os
        import sys
        import threading
        import time

        if 'test' in sys.argv:
            return

        comando = sys.argv[1] if len(sys.argv) > 1 else ''
        if comando not in ('runserver', 'shell', 'qcluster'):
            return

        if getattr(self, '_contingency_thread_started', False):
            return
        self._contingency_thread_started = True

        def comprobar_periodicamente():
            while True:
                try:
                    from .resilience import sincronizar_y_procesar
                    sincronizar_y_procesar()
                except Exception:
                    pass
                time.sleep(int(os.environ.get('YUMMI_SYNC_INTERVAL_SECONDS', '30')))

        hilo = threading.Thread(
            target=comprobar_periodicamente,
            name='yummi-mariadb-contingencia',
            daemon=True,
        )
        hilo.start()
