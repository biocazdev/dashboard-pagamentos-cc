"""
alocacao.py
-----------
Divide cada pagamento pelos centros de custo - mesma regra do
ZSVPGCC.TLPP (funcao ZSVPCPagos), nesta ordem:

  TITULO    : E2_CCUSTO do titulo (titulos manuais).
  NF        : sem CC no titulo, usa a NF de entrada que gerou o titulo e
              divide o pagamento pelo valor dos itens de cada CC (D1_CC;
              com rateio, SDE pelo percentual - "NF RATEIO").
  MOVIMENTO : pagamento sem titulo (movimento bancario), E5_CCD.
  SEM CC    : nenhum dos anteriores; o motivo diz de onde veio o titulo.

Funcao pura (so pandas) para poder ser testada sem banco.
"""

from __future__ import annotations

import pandas as pd

COLUNAS = [
    "data", "cc", "cc_desc", "origem_cc", "com_cc", "fornecedor", "titulo",
    "tipo_tit", "origem_tit", "natureza", "motivo", "banco", "historico",
    "nf_entrada", "valor_pago", "valor_baixa", "perc", "alerta", "id_baixa",
]


def limpa(txt) -> str:
    """Remove caracteres de controle e aspas (ZSVPCLimpa)."""
    if txt is None or (isinstance(txt, float) and pd.isna(txt)):
        return ""
    return "".join(c for c in str(txt) if ord(c) >= 32 and c != '"').strip()


