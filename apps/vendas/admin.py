from django.contrib import admin

from .models import ItemPedidoVenda, PedidoVenda


class ItemPedidoVendaInline(admin.TabularInline):
    model = ItemPedidoVenda
    extra = 0
    readonly_fields = [
        'empresa',
        'produto',
        'quantidade',
        'preco_unitario',
        'desconto',
        'subtotal',
        'criado_em',
    ]
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(PedidoVenda)
class PedidoVendaAdmin(admin.ModelAdmin):
    list_display = [
        'codigo',
        'empresa',
        'cliente',
        'status',
        'data_pedido',
        'desconto',
        'valor_total',
        'lancamento_receber',
    ]
    list_filter = ['status', 'empresa', 'data_pedido']
    search_fields = ['id', 'cliente__nome', 'cliente__cpf_cnpj', 'observacoes']
    readonly_fields = [
        'id',
        'valor_total',
        'lancamento_receber',
        'confirmado_em',
        'cancelado_em',
        'criado_por',
        'atualizado_por',
        'criado_em',
        'atualizado_em',
    ]
    inlines = [ItemPedidoVendaInline]


@admin.register(ItemPedidoVenda)
class ItemPedidoVendaAdmin(admin.ModelAdmin):
    list_display = [
        'pedido',
        'produto',
        'quantidade',
        'preco_unitario',
        'desconto',
        'subtotal',
        'empresa',
    ]
    list_filter = ['empresa']
    search_fields = ['pedido__id', 'produto__codigo', 'produto__nome']
    readonly_fields = [
        'id',
        'subtotal',
        'criado_por',
        'atualizado_por',
        'criado_em',
        'atualizado_em',
    ]
