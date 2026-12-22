from django.urls import path

from . import views

app_name = 'cadastros'

urlpatterns = [
    # Clientes
    path('clientes/', views.cliente_lista, name='cliente_lista'),
    path('clientes/novo/', views.cliente_criar_view, name='cliente_criar'),
    path('clientes/editar/<uuid:pk>/', views.cliente_editar_view, name='cliente_editar'),
    path('clientes/desativar/<uuid:pk>/', views.cliente_desativar_view, name='cliente_desativar'),
    path('clientes/importar/', views.cliente_importar_csv_view, name='cliente_importar'),
    # Fornecedores
    path('fornecedores/', views.fornecedor_lista, name='fornecedor_lista'),
    path('fornecedores/novo/', views.fornecedor_criar_view, name='fornecedor_criar'),
    path('fornecedores/editar/<uuid:pk>/', views.fornecedor_editar_view, name='fornecedor_editar'),
    path('fornecedores/desativar/<uuid:pk>/', views.fornecedor_desativar_view, name='fornecedor_desativar'),
    # Produtos
    path('produtos/', views.produto_lista, name='produto_lista'),
    path('produtos/novo/', views.produto_criar_view, name='produto_criar'),
    path('produtos/editar/<uuid:pk>/', views.produto_editar_view, name='produto_editar'),
    path('produtos/desativar/<uuid:pk>/', views.produto_desativar_view, name='produto_desativar'),
    path('produtos/importar/', views.produto_importar_csv_view, name='produto_importar'),
]
