# Pagamentos por Centro de Custo — Biocaz / Protheus

Dashboard Streamlit baseado no Objeto de Negócio Smart View **ZSVPGCC.TLPP**:
tudo o que foi pago no período (saída de caixa/banco), dividido pelos
centros de custo. Identidade visual Biocaz (logo + paleta da marca).

## Regras (iguais ao TLPP)

**Pagamentos (SE5):** baixas a pagar (`E5_RECPAG = 'P'`, `E5_SITUACA <> 'C'`)
com data no período e `E5_TIPODOC` VL, BA ou PA. Ficam fora compensação (CMP),
liquidação (LIQ), fatura (FAT), dação (DAC), juros/descontos em registro
separado, transferências e baixas estornadas (ES com mesma chave e sequência).

**Centro de custo, nesta ordem:**

| Origem do CC | Regra |
|---|---|
| TITULO | `E2_CCUSTO` do título |
| NF / NF RATEIO | Sem CC no título: NF de entrada que gerou o título (SF1 por prefixo/duplicata/fornecedor/loja); o pagamento é dividido pelo valor dos itens de cada CC (`D1_CC`; com rateio, SDE pelo percentual) |
| MOVIMENTO | Pagamento sem título (movimento bancário): `E5_CCD` |
| SEM CC - motivo | Nenhum dos anteriores; o motivo vem da origem do título (folha, PA, liquidação, fatura, título manual, NF sem CC) |

A soma das partes de um pagamento sempre bate com o valor da baixa (a última
parte leva a diferença de centavos).

## Telas

- **Visão Geral** — total pago, baixas, ticket médio, fornecedores, % sem CC
  (com variação vs período anterior de mesma duração), pagamentos por dia/mês,
  top 10 CCs e de onde veio o CC.
- **Centros de Custo** — resumo por CC (valor, %, baixas, fornecedores, maior
  fornecedor) e detalhe de um CC (fornecedores e naturezas).
- **Fornecedores** — top 15 e tabela com % acumulado (concentração 80%).
- **Sem CC / Alertas** — valor sem CC por motivo e CC não cadastrado no CTT.
- **Detalhamento** — todas as linhas (pagamento × CC).

Toda tabela tem **Baixar em Excel**. Filtros na lateral: período (atalhos ou
personalizado), centro de custo, fornecedor, origem do CC, natureza, tipo do
título e banco.

## Rodar local (Windows)

1. Dê duplo clique em `run_dashboard.bat` (cria o `venv`, instala tudo e abre
   em http://localhost:8507).
2. Configuração no `.env` (modelo em `.env.example`):
   - `DEMO_MODE=True` → dados fictícios, sem banco.
   - `DEMO_MODE=False` → Protheus real: `DB_SERVER`, `DB_PORT`, `DB_DATABASE`,
     `DB_USER`, `DB_PASSWORD`, `PROTHEUS_TABLE_SUFFIX`, `FILIAL`, `FILIAL_NOME`.

A conexão usa **pymssql** (não precisa de driver ODBC), igual ao GPE, então o
mesmo código roda no Streamlit Cloud.

## Publicar no GitHub + Streamlit Cloud

```bat
cd C:\LDO\Financeiro\pagamentos-cc
git init
git add .
git commit -m "Dashboard Pagamentos por Centro de Custo"
git branch -M main
git remote add origin https://github.com/biocazdev/dashboard-pagamentos-cc.git
git push -u origin main
```

O `.gitignore` já deixa de fora `.env`, `venv/` e `.streamlit/secrets.toml`.

No Streamlit Cloud: **New app** → repositório `biocazdev/dashboard-pagamentos-cc`,
branch `main`, arquivo `app.py`. Em **Settings → Secrets**, cole o conteúdo de
`.streamlit/secrets.toml.example` com os valores reais (`DEMO_MODE = "False"`).
O SQL Server precisa aceitar os IPs do Streamlit Cloud — os mesmos que a Totvs
já liberou para o GPE.

Depois, inclua o card no portal (`portal-dashboards-biocaz/areas_dashboards.py`)
com a URL pública.

## Arquivos

```
app.py            telas, KPIs e gráficos (tema Biocaz)
db.py             conexão (st.secrets ou .env) e consultas SQL
alocacao.py       divisão de cada pagamento por centro de custo (regra do TLPP)
mock_data.py      dados fictícios (DEMO_MODE=True)
logo.png          logomarca Biocaz
requirements.txt  dependências
.env.example      modelo de configuração local
.streamlit/       tema e modelo de secrets
run_dashboard.bat instala e abre localmente
```
## Login (mesmo padrão do Dashboard de Compras)

O dashboard pede usuário e senha (`login.py` + `auth.py` + `acessos.py`, os
mesmos do dashboard-suplly). Usuários e senhas são os mesmos do Compras:

- **Streamlit Cloud:** `usuarios.xlsx` do repositório privado `biocazdev/Dash-GPE`,
  lido com o segredo `API_TOKEN` (o mesmo usado no dashboard-suplly). Os logins
  ficam registrados em `acessos.xlsx` (rastreabilidade do portal).
- **Local / rede:** `usuarios.xlsx` nesta pasta (cópia do C:\LDO\COMPRAS).
  `usuarios.xlsx` e `acessos.xlsx` estão no `.gitignore` e não vão para o GitHub.
