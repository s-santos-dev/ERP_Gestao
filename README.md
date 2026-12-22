# ERP_Gestao

Sistema ERP (Enterprise Resource Planning) multi-tenant desenvolvido em Django, com arquitetura baseada em **Service Layer + Repository Pattern (Selectors)**. Cada empresa cadastrada funciona como um *tenant* isolado, com controle de usuários, permissões por módulo e auditoria de alterações.

## Funcionalidades

- **Autenticação de usuários** com modelo customizado (login via e-mail) e dashboard.
- **Gestão de empresas (tenants)**: cadastro, edição, listagem e desativação, com dados de razão social, CNPJ, endereço, contato e identidade visual (logo e cores).
- **Módulos configuráveis por empresa**: Vendas, Compras, Estoque e Financeiro (habilitáveis individualmente).
- **Permissões granulares por usuário**: vender, comprar, gerenciar estoque, ver financeiro, gerenciar usuários.
- **Auditoria**: middleware e app dedicados ao registro de ações realizadas no sistema.
- **Modelo base reutilizável** (`BaseModel`) com UUID como chave primária, timestamps, soft-delete (`ativo`) e vínculo obrigatório com empresa/usuário criador.

## Tecnologias utilizadas

| Categoria | Tecnologia |
|---|---|
| Linguagem | Python |
| Framework web | Django (>=4.2, <5.0) |
| Banco de dados | SQLite (desenvolvimento) / PostgreSQL (produção, via `psycopg2-binary`) |
| Templates | Django Templates + HTML |
| Estilização de formulários | django-crispy-forms + crispy-bootstrap5 (Bootstrap 5) |
| Configuração de ambiente | python-decouple (variáveis via `.env`) |
| Filtros | django-filter |
| Imagens | Pillow |
| Servidor WSGI (produção) | Gunicorn |
| Cache/filas (produção) | Redis |
| Monitoramento de erros (produção) | Sentry SDK |
| Ferramentas de desenvolvimento | django-debug-toolbar, django-extensions |
| Testes | pytest-django, coverage |
| Qualidade de código | black, isort, flake8 |

## Estrutura do projeto

```
ERP_Gestao/
├── apps/
│   ├── core/          # Modelos base, mixins e utilitários compartilhados
│   ├── empresas/      # Gestão de empresas (tenants)
│   ├── usuarios/      # Usuário customizado, login e dashboard
│   └── auditoria/     # Middleware e serviços de auditoria
├── config/
│   ├── settings/       # base.py, development.py, production.py
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
├── requirements/
│   ├── base.txt
│   ├── development.txt
│   └── production.txt
├── static/
├── templates/
├── .env.example
└── manage.py
```

## Como rodar na sua máquina

### Pré-requisitos

- Python 3.10+ instalado
- Git

### Passo a passo

1. **Clone o repositório**

   ```bash
   git clone https://github.com/s-santos-dev/ERP_Gestao.git
   cd ERP_Gestao
   ```

2. **Crie e ative um ambiente virtual**

   ```bash
   python -m venv venv

   # Linux/Mac
   source venv/bin/activate

   # Windows
   venv\Scripts\activate
   ```

3. **Instale as dependências de desenvolvimento**

   ```bash
   pip install -r requirements/development.txt
   ```

4. **Configure as variáveis de ambiente**

   Copie o arquivo de exemplo e ajuste os valores conforme necessário:

   ```bash
   cp .env.example .env
   ```

   Conteúdo esperado do `.env` (chave `SECRET_KEY` é obrigatória mesmo em desenvolvimento):

   ```
   DEBUG=True
   SECRET_KEY=sua-chave-secreta-aqui
   ALLOWED_HOSTS=localhost,127.0.0.1
   DB_NAME=erp_gestao
   DB_USER=erp_user
   DB_PASSWORD=senha_forte
   DB_HOST=localhost
   DB_PORT=5432
   ```

   > Em desenvolvimento o banco padrão é **SQLite** (`db_dev.sqlite3`), então as variáveis de banco (`DB_*`) só são realmente necessárias ao rodar em modo produção com PostgreSQL.

