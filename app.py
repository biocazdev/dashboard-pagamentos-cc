"""
app.py
------
Dashboard "Pagamentos por Centro de Custo" (Protheus) em Streamlit.
Baseado no Objeto de Negocio Smart View ZSVPGCC.TLPP: tudo o que foi pago
no periodo (saida de caixa/banco), dividido pelos centros de custo.

Identidade visual: Biocaz (logo.png + paleta oficial da marca).

Rode com:  streamlit run app.py   (ou run_dashboard.bat no Windows)
"""

from __future__ import annotations

import base64
import datetime as dt
import io
import os

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import alocacao
import db
import login

pd.set_option("styler.render.max_elements", 5_000_000)  # tabela de detalhe pode ser grande

# ---------------------------------------------------------------------------
# Identidade visual Biocaz (mesma do dashboard de Pedidos)
#   Pantone 7723 C -> #43AA8A (verde-agua)   Pantone 2746 C -> #0C1B7D (azul)
# ---------------------------------------------------------------------------
BIOCAZ = {
    "teal": "#43AA8A",
    "teal_escuro": "#2F7A63",
    "navy": "#0C1B7D",
    "navy_claro": "#3A4FC9",
    "preto": "#000000",
}
COR_SERIE = BIOCAZ["navy"]      # cor unica das barras (uma serie por grafico)
COR_SEM_CC = "#8A93A8"          # cinza neutro: parcela sem centro de custo
INK_PRIMARIO = BIOCAZ["navy"]
INK_SECUNDARIO = "#4B5160"
INK_MUTED = "#8A93A8"
GRID = "#E3E7EF"
SURFACE = "#FFFFFF"
PAGE = "#F5F7FA"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGO_PATH = os.path.join(BASE_DIR, "logo.png")

PLOTLY_LAYOUT = dict(
    paper_bgcolor=SURFACE,
    plot_bgcolor=SURFACE,
    font=dict(family="system-ui, -apple-system, 'Segoe UI', sans-serif", color=INK_SECUNDARIO, size=13),
    margin=dict(l=10, r=10, t=30, b=10),
    hoverlabel=dict(bgcolor=SURFACE, font_color=INK_PRIMARIO, bordercolor=GRID),
    hovermode="closest",
    separators=",.",          # decimal com virgula, milhar com ponto
    barcornerradius=4,
    bargap=0.25,
    showlegend=False,
)

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


# ---------------------------------------------------------------------------
# Formatacao
# ---------------------------------------------------------------------------
def moeda(v) -> str:
    if v is None or pd.isna(v):
        return "-"
    return f"R$ {v:,.2f}".replace(",", "§").replace(".", ",").replace("§", ".")


def moeda_curta(v) -> str:
    """R$ 1,2 mi / R$ 350 mil - para rotulos nas barras."""
    if v is None or pd.isna(v):
        return "-"
    a = abs(v)
    if a >= 1_000_000:
        return f"R$ {v / 1_000_000:,.1f} mi".replace(".", ",")
    if a >= 1_000:
        return f"R$ {v / 1_000:,.0f} mil".replace(",", ".")
    return moeda(v)


def numero(v) -> str:
    if v is None or pd.isna(v):
        return "-"
    return f"{v:,.0f}".replace(",", ".")


def percentual(v) -> str:
    if v is None or pd.isna(v):
        return "-"
    return f"{v:.1f}%".replace(".", ",")


def variacao_pct(atual, anterior):
    if anterior in (None, 0) or pd.isna(anterior):
        return None
    return (atual - anterior) / abs(anterior) * 100


def delta_txt(v) -> str | None:
    if v is None or pd.isna(v):
        return None
    return f"{v:+.1f}%".replace(".", ",")


def tabela_br(df: pd.DataFrame, moedas=(), pcts=(), datas=(), **kw) -> None:
    """st.dataframe com valores no padrao brasileiro (R$ 1.234,56 / 12,3%).
    O Styler so muda a exibicao: a ordenacao pelo cabecalho continua numerica."""
    fmt = {c: moeda for c in moedas}
    fmt.update({c: percentual for c in pcts})
    fmt.update({c: (lambda x: "" if pd.isna(x) else f"{x:%d/%m/%Y}") for c in datas})
    st.dataframe(df.style.format(fmt), hide_index=True, width="stretch", **kw)


