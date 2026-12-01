"""
db.py
-----
Camada de acesso a dados do dashboard "Pagamentos por Centro de Custo".

Mesma logica do Objeto de Negocio Smart View ZSVPGCC.TLPP:
  1) Baixas a pagar do periodo (SE5) com titulo (SE2), fornecedor (SA2)
     e natureza (SED).
  2) Centro de custo dos itens da NF de entrada (SF1/SD1, com rateio SDE)
     dos titulos sem E2_CCUSTO.
  3) Descricoes dos centros de custo (CTT).
A divisao de cada pagamento pelos centros de custo fica em alocacao.py.

Configuracao (nesta ordem):
  - st.secrets (Streamlit Cloud: Settings > Secrets)
  - variaveis de ambiente / arquivo .env (uso local)

DEMO_MODE=True usa dados ficticios (mock_data.py), sem banco.

Conexao via pymssql (nao precisa de driver ODBC instalado), igual ao
dashboard GPE que ja roda no Streamlit Cloud. Somente leitura (SELECT).
"""

from __future__ import annotations

import datetime as dt
import os

import pandas as pd
from dotenv import load_dotenv

load_dotenv()


# ---------------------------------------------------------------------------
# Configuracao
# ---------------------------------------------------------------------------
def _cfg(nome: str, padrao: str = "") -> str:
    """Le um parametro de st.secrets (nuvem) ou do .env (local)."""
    try:
        import streamlit as st

        if nome in st.secrets:
            return str(st.secrets[nome]).strip()
    except Exception:  # sem secrets.toml -> segue para o .env
        pass
    return (os.getenv(nome) or padrao).strip()


def _cfg_bool(nome: str, padrao: bool) -> bool:
    val = _cfg(nome, "")
    if not val:
        return padrao
    return val.lower() in ("1", "true", "sim", "yes", "y", "s")


def is_demo_mode() -> bool:
    return _cfg_bool("DEMO_MODE", True)


def table_suffix() -> str:
    return _cfg("PROTHEUS_TABLE_SUFFIX", "010")


def filial() -> str:
    return _cfg("FILIAL", "01")


def filial_nome() -> str:
    return _cfg("FILIAL_NOME", "")


def _tbl(prefixo: str) -> str:
    """SE5 -> SE5010 (sufixo fisico da tabela no banco)."""
    return f"{prefixo}{table_suffix()}"


def _servidor_porta() -> tuple[str, int]:
    """Aceita DB_SERVER como 'host', 'host,porta', 'tcp:host,porta' ou
    'host:porta' (mesmos formatos usados nos outros dashboards)."""
    servidor = _cfg("DB_SERVER", "localhost").replace("tcp:", "")
    porta = _cfg("DB_PORT", "")
    if "," in servidor:
        servidor, p = servidor.rsplit(",", 1)
        porta = porta or p
    elif servidor.count(":") == 1:
        servidor, p = servidor.split(":", 1)
        porta = porta or p
    return servidor.strip(), int(porta or 1433)


def connection_summary() -> dict:
    """Resumo (sem senha) para exibir na barra lateral."""
    if is_demo_mode():
        return {"modo": "DEMO (dados fictícios)"}
    host, porta = _servidor_porta()
    return {
        "modo": "PRODUÇÃO",
        "servidor": f"{host}:{porta}",
        "banco": _cfg("DB_DATABASE", "-"),
        "sufixo das tabelas": table_suffix(),
        "filial": filial(),
    }


_ENGINE = None


def _engine():
    global _ENGINE
    if _ENGINE is None:
        from sqlalchemy import create_engine
        from sqlalchemy.engine import URL

        host, porta = _servidor_porta()
        url = URL.create(
            "mssql+pymssql",
            username=_cfg("DB_USER"),
            password=_cfg("DB_PASSWORD"),
            host=host,
            port=porta,
            database=_cfg("DB_DATABASE"),
        )
        _ENGINE = create_engine(
            url,
            pool_pre_ping=True,
            pool_recycle=1800,
            connect_args={"login_timeout": 15, "timeout": 300},
        )
    return _ENGINE


def _query(sql: str, params: dict) -> pd.DataFrame:
    from sqlalchemy import text

    with _engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params)


def _yyyymmdd(d: dt.date) -> str:
    return d.strftime("%Y%m%d")