5. **Defina o módulo de settings de desenvolvimento**

   ```bash
   # Linux/Mac
   export DJANGO_SETTINGS_MODULE=config.settings.development

   # Windows (PowerShell)
   $env:DJANGO_SETTINGS_MODULE="config.settings.development"
   ```

6. **Aplique as migrações do banco de dados**

   ```bash
   python manage.py migrate --settings=config.settings.development
   ```

7. **Crie um superusuário (para acessar o admin e o dashboard)**

   ```bash
   python manage.py createsuperuser --settings=config.settings.development
   ```

8. **Rode o script de carga de dados**

    ```bash
    python scripts/empresas_seed.py
    ```

9. **Rode o servidor de desenvolvimento**

   ```bash
   python manage.py runserver --settings=config.settings.development
   ```

10. **Acesse a aplicação**

   - Aplicação: http://127.0.0.1:8000/
   - Login: http://127.0.0.1:8000/login/
   - Admin: http://127.0.0.1:8000/admin/

> Dica: se preferir não passar `--settings` em todo comando, exporte a variável `DJANGO_SETTINGS_MODULE=config.settings.development` no seu shell (passo 5) — assim os comandos do `manage.py` usam essa configuração por padrão.

## Cadastros Base (Fase 1)

O app `apps/cadastros` implementa os cadastros base multi-tenant, sempre isolados por empresa (`BaseModel` + `AuditavelMixin` + `TenantManager`), com soft-delete (`ativo=False`) e validação de módulo/permissão (HTTP 403 quando o módulo da empresa está desligado ou o usuário não tem permissão):

- **Clientes** (`/cadastros/clientes/`): exige `modulo_vendas` ativo e `pode_vender` (ou superusuário). CPF/CNPJ limpo e validado com dígitos verificadores, único por empresa.
- **Fornecedores** (`/cadastros/fornecedores/`): exige `modulo_compras` ativo e `pode_comprar` (ou superusuário). CPF/CNPJ limpo e validado com dígitos verificadores, único por empresa.
- **Produtos** (`/cadastros/produtos/`): exige `modulo_estoque` ativo e `pode_gerenciar_estoque` (ou superusuário). Código interno único por empresa e valores (`preco_venda`, `preco_custo`, `estoque_minimo`) armazenados exclusivamente em `Decimal`.

### Importação via CSV

- **Clientes** (`/cadastros/clientes/importar/`): colunas obrigatórias `nome`, `tipo_pessoa` (`PF` ou `PJ`), `cpf_cnpj`. Opcionais: `nome_fantasia`, `inscricao_estadual`, `telefone`, `celular`, `email`, `site`, `cep`, `logradouro`, `numero`, `complemento`, `bairro`, `cidade`, `estado`, `observacoes`.
- **Produtos** (`/cadastros/produtos/importar/`): colunas obrigatórias `codigo`, `nome`, `preco_venda`. Opcionais: `descricao`, `unidade_medida` (padrão `UN`), `preco_custo`, `estoque_minimo`, `ativo`.
- Aceita arquivos `.csv` (UTF-8 ou Latin-1, delimitador `,` ou `;`, máx. 5 MB), com validação linha a linha e relatório de erros sem importar linhas inválidas.

## Estoque (Fase 2)

O app `apps/estoque` controla o saldo por empresa + produto, histórico imutável de movimentações, custo médio ponderado e alerta de estoque mínimo, protegido por `modulo_estoque` e `pode_gerenciar_estoque` (ou superusuário, retornando HTTP 403 caso contrário):

- **Saldos** (`/estoque/`): resumo no topo (produtos com saldo, valor total em estoque e itens no mínimo ou abaixo), busca por código/nome e destaque visual quando `quantidade_atual <= estoque_minimo`. Atualizado apenas via service em transação atômica.
- **Movimentações** (`/estoque/movimentacoes/` e `/estoque/movimentacoes/nova/`): registros imutáveis de `ENTRADA` (exige `custo_unitario` e recalcula o custo médio ponderado), `SAIDA` (recusa saldo negativo e mantém o custo médio), `AJUSTE_POSITIVO` e `AJUSTE_NEGATIVO` (exigem `motivo`; ajuste negativo recusa saldo negativo). Todas as quantidades e custos usam exclusivamente `Decimal`.