def logo_base64() -> str:
    if not os.path.exists(LOGO_PATH):
        return ""
    with open(LOGO_PATH, "rb") as f:
        return base64.b64encode(f.read()).decode()


def para_excel(df: pd.DataFrame, aba: str = "Dados") -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        df.to_excel(xw, index=False, sheet_name=aba[:31])
        ws = xw.sheets[aba[:31]]
        for col in ws.columns:
            largura = max(len(str(c.value or "")) for c in col[:200])
            ws.column_dimensions[col[0].column_letter].width = min(max(10, largura + 2), 60)
    return buf.getvalue()


def botao_excel(df: pd.DataFrame, nome: str, chave: str) -> None:
    st.download_button(
        "⬇️ Baixar em Excel", data=para_excel(df, nome), key=chave,
        file_name=f"{nome}_{date_start:%Y%m%d}_{date_end:%Y%m%d}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


# ---------------------------------------------------------------------------
# Graficos (uma serie por grafico, cor da marca; texto em tinta neutra)
# ---------------------------------------------------------------------------
def _estiliza(fig: go.Figure, altura: int) -> go.Figure:
    fig.update_layout(**PLOTLY_LAYOUT, height=altura)
    fig.update_xaxes(showgrid=False, showline=True, linecolor=GRID, tickfont=dict(color=INK_MUTED))
    fig.update_yaxes(showgrid=True, gridcolor=GRID, zeroline=False,
                     tickfont=dict(color=INK_MUTED), automargin=True)
    return fig


def barras_horizontais(df: pd.DataFrame, rotulo: str, valor: str, altura: int | None = None,
                       cores=None, max_chars: int = 38) -> go.Figure:
    """Ranking: maior em cima, rotulo truncado no eixo, valor curto na ponta."""
    d = df.sort_values(valor, ascending=True)
    nomes = d[rotulo].astype(str)
    curtos = [n if len(n) <= max_chars else n[: max_chars - 1].rstrip() + "…" for n in nomes]
    total = df[valor].sum()
    fig = go.Figure(go.Bar(
        x=d[valor], y=nomes, orientation="h",
        marker=dict(color=cores if cores is not None else COR_SERIE),
        text=[moeda_curta(v) for v in d[valor]], textposition="outside",
        textfont=dict(color=INK_SECUNDARIO, size=12), cliponaxis=False,
        customdata=[[moeda(v), percentual(v / total * 100 if total else 0)] for v in d[valor]],
        hovertemplate="<b>%{y}</b><br>%{customdata[0]}<br>%{customdata[1]} do total<extra></extra>",
    ))
    fig = _estiliza(fig, altura or max(150, 36 * len(d) + 50))
    fig.update_yaxes(showgrid=False, tickmode="array", tickvals=list(nomes), ticktext=curtos,
                     tickfont=dict(color=INK_SECUNDARIO))
    fig.update_xaxes(showgrid=True, gridcolor=GRID, showticklabels=False,
                     range=[0, (d[valor].max() or 1) * 1.32])
    return fig


def barras_tempo(serie: pd.DataFrame, x: str, y: str, rotulos: list[str]) -> go.Figure:
    fig = go.Figure(go.Bar(
        x=rotulos, y=serie[y], marker_color=COR_SERIE,
        customdata=[moeda(v) for v in serie[y]],
        hovertemplate="<b>%{x}</b><br>%{customdata}<extra></extra>",
    ))
    if len(serie) <= 14:
        fig.update_traces(text=[moeda_curta(v) for v in serie[y]], textposition="outside",
                          textfont=dict(color=INK_SECUNDARIO, size=12), cliponaxis=False)
    fig = _estiliza(fig, 340)
    fig.update_yaxes(tickprefix="R$ ", tickformat=",.0f",
                     range=[0, (serie[y].max() or 1) * 1.15])
    fig.update_xaxes(type="category")
    return fig


# ---------------------------------------------------------------------------
# Pagina
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Pagamentos por Centro de Custo - Biocaz",
    page_icon=LOGO_PATH if os.path.exists(LOGO_PATH) else "💸",
    layout="wide",
)

