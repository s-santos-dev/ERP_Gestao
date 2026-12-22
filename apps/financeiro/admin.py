from django.contrib import admin

from .models import BaixaFinanceira, CategoriaFinanceira, Lancamento


class BaixaFinanceiraInline(admin.TabularInline):
    model = BaixaFinanceira
    extra = 0
    readonly_fields = ['id', 'criado_em', 'atualizado_em']


@admin.register(CategoriaFinanceira)
class CategoriaFinanceiraAdmin(admin.ModelAdmin):
    list_display = ['nome', 'tipo', 'empresa', 'ativo']
    list_filter = ['ativo', 'tipo', 'empresa']
    search_fields = ['nome', 'descricao']
    readonly_fields = ['id', 'criado_em', 'atualizado_em']


@admin.register(Lancamento)
class LancamentoAdmin(admin.ModelAdmin):
    list_display = [
        'descricao',
        'tipo',
        'categoria',
        'valor',
        'valor_baixado',
        'data_vencimento',
        'status',
        'empresa',
        'ativo',
    ]
    list_filter = ['ativo', 'tipo', 'status', 'empresa']
    search_fields = ['descricao', 'documento', 'observacoes']
    readonly_fields = ['id', 'criado_em', 'atualizado_em']
    inlines = [BaixaFinanceiraInline]


@admin.register(BaixaFinanceira)
class BaixaFinanceiraAdmin(admin.ModelAdmin):
    list_display = [
        'lancamento',
        'valor',
        'data_baixa',
        'forma_pagamento',
        'empresa',
        'ativo',
    ]
    list_filter = ['ativo', 'forma_pagamento', 'empresa']
    search_fields = ['lancamento__descricao', 'observacoes']
    readonly_fields = ['id', 'criado_em', 'atualizado_em']
