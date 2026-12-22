from django.contrib import admin

from .models import MovimentacaoEstoque, SaldoEstoque


@admin.register(SaldoEstoque)
class SaldoEstoqueAdmin(admin.ModelAdmin):
    list_display = ['produto', 'empresa', 'quantidade_atual', 'custo_medio', 'atualizado_em']
    list_filter = ['empresa', 'ativo']
    search_fields = ['produto__codigo', 'produto__nome']
    readonly_fields = [
        'id',
        'empresa',
        'produto',
        'quantidade_atual',
        'custo_medio',
        'criado_por',
        'atualizado_por',
        'criado_em',
        'atualizado_em',
        'ativo',
    ]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(MovimentacaoEstoque)
class MovimentacaoEstoqueAdmin(admin.ModelAdmin):
    list_display = [
        'criado_em',
        'tipo',
        'produto',
        'quantidade',
        'custo_unitario',
        'empresa',
        'criado_por',
    ]
    list_filter = ['tipo', 'empresa', 'criado_em']
    search_fields = ['produto__codigo', 'produto__nome', 'referencia', 'motivo']
    readonly_fields = [
        'id',
        'empresa',
        'produto',
        'tipo',
        'quantidade',
        'custo_unitario',
        'motivo',
        'referencia',
        'criado_por',
        'atualizado_por',
        'criado_em',
        'atualizado_em',
        'ativo',
    ]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