st.markdown(
    f"""
    <style>
        .stApp {{ background-color: {PAGE}; }}
        .block-container {{ padding-top: 3.2rem; }}

        .biocaz-header {{
            display: flex; align-items: center; gap: 20px;
            background-color: {SURFACE}; border-radius: 12px; padding: 16px 24px;
            border: 1px solid rgba(12,27,125,0.08);
            border-bottom: 4px solid {BIOCAZ['teal']};
            margin-bottom: 16px;
        }}
        .biocaz-header img {{ height: 52px; width: auto; }}
        .biocaz-header .sep {{ width: 1px; align-self: stretch; background: rgba(12,27,125,0.12); }}
        .biocaz-header h1 {{ color: {INK_PRIMARIO}; font-size: 1.5rem; font-weight: 700; margin: 0; padding: 0; }}
        .biocaz-header p {{ color: {INK_SECUNDARIO}; margin: 2px 0 0 0; font-size: 0.92rem; }}

        h2, h3 {{ color: {INK_PRIMARIO} !important; }}

        div[data-testid="stMetric"] {{
            background-color: {SURFACE};
            border: 1px solid rgba(12,27,125,0.08);
            border-left: 4px solid {BIOCAZ['teal']};
            border-radius: 10px; padding: 14px 16px 10px 16px; text-align: right;
        }}
        div[data-testid="stMetricLabel"] {{ color: {INK_SECUNDARIO}; justify-content: flex-end; text-align: right; }}
        div[data-testid="stMetricValue"] {{
            color: {INK_PRIMARIO}; font-size: 1.45rem; white-space: normal;
            overflow-wrap: break-word; line-height: 1.25; justify-content: flex-end; text-align: right;
        }}
        div[data-testid="stMetricDelta"] {{ justify-content: flex-end; }}

        section[data-testid="stSidebar"] {{
            background-color: {SURFACE}; border-right: 1px solid rgba(12,27,125,0.08);
        }}
        button[data-baseweb="tab"] {{ font-weight: 600; }}

        .nota {{ color: {INK_SECUNDARIO}; font-size: 0.85rem; }}
    </style>
    """,
    unsafe_allow_html=True,
)

login.exigir_login(LOGO_PATH)  # mesmo login do Dashboard de Compras

# ---------------------------------------------------------------------------
# Sidebar - periodo
# ---------------------------------------------------------------------------
hoje = dt.date.today()
inicio_mes = hoje.replace(day=1)
fim_mes_ant = inicio_mes - dt.timedelta(days=1)
ATALHOS = {
    "Mês atual": (inicio_mes, hoje),
    "Mês anterior": (fim_mes_ant.replace(day=1), fim_mes_ant),
    "Últimos 3 meses": ((pd.Timestamp(inicio_mes) - pd.DateOffset(months=2)).date(), hoje),
    "Ano atual": (dt.date(hoje.year, 1, 1), hoje),
    "Personalizado": None,
}

with st.sidebar:
    if os.path.exists(LOGO_PATH):
        st.image(LOGO_PATH, width=160)

    st.header("Período")
    atalho = st.selectbox("Data do pagamento", list(ATALHOS), index=0)
    if ATALHOS[atalho] is None:
        periodo = st.date_input("De / até", value=(inicio_mes, hoje), max_value=hoje, format="DD/MM/YYYY")
        if isinstance(periodo, tuple) and len(periodo) == 2:
            date_start, date_end = periodo
        else:
            st.caption("Escolha a data final no calendário.")
            st.stop()
    else:
        date_start, date_end = ATALHOS[atalho]
        st.caption(f"{date_start:%d/%m/%Y} a {date_end:%d/%m/%Y}")

if date_start > date_end:
    st.error("A data inicial não pode ser depois da data final.")
    st.stop()


@st.cache_data(show_spinner="Carregando pagamentos do Protheus...", ttl=300)
def carregar(inicio: dt.date, fim: dt.date) -> tuple[pd.DataFrame, list[str]]:
    raw = db.fetch_raw(inicio, fim)
    linhas = alocacao.montar_linhas(raw.get("pagamentos"), raw.get("cc_nf"), raw.get("ctt"))
    return linhas, raw.get("erros", [])


