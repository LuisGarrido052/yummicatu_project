"""
Enrutamiento RESTful para la API de Yummi Catu (/api/).
"""

from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .views import ClienteViewSet, ProductoViewSet, SolicitudViewSet, SyncOfflineAPIView

router = DefaultRouter()
router.register(r'productos', ProductoViewSet, basename='api-productos')
router.register(r'clientes', ClienteViewSet, basename='api-clientes')
router.register(r'solicitudes', SolicitudViewSet, basename='api-solicitudes')

urlpatterns = [
    path('token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('sync/', SyncOfflineAPIView.as_view(), name='api_sync_offline'),
    path('', include(router.urls)),
]