def _s(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    return str(v).strip()


def motivo_sem_cc(tipo: str, origem: str) -> str:
    """Motivo de um pagamento sem CC, pela origem do titulo (ZSVPCMotivo)."""
    o = origem.upper()
    if tipo == "PA":
        return "ADIANTAMENTO (PA)"
    if o.startswith("GPE"):
        return "FOLHA (GPE)"
    if o == "FINA565":
        return "LIQUIDACAO"
    if o == "FINA290":
        return "FATURA"
    if o.startswith("MATA"):
        return "NF SEM CC"
    if o == "FINA050":
        return "TITULO MANUAL"
    return "TITULO " + (o if o else "SEM ORIGEM")


def mapa_cc(ctt: pd.DataFrame) -> dict[str, str]:
    if ctt is None or ctt.empty:
        return {}
    return {_s(r.CTT_CUSTO): limpa(r.CTT_DESC01) for r in ctt.itertuples(index=False)}


def mapa_nf(cc_nf: pd.DataFrame) -> dict[tuple, dict]:
    """(prefixo, numero, fornecedor, loja) -> {'nf', 'rat', 'cc': [(cc, valor)]}"""
    out: dict[tuple, dict] = {}
    if cc_nf is None or cc_nf.empty:
        return out
    df = cc_nf.copy()
    for c in ("PREF", "DUPL", "FORN", "LOJA", "SERIE", "DOC", "CC", "RAT"):
        df[c] = df[c].map(_s)
    df["VAL"] = pd.to_numeric(df["VAL"], errors="coerce").fillna(0.0)
    df = df.sort_values(["PREF", "DUPL", "FORN", "LOJA", "SERIE", "DOC", "CC"])
    for chave, g in df.groupby(["PREF", "DUPL", "FORN", "LOJA"], sort=False):
        primeira = g.iloc[0]
        por_cc = g.groupby("CC", sort=True)["VAL"].sum()
        out[chave] = {
            "nf": f"{primeira.SERIE}-{primeira.DOC}",
            "rat": "S" if (g["RAT"] == "S").any() else "N",
            "cc": list(por_cc.items()),
        }
    return out


def montar_linhas(pagamentos: pd.DataFrame, cc_nf: pd.DataFrame, ctt: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por (pagamento x centro de custo). A soma de valor_pago de
    um pagamento sempre bate com o valor da baixa (a ultima parte leva a
    diferenca de arredondamento, como no TLPP)."""
    if pagamentos is None or pagamentos.empty:
        return pd.DataFrame(columns=COLUNAS)

    ccs = mapa_cc(ctt)
    nfs = mapa_nf(cc_nf)
    linhas: list[dict] = []

    for i, p in enumerate(pagamentos.itertuples(index=False)):
        pref, num, parc = _s(p.E5_PREFIXO), _s(p.E5_NUMERO), _s(p.E5_PARCELA)
        tipo, forn, loja = _s(p.E5_TIPO), _s(p.E5_CLIFOR), _s(p.E5_LOJA)
        valor = round(float(pd.to_numeric(p.E5_VALOR, errors="coerce") or 0.0), 2)
        semtit = num == ""
        e2cc, e5ccd, origem = _s(p.E2CC), _s(p.E5_CCD), _s(p.E2ORIG)
        nat = _s(p.E2NAT) or _s(p.E5_NATUREZ)
        natdesc = limpa(p.NATDESC)

        if forn == "":
            nomef = limpa(p.E5_BENEF)
        else:
            nomef = f"{forn}/{loja} - " + (limpa(p.NOMEF) or limpa(p.E5_BENEF))

        base = {
            "data": _s(p.E5_DATA),
            "fornecedor": nomef,
            "titulo": "(movimento bancário)" if semtit
            else f"{pref}-{num}" + (f"/{parc}" if parc else "") + f" {tipo}",
            "tipo_tit": tipo,
            "origem_tit": origem,
            "natureza": f"{nat} - {natdesc}" if nat else "",
            "motivo": _s(p.E5_MOTBX),
            "banco": f"{_s(p.E5_BANCO)}/{_s(p.E5_AGENCIA)}/{_s(p.E5_CONTA)}",
            "historico": limpa(_s(p.E5_HISTOR) or _s(p.E2HIST)),
            "valor_baixa": valor,
            "id_baixa": i,
        }

        def add(cc: str, origem_cc: str, v: float, nf: str = "") -> None:
            cc = _s(cc)
            if cc == "":
                desc, alerta = "SEM CENTRO DE CUSTO", "SEM CENTRO DE CUSTO"
            elif cc in ccs:
                desc, alerta = f"{cc} - {ccs[cc]}", ""
            else:
                desc, alerta = f"{cc} - (não cadastrado)", "CC NÃO CADASTRADO NO CTT"
            linhas.append({
                **base,
                "cc": cc, "cc_desc": desc, "origem_cc": origem_cc, "com_cc": cc != "",
                "nf_entrada": nf, "valor_pago": v,
                "perc": round(v * 100 / valor, 2) if valor else 0.0,
                "alerta": alerta,
            })

        chave_nf = (pref, num, forn, loja)
        if e2cc:
            add(e2cc, "TITULO", valor)
        elif semtit:
            if e5ccd:
                add(e5ccd, "MOVIMENTO", valor)
            else:
                add("", "SEM CC - MOVIMENTO BANCARIO", valor)
        elif chave_nf in nfs:
            rat = nfs[chave_nf]
            itens = rat["cc"]
            tot = sum(v for _, v in itens)
            soma = 0.0
            for j, (cc, v_item) in enumerate(itens):
                if j == len(itens) - 1:
                    parte = round(valor - soma, 2)
                elif tot != 0:
                    parte = round(valor * v_item / tot, 2)
                else:
                    parte = round(valor / len(itens), 2)
                soma += parte
                if cc == "":
                    orig = "SEM CC - NF SEM CC NO ITEM"
                else:
                    orig = "NF RATEIO" if rat["rat"] == "S" else "NF"
                add(cc, orig, parte, rat["nf"])
        else:
            add("", "SEM CC - " + motivo_sem_cc(tipo, origem), valor)

    df = pd.DataFrame(linhas, columns=COLUNAS)
    df["data"] = pd.to_datetime(df["data"], format="%Y%m%d", errors="coerce")
    return df