try:
    dados_raw, erros = carregar(date_start, date_end)
except Exception as exc:  # noqa: BLE001
    st.error(
        "Não foi possível consultar o Protheus. Confira DB_SERVER, DB_PORT, DB_DATABASE, "
        "DB_USER, DB_PASSWORD e PROTHEUS_TABLE_SUFFIX no .env (local) ou nos Secrets "
        "(Streamlit Cloud). Para testar sem banco, use DEMO_MODE=True.\n\n"
        f"Detalhe técnico: {exc}"
    )
    st.stop()

# Periodo anterior (mesma duracao) para o comparativo - se falhar, segue sem.
dias = (date_end - date_start).days
ant_fim = date_start - dt.timedelta(days=1)
ant_inicio = ant_fim - dt.timedelta(days=dias)
try:
    dados_ant_raw, _ = carregar(ant_inicio, ant_fim)
    comparativo = True
except Exception:  # noqa: BLE001
    dados_ant_raw, comparativo = pd.DataFrame(columns=alocacao.COLUNAS), False

# ---------------------------------------------------------------------------
# Sidebar - filtros
# ---------------------------------------------------------------------------
def opcoes(col: str) -> list[str]:
    if dados_raw.empty:
        return []
    s = dados_raw[col].dropna().astype(str)
    return sorted(s[s.str.strip() != ""].unique().tolist())


with st.sidebar:
    st.divider()
    st.header("Filtros")
    f_cc = st.multiselect("Centro de custo", opcoes("cc_desc"), placeholder="Todos")
    f_forn = st.multiselect("Fornecedor", opcoes("fornecedor"), placeholder="Todos")
    with st.expander("Mais filtros"):
        f_orig = st.multiselect("Origem do CC", opcoes("origem_cc"), placeholder="Todas")
        f_nat = st.multiselect("Natureza", opcoes("natureza"), placeholder="Todas")
        f_tipo = st.multiselect("Tipo do título", opcoes("tipo_tit"), placeholder="Todos")
        f_banco = st.multiselect("Banco/agência/conta", opcoes("banco"), placeholder="Todos")

    st.divider()
    st.button("🔄 Atualizar dados", width="stretch", on_click=st.cache_data.clear)
    st.divider()
    if db.is_demo_mode():
        st.warning("Modo DEMO ativo — dados fictícios.")
    else:
        st.success("Conectado ao Protheus")
    with st.expander("Detalhes da conexão"):
        for k, v in db.connection_summary().items():
            st.caption(f"**{k}:** {v}")
    st.divider()
    login.botao_sair()


def aplicar_filtros(df: pd.DataFrame) -> pd.DataFrame:
    for col, sel in (("cc_desc", f_cc), ("fornecedor", f_forn), ("origem_cc", f_orig),
                     ("natureza", f_nat), ("tipo_tit", f_tipo), ("banco", f_banco)):
        if sel:
            df = df[df[col].isin(sel)]
    return df


dados = aplicar_filtros(dados_raw)
dados_ant = aplicar_filtros(dados_ant_raw)

