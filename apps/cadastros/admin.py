from django.contrib import admin

from .models import Cliente, Fornecedor, Produto


@admin.register(Cliente)
class ClienteAdmin(admin.ModelAdmin):
    list_display = ['nome', 'tipo_pessoa', 'cpf_cnpj', 'empresa', 'cidade', 'estado', 'ativo']
    list_filter = ['ativo', 'tipo_pessoa', 'empresa', 'estado']
    search_fields = ['nome', 'nome_fantasia', 'cpf_cnpj', 'email']
    readonly_fields = ['id', 'criado_em', 'atualizado_em']


@admin.register(Fornecedor)
class FornecedorAdmin(admin.ModelAdmin):
    list_display = ['nome', 'tipo_pessoa', 'cpf_cnpj', 'empresa', 'cidade', 'estado', 'ativo']
    list_filter = ['ativo', 'tipo_pessoa', 'empresa', 'estado']
    search_fields = ['nome', 'nome_fantasia', 'cpf_cnpj', 'email']
    readonly_fields = ['id', 'criado_em', 'atualizado_em']


@admin.register(Produto)
class ProdutoAdmin(admin.ModelAdmin):
    list_display = [
        'codigo',
        'nome',
        'unidade_medida',
        'preco_venda',
        'preco_custo',
        'estoque_minimo',
        'empresa',
        'ativo',
    ]
    list_filter = ['ativo', 'unidade_medida', 'empresa']
    search_fields = ['codigo', 'nome', 'descricao']
    readonly_fields = ['id', 'criado_em', 'atualizado_em']
