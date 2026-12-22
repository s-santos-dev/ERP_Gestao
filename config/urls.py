# config/urls.py
from django.contrib import admin
from django.urls import path, include
from django.views.generic import RedirectView
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="usuarios:login", permanent=False)),
    path('admin/', admin.site.urls),
    path('', include('apps.usuarios.urls')),
    path('empresas/', include('apps.empresas.urls')),
    path('cadastros/', include('apps.cadastros.urls')),
    path('estoque/', include('apps.estoque.urls')),
    path('financeiro/', include('apps.financeiro.urls')),
    path('vendas/', include('apps.vendas.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
    
    # Debug Toolbar
    import debug_toolbar
    urlpatterns += [path('__debug__/', include(debug_toolbar.urls))]
