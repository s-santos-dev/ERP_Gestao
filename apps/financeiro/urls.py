from django.urls import path

from . import views

app_name = 'financeiro'

urlpatterns = [
    path('pagar/', views.pagar_lista, name='pagar_lista'),
    path('pagar/nova/', views.pagar_criar_view, name='pagar_criar'),
    path('receber/', views.receber_lista, name='receber_lista'),
    path('receber/nova/', views.receber_criar_view, name='receber_criar'),
    path('baixar/<uuid:pk>/', views.baixar_view, name='baixar'),
    path('cancelar/<uuid:pk>/', views.cancelar_view, name='cancelar'),
    path('categorias/', views.categoria_lista, name='categoria_lista'),
    path('categorias/nova/', views.categoria_criar_view, name='categoria_criar'),
    path('fluxo-caixa/', views.fluxo_caixa_view, name='fluxo_caixa'),
]
