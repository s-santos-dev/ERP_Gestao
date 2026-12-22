from django.urls import path

from . import views

app_name = 'estoque'

urlpatterns = [
    path('', views.saldo_lista, name='saldo_lista'),
    path('movimentacoes/', views.movimentacao_lista, name='movimentacao_lista'),
    path('movimentacoes/nova/', views.movimentacao_criar_view, name='movimentacao_criar'),
]