# ---------------------------------------------------------------------------
# Cabecalho
# ---------------------------------------------------------------------------
logo64 = logo_base64()
logo_html = f'<img src="data:image/png;base64,{logo64}" alt="Biocaz"/><div class="sep"></div>' if logo64 else ""
unidade = db.filial_nome() or (f"Filial {db.filial()}" if not db.is_demo_mode() else "Demonstração")
st.markdown(
    f"""
    <div class="biocaz-header">
        {logo_html}
        <div>
            <h1>Pagamentos por Centro de Custo</h1>
            <p>Período: {date_start:%d/%m/%Y} a {date_end:%d/%m/%Y} · {unidade} ·
               baixas a pagar com saída de caixa/banco</p>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

for e in erros:
    st.error(f"⚠️ {e}")

if dados_raw.empty:
    st.info("Nenhum pagamento encontrado no período selecionado.")
    st.stop()
if dados.empty:
    st.warning("Nenhum pagamento para os filtros selecionados. Ajuste os filtros na lateral.")
    st.stop()

# ---------------------------------------------------------------------------
# Indicadores comuns
# ---------------------------------------------------------------------------
def indicadores(df: pd.DataFrame) -> dict:
    total = df["valor_pago"].sum()
    baixas = df["id_baixa"].nunique()
    sem = df.loc[~df["com_cc"], "valor_pago"].sum()
    return {
        "total": total,
        "baixas": baixas,
        "ticket": total / baixas if baixas else None,
        "fornecedores": df.loc[df["fornecedor"] != "", "fornecedor"].nunique(),
        "ccs": df.loc[df["com_cc"], "cc"].nunique(),
        "sem_cc": sem,
        "pct_sem_cc": sem / total * 100 if total else 0,
    }


k = indicadores(dados)
k_ant = indicadores(dados_ant) if comparativo and not dados_ant.empty else None


def d(chave):
    return delta_txt(variacao_pct(k[chave], k_ant[chave])) if k_ant else None


aba_geral, aba_cc, aba_forn, aba_sem, aba_det = st.tabs(
    ["📊 Visão Geral", "🏷️ Centros de Custo", "🏢 Fornecedores", "⚠️ Sem CC / Alertas", "📄 Detalhamento"]
)

# ===========================================================================
# Visao Geral
# ===========================================================================
with aba_geral:
    c = st.columns(5)
    c[0].metric("Total pago", moeda(k["total"]), delta=d("total"), delta_color="off",
                help="Soma das baixas a pagar do período (VL, BA e PA), sem compensações, "
                     "liquidações, faturas, dações e estornos.")
    c[1].metric("Baixas", numero(k["baixas"]), delta=d("baixas"), delta_color="off",
                help="Quantidade de pagamentos (registros de baixa na SE5).")
    c[2].metric("Ticket médio por baixa", moeda(k["ticket"]), delta=d("ticket"), delta_color="off")
    c[3].metric("Fornecedores pagos", numero(k["fornecedores"]), delta=d("fornecedores"), delta_color="off")
    c[4].metric("Sem centro de custo", percentual(k["pct_sem_cc"]),
                delta=d("pct_sem_cc"), delta_color="inverse",
                help=f"{moeda(k['sem_cc'])} do total pago não tem centro de custo "
                     "(nem no título, nem na NF de entrada, nem no movimento). Quanto menor, melhor.")
    if not comparativo:
        st.caption("Comparativo com o período anterior indisponível no momento.")
    elif k_ant:
        st.caption(f"Variações comparadas ao período anterior de mesma duração: {ant_inicio:%d/%m/%Y} a {ant_fim:%d/%m/%Y}.")

    st.divider()
    por_dia = (date_end - date_start).days <= 45
    if por_dia:
        st.subheader("Pagamentos por dia")
        s = dados.groupby(dados["data"].dt.date)["valor_pago"].sum().reset_index()
        rot = [f"{x:%d/%m}" for x in s["data"]]
    else:
        st.subheader("Pagamentos por mês")
        s = dados.groupby(dados["data"].dt.to_period("M"))["valor_pago"].sum().reset_index()
        rot = [f"{MESES[p.month - 1]}/{str(p.year)[2:]}" for p in s["data"]]
    st.plotly_chart(barras_tempo(s, "data", "valor_pago", rot), width="stretch", key="g_tempo")

    col_a, col_b = st.columns(2)
    with col_a:
        st.subheader("Top 10 centros de custo")
        top = dados.groupby("cc_desc", as_index=False)["valor_pago"].sum().nlargest(10, "valor_pago")
        cores = [COR_SEM_CC if n == "SEM CENTRO DE CUSTO" else COR_SERIE for n in top.sort_values("valor_pago")["cc_desc"]]
        st.plotly_chart(barras_horizontais(top, "cc_desc", "valor_pago", cores=cores),
                        width="stretch", key="g_topcc")
    with col_b:
        st.subheader("De onde veio o centro de custo")
        org = dados.groupby("origem_cc", as_index=False)["valor_pago"].sum()
        cores = [COR_SEM_CC if n.startswith("SEM CC") else COR_SERIE for n in org.sort_values("valor_pago")["origem_cc"]]
        st.plotly_chart(barras_horizontais(org, "origem_cc", "valor_pago", cores=cores),
                        width="stretch", key="g_origem")
        st.markdown(
            '<span class="nota">TÍTULO = CC no título · NF / NF RATEIO = CC dos itens da NF de entrada · '
            'MOVIMENTO = CC do movimento bancário · barras cinza = sem centro de custo.</span>',
            unsafe_allow_html=True,
        )

# ===========================================================================
# Centros de custo
# ===========================================================================
with aba_cc:
    resumo = (
        dados.groupby("cc_desc")
        .agg(valor=("valor_pago", "sum"), baixas=("id_baixa", "nunique"),
             fornecedores=("fornecedor", "nunique"))
        .sort_values("valor", ascending=False)
        .reset_index()
    )
    resumo["perc"] = resumo["valor"] / resumo["valor"].sum() * 100
    principal = (dados.groupby(["cc_desc", "fornecedor"])["valor_pago"].sum().reset_index()
                 .sort_values("valor_pago", ascending=False).drop_duplicates("cc_desc"))
    resumo = resumo.merge(principal[["cc_desc", "fornecedor"]].rename(columns={"fornecedor": "maior_forn"}),
                          on="cc_desc", how="left")

    st.subheader("Resumo por centro de custo")
    tabela_cc = resumo.rename(columns={
        "cc_desc": "Centro de custo", "valor": "Valor pago", "perc": "% do total",
        "baixas": "Baixas", "fornecedores": "Fornecedores", "maior_forn": "Maior fornecedor",
    })[["Centro de custo", "Valor pago", "% do total", "Baixas", "Fornecedores", "Maior fornecedor"]]
    tabela_br(tabela_cc, moedas=["Valor pago"], pcts=["% do total"])
    botao_excel(tabela_cc, "resumo_centro_custo", "x_cc")

    st.divider()
    st.subheader("Detalhe de um centro de custo")
    cc_sel = st.selectbox("Centro de custo", resumo["cc_desc"].tolist(), key="cc_det")
    dcc = dados[dados["cc_desc"] == cc_sel]
    m = st.columns(3)
    m[0].metric("Pago neste CC", moeda(dcc["valor_pago"].sum()))
    m[1].metric("Baixas", numero(dcc["id_baixa"].nunique()))
    m[2].metric("Fornecedores", numero(dcc["fornecedor"].nunique()))
    g1, g2 = st.columns(2)
    with g1:
        st.markdown("**Maiores fornecedores**")
        t = dcc.groupby("fornecedor", as_index=False)["valor_pago"].sum().nlargest(10, "valor_pago")
        st.plotly_chart(barras_horizontais(t, "fornecedor", "valor_pago"), width="stretch", key="g_cc_forn")
    with g2:
        st.markdown("**Por natureza financeira**")
        t = dcc.assign(natureza=dcc["natureza"].replace("", "(sem natureza)")) \
               .groupby("natureza", as_index=False)["valor_pago"].sum().nlargest(10, "valor_pago")
        st.plotly_chart(barras_horizontais(t, "natureza", "valor_pago"), width="stretch", key="g_cc_nat")

# ===========================================================================
# Fornecedores
# ===========================================================================
with aba_forn:
    rf = (
        dados[dados["fornecedor"] != ""]
        .groupby("fornecedor")
        .agg(valor=("valor_pago", "sum"), baixas=("id_baixa", "nunique"), ccs=("cc_desc", "nunique"))
        .sort_values("valor", ascending=False)
        .reset_index()
    )
    rf["perc"] = rf["valor"] / rf["valor"].sum() * 100
    rf["acum"] = rf["perc"].cumsum()
    n80 = int((rf["acum"] < 80).sum() + 1) if not rf.empty else 0

    st.subheader("Top 15 fornecedores")
    st.caption(f"{numero(n80)} de {numero(len(rf))} fornecedores concentram 80% do valor pago no período.")
    st.plotly_chart(barras_horizontais(rf.head(15), "fornecedor", "valor"), width="stretch", key="g_forn")

    tabela_f = rf.rename(columns={
        "fornecedor": "Fornecedor", "valor": "Valor pago", "perc": "% do total",
        "acum": "% acumulado", "baixas": "Baixas", "ccs": "Centros de custo",
    })[["Fornecedor", "Valor pago", "% do total", "% acumulado", "Baixas", "Centros de custo"]]
    tabela_br(tabela_f, moedas=["Valor pago"], pcts=["% do total", "% acumulado"])
    botao_excel(tabela_f, "fornecedores", "x_forn")

# ===========================================================================
# Sem CC / Alertas
# ===========================================================================
with aba_sem:
    sem = dados[~dados["com_cc"]]
    nao_cad = dados[dados["alerta"] == "CC NÃO CADASTRADO NO CTT"]
    a = st.columns(3)
    a[0].metric("Pago sem centro de custo", moeda(sem["valor_pago"].sum()))
    a[1].metric("Baixas sem CC", numero(sem["id_baixa"].nunique()))
    a[2].metric("CC não cadastrado no CTT", moeda(nao_cad["valor_pago"].sum()),
                help="Pagamentos com um código de CC que não existe na tabela CTT.")

    if sem.empty and nao_cad.empty:
        st.success("✅ Todos os pagamentos do período têm centro de custo cadastrado.")
    if not sem.empty:
        st.subheader("Motivo de não ter centro de custo")
        mot = sem.assign(motivo_cc=sem["origem_cc"].str.replace("SEM CC - ", "", regex=False)) \
                 .groupby("motivo_cc", as_index=False)["valor_pago"].sum()
        st.plotly_chart(barras_horizontais(mot, "motivo_cc", "valor_pago"), width="stretch", key="g_sem")
        st.markdown(
            '<span class="nota">FOLHA (GPE) e ADIANTAMENTO (PA) costumam não ter CC no título; '
            'TÍTULO MANUAL e NF SEM CC são os que vale corrigir no cadastro.</span>',
            unsafe_allow_html=True,
        )
    alertas = dados[dados["alerta"] != ""]
    if not alertas.empty:
        st.subheader("Pagamentos com alerta")
        tab_a = alertas[["data", "alerta", "origem_cc", "cc", "fornecedor", "titulo", "natureza", "valor_pago"]] \
            .sort_values(["alerta", "valor_pago"], ascending=[True, False]) \
            .rename(columns={"data": "Data", "alerta": "Alerta", "origem_cc": "Origem do CC", "cc": "CC",
                             "fornecedor": "Fornecedor", "titulo": "Título", "natureza": "Natureza",
                             "valor_pago": "Valor"})
        tabela_br(tab_a, moedas=["Valor"], datas=["Data"])
        botao_excel(tab_a, "pagamentos_com_alerta", "x_alerta")

# ===========================================================================
# Detalhamento
# ===========================================================================
with aba_det:
    st.subheader("Todas as linhas (pagamento × centro de custo)")
    st.caption("Um pagamento dividido entre vários centros de custo aparece em uma linha por CC; "
               "“Valor pago no CC” soma exatamente o “Valor da baixa”.")
    det = dados.sort_values(["data", "titulo"]).rename(columns={
        "data": "Data", "cc_desc": "Centro de custo", "origem_cc": "Origem do CC",
        "fornecedor": "Fornecedor", "titulo": "Título", "tipo_tit": "Tipo", "origem_tit": "Origem do título",
        "natureza": "Natureza", "motivo": "Motivo da baixa", "banco": "Banco", "historico": "Histórico",
        "nf_entrada": "NF de entrada", "valor_pago": "Valor pago no CC",
        "valor_baixa": "Valor da baixa", "perc": "% do CC na baixa", "alerta": "Alerta",
    })[["Data", "Centro de custo", "Valor pago no CC", "Valor da baixa", "% do CC na baixa",
        "Origem do CC", "Fornecedor", "Título", "Tipo", "Natureza", "NF de entrada",
        "Motivo da baixa", "Banco", "Origem do título", "Histórico", "Alerta"]]
    tabela_br(det, moedas=["Valor pago no CC", "Valor da baixa"], pcts=["% do CC na baixa"],
              datas=["Data"], height=520)
    det_x = det.copy()
    det_x["Data"] = det_x["Data"].dt.strftime("%d/%m/%Y")
    botao_excel(det_x, "pagamentos_centro_custo", "x_det")