# ---------------------------------------------------------------------------
# Consultas (equivalentes ao ZSVPGCC.TLPP)
# ---------------------------------------------------------------------------
# Filtro comum das baixas a pagar: saida de caixa/banco no periodo.
#  - E5_TIPODOC VL/BA/PA (pagamento normal, baixa e adiantamento)
#  - fora: compensacao, liquidacao, fatura e dacao (nao sao saida de dinheiro)
#  - fora: baixas estornadas (registro ES com a mesma chave e sequencia)
def _filtro_baixas(alias: str) -> str:
    a = alias
    return f"""
          {a}.E5_FILIAL = :fil AND {a}.D_E_L_E_T_ = ' '
      AND {a}.E5_RECPAG = 'P' AND {a}.E5_SITUACA <> 'C'
      AND {a}.E5_DATA BETWEEN :ini AND :fim
      AND {a}.E5_TIPODOC IN ('VL', 'BA', 'PA')
      AND {a}.E5_MOTBX NOT IN ('CMP', 'LIQ', 'FAT', 'DAC')
      AND NOT EXISTS (
            SELECT 1 FROM {_tbl('SE5')} ES
             WHERE ES.E5_FILIAL = {a}.E5_FILIAL AND ES.D_E_L_E_T_ = ' '
               AND ES.E5_TIPODOC = 'ES'
               AND ES.E5_PREFIXO = {a}.E5_PREFIXO AND ES.E5_NUMERO = {a}.E5_NUMERO
               AND ES.E5_PARCELA = {a}.E5_PARCELA AND ES.E5_TIPO = {a}.E5_TIPO
               AND ES.E5_CLIFOR = {a}.E5_CLIFOR AND ES.E5_LOJA = {a}.E5_LOJA
               AND ES.E5_SEQ = {a}.E5_SEQ )
    """


def _sql_pagamentos() -> str:
    # Tabelas compartilhadas (total ou parcialmente: SA2, SED, CTT...) casam
    # quando o X_FILIAL gravado e prefixo da filial (ex.: '01' ou '0101' para
    # a filial '010101'; branco = compartilhada) - equivale ao xFilial() do TLPP.
    return f"""
        SELECT E5.E5_DATA, E5.E5_TIPODOC, E5.E5_MOTBX, E5.E5_PREFIXO, E5.E5_NUMERO,
               E5.E5_PARCELA, E5.E5_TIPO, E5.E5_CLIFOR, E5.E5_LOJA, E5.E5_SEQ,
               TRY_CONVERT(float, E5.E5_VALOR) AS E5_VALOR,
               E5.E5_BANCO, E5.E5_AGENCIA, E5.E5_CONTA,
               E5.E5_HISTOR, E5.E5_NATUREZ, E5.E5_CCD, E5.E5_BENEF,
               COALESCE(E2.E2_CCUSTO, ' ') AS E2CC,
               COALESCE(E2.E2_ORIGEM, ' ') AS E2ORIG,
               COALESCE(E2.E2_NATUREZ, ' ') AS E2NAT,
               COALESCE(E2.E2_HIST, ' ')    AS E2HIST,
               COALESCE(A2.A2_NOME, ' ')    AS NOMEF,
               COALESCE(ED.ED_DESCRIC, ' ') AS NATDESC
          FROM {_tbl('SE5')} E5
          LEFT JOIN {_tbl('SE2')} E2
                 ON :fil LIKE RTRIM(E2.E2_FILIAL) + '%' AND E2.E2_PREFIXO = E5.E5_PREFIXO
                AND E2.E2_NUM = E5.E5_NUMERO AND E2.E2_PARCELA = E5.E5_PARCELA
                AND E2.E2_TIPO = E5.E5_TIPO AND E2.E2_FORNECE = E5.E5_CLIFOR
                AND E2.E2_LOJA = E5.E5_LOJA AND E2.D_E_L_E_T_ = ' '
          LEFT JOIN {_tbl('SA2')} A2
                 ON :fil LIKE RTRIM(A2.A2_FILIAL) + '%' AND A2.A2_COD = E5.E5_CLIFOR
                AND A2.A2_LOJA = E5.E5_LOJA AND A2.D_E_L_E_T_ = ' '
          LEFT JOIN {_tbl('SED')} ED
                 ON :fil LIKE RTRIM(ED.ED_FILIAL) + '%'
                AND ED.ED_CODIGO = CASE WHEN COALESCE(E2.E2_NATUREZ, ' ') <> ' '
                                        THEN E2.E2_NATUREZ ELSE E5.E5_NATUREZ END
                AND ED.D_E_L_E_T_ = ' '
         WHERE {_filtro_baixas('E5')}
         ORDER BY E5.E5_DATA, E5.E5_NUMERO
    """


