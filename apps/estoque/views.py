from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render

from apps.cadastros.selectors import produto_listar
from apps.cadastros.views import requer_modulo

from .forms import MovimentacaoEstoqueForm
from .models import MovimentacaoEstoque
from .selectors import movimentacao_listar, saldo_listar, saldo_resumo
from .services import movimentacao_registrar


def _mensagem_erro(exc: ValidationError) -> str:
    if hasattr(exc, 'messages') and exc.messages:
        return '; '.join(exc.messages)
    return str(exc)


@requer_modulo('modulo_estoque', 'pode_gerenciar_estoque')
def saldo_lista(request):
    empresa = request.user.empresa
    busca = request.GET.get('q', '').strip()
    saldos = saldo_listar(empresa, busca=busca)
    resumo = saldo_resumo(empresa)
    return render(
        request,
        'estoque/saldos_lista.html',
        {
            'saldos': saldos,
            'resumo': resumo,
            'busca': busca,
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_estoque', 'pode_gerenciar_estoque')
def movimentacao_lista(request):
    empresa = request.user.empresa
    produto_id = request.GET.get('produto', '').strip() or None
    tipo = request.GET.get('tipo', '').strip()
    produtos = produto_listar(empresa)
    movimentacoes = movimentacao_listar(empresa, produto_id=produto_id, tipo=tipo)
    return render(
        request,
        'estoque/movimentacoes_lista.html',
        {
            'movimentacoes': movimentacoes,
            'produtos': produtos,
            'tipos': MovimentacaoEstoque.TIPO_CHOICES,
            'produto_selecionado': produto_id or '',
            'tipo_selecionado': tipo,
            'empresa': empresa,
        },
    )


@requer_modulo('modulo_estoque', 'pode_gerenciar_estoque')
def movimentacao_criar_view(request):
    empresa = request.user.empresa
    if request.method == 'POST':
        form = MovimentacaoEstoqueForm(request.POST, empresa=empresa)
        if form.is_valid():
            try:
                mov = movimentacao_registrar(
                    empresa=empresa,
                    usuario=request.user,
                    **form.cleaned_data,
                )
                messages.success(
                    request,
                    f'Movimentação "{mov.get_tipo_display()}" registrada para {mov.produto}.',
                )
                return redirect('estoque:saldo_lista')
            except ValidationError as exc:
                messages.error(request, _mensagem_erro(exc))
    else:
        form = MovimentacaoEstoqueForm(empresa=empresa)
    return render(
        request,
        'estoque/movimentacao_form.html',
        {'form': form, 'empresa': empresa},
    )
