from django.urls import path

from . import views

app_name = 'vendas'

urlpatterns = [
    path('', views.pedido_lista, name='pedido_lista'),
    path('novo/', views.pedido_criar_view, name='pedido_criar'),
    path('<uuid:pk>/', views.pedido_detalhe, name='pedido_detalhe'),
    path('<uuid:pk>/itens/adicionar/', views.item_adicionar_view, name='item_adicionar'),
    path('<uuid:pk>/itens/<uuid:item_id>/remover/', views.item_remover_view, name='item_remover'),
    path('<uuid:pk>/confirmar/', views.pedido_confirmar_view, name='pedido_confirmar'),
    path('<uuid:pk>/cancelar/', views.pedido_cancelar_view, name='pedido_cancelar'),
]