def _sql_cc_nf() -> str:
    # Itens das NF de entrada que geraram titulos pagos no periodo.
    # Sem rateio: D1_CC com o valor do item. Com rateio (D1_RATEIO = '1'):
    # SDE, percentual de cada CC sobre o valor do item.
    # O casamento titulo x NF e feito em alocacao.py por
    # prefixo/numero/fornecedor/loja (F1_PREFIXO/F1_DUPL/F1_FORNECE/F1_LOJA).
    existe_baixa = f"""
        EXISTS ( SELECT 1 FROM {_tbl('SE5')} E5
                  WHERE {_filtro_baixas('E5')}
                    AND E5.E5_PREFIXO = F1.F1_PREFIXO AND E5.E5_NUMERO = F1.F1_DUPL
                    AND E5.E5_CLIFOR = F1.F1_FORNECE AND E5.E5_LOJA = F1.F1_LOJA )
    """
    juncao_d1 = f"""
          JOIN {_tbl('SD1')} D1
            ON D1.D1_FILIAL = F1.F1_FILIAL AND D1.D1_DOC = F1.F1_DOC
           AND D1.D1_SERIE = F1.F1_SERIE AND D1.D1_FORNECE = F1.F1_FORNECE
           AND D1.D1_LOJA = F1.F1_LOJA AND D1.D_E_L_E_T_ = ' '
    """
    return f"""
        SELECT X.PREF, X.DUPL, X.FORN, X.LOJA, X.SERIE, X.DOC, X.CC,
               SUM(X.VAL) AS VAL, MAX(X.RAT) AS RAT
          FROM (
            SELECT F1.F1_PREFIXO AS PREF, F1.F1_DUPL AS DUPL, F1.F1_FORNECE AS FORN,
                   F1.F1_LOJA AS LOJA, F1.F1_SERIE AS SERIE, F1.F1_DOC AS DOC,
                   D1.D1_CC AS CC, TRY_CONVERT(float, D1.D1_TOTAL) AS VAL, 'N' AS RAT
              FROM {_tbl('SF1')} F1
              {juncao_d1}
             WHERE :fil LIKE RTRIM(F1.F1_FILIAL) + '%' AND F1.D_E_L_E_T_ = ' '
               AND D1.D1_RATEIO <> '1'
               AND {existe_baixa}
            UNION ALL
            SELECT F1.F1_PREFIXO, F1.F1_DUPL, F1.F1_FORNECE, F1.F1_LOJA, F1.F1_SERIE, F1.F1_DOC,
                   DE.DE_CC,
                   TRY_CONVERT(float, D1.D1_TOTAL) * TRY_CONVERT(float, DE.DE_PERC) / 100, 'S'
              FROM {_tbl('SF1')} F1
              {juncao_d1}
              JOIN {_tbl('SDE')} DE
                ON DE.DE_FILIAL = D1.D1_FILIAL AND DE.DE_DOC = D1.D1_DOC
               AND DE.DE_SERIE = D1.D1_SERIE AND DE.DE_FORNECE = D1.D1_FORNECE
               AND DE.DE_LOJA = D1.D1_LOJA AND DE.DE_ITEMNF = D1.D1_ITEM
               AND DE.D_E_L_E_T_ = ' '
             WHERE :fil LIKE RTRIM(F1.F1_FILIAL) + '%' AND F1.D_E_L_E_T_ = ' '
               AND D1.D1_RATEIO = '1'
               AND {existe_baixa}
          ) X
         GROUP BY X.PREF, X.DUPL, X.FORN, X.LOJA, X.SERIE, X.DOC, X.CC
    """


def _sql_ctt() -> str:
    return f"""
        SELECT CTT_CUSTO, CTT_DESC01 FROM {_tbl('CTT')}
         WHERE :fil LIKE RTRIM(CTT_FILIAL) + '%' AND D_E_L_E_T_ = ' '
    """


# ---------------------------------------------------------------------------
# Ponto de entrada
# ---------------------------------------------------------------------------
def fetch_raw(inicio: dt.date, fim: dt.date) -> dict:
    """Devolve {'pagamentos', 'cc_nf', 'ctt', 'erros'} - DataFrames crus com
    os mesmos nomes de coluna em DEMO e em producao. Cada etapa e protegida:
    se uma falhar, as outras seguem e o erro vai para 'erros' (como as linhas
    Tipo = ERRO do TLPP)."""
    if is_demo_mode():
        import mock_data

        return mock_data.fetch_raw(inicio, fim)

    params = {"fil": filial(), "ini": _yyyymmdd(inicio), "fim": _yyyymmdd(fim)}
    etapas = {
        "ctt": ("CENTROS DE CUSTO (CTT)", _sql_ctt()),
        "pagamentos": ("PAGAMENTOS (SE5)", _sql_pagamentos()),
        "cc_nf": ("CENTRO DE CUSTO DA NF DE ENTRADA (SD1/SDE)", _sql_cc_nf()),
    }
    out: dict = {"erros": []}
    for chave, (nome, sql) in etapas.items():
        try:
            out[chave] = _query(sql, params)
        except Exception as exc:  # noqa: BLE001 - erro vira mensagem na tela
            out[chave] = pd.DataFrame()
            out["erros"].append(f"Etapa {nome}: {exc}")
            if chave == "pagamentos":
                break  # sem pagamentos nao ha o que dividir
    out.setdefault("cc_nf", pd.DataFrame())
    return out