## Vendas (Fase 4)

O app `apps/vendas` fecha o ciclo cadastros → estoque → financeiro → vendas com pedidos de venda multi-tenant protegidos por `modulo_vendas` e `pode_vender` (ou superusuário, retornando HTTP 403 caso contrário):

- **Pedidos** (`/vendas/`): lista com filtro por status e cliente, criação em rascunho, inclusão/remoção de itens (produto único por pedido; `subtotal` e `valor_total` sempre calculados em `Decimal`), confirmação e cancelamento.
- **Confirmação atômica**: baixa cada item via `movimentacao_registrar` (`SAIDA`, gravando o custo médio vigente como CMV) e gera a conta a receber via `lancamento_criar` (vencimento padrão de 30 dias, ou `0` para à vista). Se faltar estoque em qualquer item, nada é baixado nem lançado.
- **Cancelamento atômico**: rascunho cancela direto; confirmado exige lançamento sem baixa, cancela via `lancamento_cancelar` e estorna o estoque via `movimentacao_registrar` (`AJUSTE_POSITIVO`, sem alterar a movimentação original).

## Demonstração (LojaNoPonto)

Para apresentar o **LojaNoPonto** com dados fictícios realistas de uma loja pequena (**Mercadinho Exemplo**, em Teresina/PI), execute no ambiente virtual já configurado:

```bash
# 1. Defina SECRET_KEY e o settings de desenvolvimento (exemplo no PowerShell)
$env:SECRET_KEY = "chave-local-apenas-para-demonstracao"
$env:DJANGO_SETTINGS_MODULE = "config.settings.development"

# 2. Aplique as migrações
python manage.py migrate

# 3. Execute o seed de demonstração (idempotente: rodar de novo não duplica dados)
python manage.py seed_demo

# Opcional: defina uma senha temporária via variável de ambiente
# $env:DEMO_PASSWORD = "sua-senha-temporaria-local"
# python manage.py seed_demo

# 4. Inicie o servidor local
python manage.py runserver
```

Quando `DEMO_PASSWORD` não está definida, o comando gera uma senha aleatória segura e a exibe uma única vez ao criar os usuários. Em ambientes com `DEBUG=False`, o comando exige a flag explícita `--permitir-demo`. Reexecutar `python manage.py seed_demo` não duplica registros, não altera senhas já existentes e atualiza as datas relativas das contas e pedidos de exemplo.

### Usuários de demonstração (sem senha fixa no código)

- `admin@mercadinhoexemplo.test` — Gerente (módulos ativos: vendas, estoque e financeiro; `modulo_compras` desligado na empresa demo)
- `vendedor@mercadinhoexemplo.test` — Vendas e estoque
- `financeiro@mercadinhoexemplo.test` — Financeiro

O seed cria 4 clientes, 2 fornecedores, 8 produtos (com valores em `Decimal`), movimentações e saldos com custo médio ponderado (incluindo alertas de estoque mínimo), contas a pagar/receber (com vencidas e baixas parciais) e pedidos de venda (confirmados, cancelado com estorno e rascunho pronto para confirmar ao vivo).

## Colaboradores

Este projeto é fruto do trabalho em equipe de:

- **[Simão (s-santos-dev)](https://github.com/s-santos-dev)** — criador e mantenedor do repositório, responsável pela estrutura inicial do projeto e configuração do Django.
- **[Enio Jones Porto](https://github.com/eniojones07)** — colaborador, com contribuições de correção e ajustes de código via pull request.

Contribuições são bem-vindas! Para colaborar, faça um fork do projeto, crie uma branch para sua feature/correção e abra um pull request.

## Licença

Não há um arquivo de licença definido neste repositório até o momento.
