from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.cadastros.selectors import cliente_listar, produto_listar
from apps.cadastros.views import requer_modulo

from .forms import (
    CancelarPedidoForm,
    ConfirmarPedidoForm,
    ItemPedidoVendaForm,
    PedidoVendaForm,
)
from .models import PedidoVenda
from .selectors import pedido_listar, pedido_obter_por_id
from .services import (
    item_adicionar,
    item_remover,
    pedido_cancelar,
    pedido_confirmar,
    pedido_criar,
)


def _mensagem_erro(exc: ValidationError) -> str:
    if hasattr(exc, 'messages') and exc.messages:
        return '; '.join(exc.messages)
    return str(exc)


@requer_modulo('modulo_vendas', 'pode_vender')
def pedido_lista(request):
    empresa = request.user.empresa
    status = request.GET.get('status', '').strip()
    cliente_id = request.GET.get('cliente', '').strip() or None
    pedidos = pedido_listar(empresa, status=status, cliente_id=cliente_id)
    clientes = cliente_listar(empresa)
    return render(
        request,
        'vendas/pedidos_lista.html',
        {
            'pedidos': pedidos,
            'clientes': clientes,
            'status_choices': PedidoVenda.STATUS_CHOICES,
            'status_selecionado': status,
            'cliente_selecionado': cliente_id or '',
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_vendas', 'pode_vender')
def pedido_criar_view(request):
    empresa = request.user.empresa
    if request.method == 'POST':
        form = PedidoVendaForm(request.POST, empresa=empresa)
        if form.is_valid():
            try:
                pedido = pedido_criar(
                    empresa=empresa,
                    usuario=request.user,
                    **form.cleaned_data,
                )
                messages.success(request, f'Pedido {pedido.codigo} criado em rascunho.')
                return redirect('vendas:pedido_detalhe', pk=pedido.pk)
            except ValidationError as exc:
                messages.error(request, _mensagem_erro(exc))
    else:
        form = PedidoVendaForm(empresa=empresa)
    return render(
        request,
        'vendas/pedido_form.html',
        {'form': form, 'empresa': empresa},
    )


@requer_modulo('modulo_vendas', 'pode_vender')
def pedido_detalhe(request, pk):
    empresa = request.user.empresa
    pedido = pedido_obter_por_id(empresa, pk)
    if pedido is None:
        raise Http404('Pedido de venda não encontrado.')
    item_form = (
        ItemPedidoVendaForm(empresa=empresa)
        if pedido.status == PedidoVenda.STATUS_RASCUNHO
        else None
    )
    produto_precos = {
        str(p.id): str(p.preco_venda) for p in produto_listar(empresa)
    }
    return render(
        request,
        'vendas/pedido_detalhe.html',
        {
            'pedido': pedido,
            'itens': pedido.itens.filter(ativo=True).select_related('produto'),
            'item_form': item_form,
            'produto_precos': produto_precos,
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_vendas', 'pode_vender')
@require_POST
def item_adicionar_view(request, pk):
    empresa = request.user.empresa
    pedido = pedido_obter_por_id(empresa, pk)
    if pedido is None:
        raise Http404('Pedido de venda não encontrado.')

    form = ItemPedidoVendaForm(request.POST, empresa=empresa)
    if form.is_valid():
        try:
            item_adicionar(
                empresa=empresa,
                pedido_id=pedido.pk,
                usuario=request.user,
                **form.cleaned_data,
            )
            messages.success(request, 'Item adicionado ao pedido.')
        except ValidationError as exc:
            messages.error(request, _mensagem_erro(exc))
    else:
        for field, errors in form.errors.items():
            for erro in errors:
                messages.error(request, f'{field}: {erro}')
    return redirect('vendas:pedido_detalhe', pk=pedido.pk)


@requer_modulo('modulo_vendas', 'pode_vender')
@require_POST
def item_remover_view(request, pk, item_id):
    empresa = request.user.empresa
    pedido = pedido_obter_por_id(empresa, pk)
    if pedido is None:
        raise Http404('Pedido de venda não encontrado.')
    try:
        item_remover(
            empresa=empresa,
            pedido_id=pedido.pk,
            item_id=item_id,
            usuario=request.user,
        )
        messages.success(request, 'Item removido do pedido.')
    except ValidationError as exc:
        messages.error(request, _mensagem_erro(exc))
    return redirect('vendas:pedido_detalhe', pk=pedido.pk)


@requer_modulo('modulo_vendas', 'pode_vender')
def pedido_confirmar_view(request, pk):
    empresa = request.user.empresa
    pedido = pedido_obter_por_id(empresa, pk)
    if pedido is None:
        raise Http404('Pedido de venda não encontrado.')

    if request.method == 'POST':
        form = ConfirmarPedidoForm(request.POST, empresa=empresa)
        if form.is_valid():
            try:
                pedido_confirmar(
                    empresa=empresa,
                    pedido_id=pedido.pk,
                    usuario=request.user,
                    **form.cleaned_data,
                )
                messages.success(
                    request,
                    f'Pedido {pedido.codigo} confirmado! Estoque baixado e conta a receber gerada.',
                )
                return redirect('vendas:pedido_detalhe', pk=pedido.pk)
            except ValidationError as exc:
                messages.error(request, _mensagem_erro(exc))
    else:
        form = ConfirmarPedidoForm(empresa=empresa)

    return render(
        request,
        'vendas/confirmar_pedido.html',
        {'pedido': pedido, 'form': form, 'empresa': empresa},
    )


@requer_modulo('modulo_vendas', 'pode_vender')
def pedido_cancelar_view(request, pk):
    empresa = request.user.empresa
    pedido = pedido_obter_por_id(empresa, pk)
    if pedido is None:
        raise Http404('Pedido de venda não encontrado.')

    if request.method == 'POST':
        form = CancelarPedidoForm(request.POST)
        if form.is_valid():
            try:
                pedido_cancelar(
                    empresa=empresa,
                    pedido_id=pedido.pk,
                    motivo=form.cleaned_data['motivo'],
                    usuario=request.user,
                )
                messages.success(request, f'Pedido {pedido.codigo} cancelado.')
                return redirect('vendas:pedido_detalhe', pk=pedido.pk)
            except ValidationError as exc:
                messages.error(request, _mensagem_erro(exc))
    else:
        form = CancelarPedidoForm()

    return render(
        request,
        'vendas/cancelar_pedido.html',
        {'pedido': pedido, 'form': form, 'empresa': empresa},
    )
