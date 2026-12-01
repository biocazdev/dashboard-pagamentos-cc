"""
mock_data.py
------------
Dados ficticios para DEMO_MODE=True, no MESMO formato cru que db.py traz do
Protheus (SE5/SE2/SA2/SED, SF1/SD1/SDE e CTT). Assim a regra de divisao por
centro de custo (alocacao.py) roda igual nos dois modos.
"""

from __future__ import annotations

import datetime as dt
import random
from functools import lru_cache

import pandas as pd

CTT = [
    ("1101", "ADMINISTRATIVO"), ("1102", "FINANCEIRO"), ("1103", "RECURSOS HUMANOS"),
    ("1104", "TECNOLOGIA DA INFORMACAO"), ("2101", "PRODUCAO"), ("2102", "MANUTENCAO"),
    ("2103", "QUALIDADE"), ("2104", "LABORATORIO P&D"), ("3101", "COMERCIAL"),
    ("3102", "MARKETING"), ("3103", "LOGISTICA"), ("4101", "DIRETORIA"),
]
CC_FORA_CTT = "9999"  # aparece com alerta "CC NAO CADASTRADO NO CTT"

FORNECEDORES = [
    "AGRO INSUMOS DO BRASIL LTDA", "QUIMICA PAULISTA S.A.", "EMBALAGENS VALE LTDA",
    "TRANSPORTADORA RODOSUL", "ENERGIA E LUZ DISTRIBUIDORA", "TELECOM BRASIL S.A.",
    "SOFTWARE GESTAO LTDA", "MANUTENCAO INDUSTRIAL ABC", "LABORATORIO ANALISES BIO",
    "PAPELARIA CENTRAL", "SEGURADORA NACIONAL", "CONSULTORIA CONTABIL XYZ",
    "VIDRARIA CIENTIFICA LTDA", "LOCADORA DE VEICULOS RAPIDA", "GRAFICA E EDITORA SOL",
    "FERRAGENS INDUSTRIAIS LTDA", "SERVICOS DE LIMPEZA PRO", "AGENCIA DIGITAL CRIA",
    "COMBUSTIVEIS POSTO BR", "METALURGICA NORTE",
]
NATUREZAS = [
    ("20101", "MATERIA PRIMA"), ("20102", "EMBALAGENS"), ("20201", "FRETES"),
    ("20301", "ENERGIA ELETRICA"), ("20302", "TELEFONIA/INTERNET"),
    ("20401", "SERVICOS DE TERCEIROS"), ("20501", "MANUTENCAO"),
    ("20601", "MATERIAL DE ESCRITORIO"), ("20701", "SEGUROS"), ("20801", "SALARIOS"),
    ("20901", "TARIFAS BANCARIAS"),
]
BANCOS = [("001", "1234", "56789-0"), ("237", "0456", "11223-4"), ("341", "0789", "99887-6")]


@lru_cache(maxsize=1)
def _base() -> tuple[pd.DataFrame, pd.DataFrame]:
    rnd = random.Random(42)
    hoje = dt.date.today()
    inicio = dt.date(hoje.year - 2, 1, 1)
    pag, nf = [], []
    seq_tit = 1000
    dia = inicio
    while dia <= hoje:
        if dia.weekday() < 5:
            for _ in range(rnd.randint(3, 9)):
                seq_tit += 1
                f_idx = rnd.randrange(len(FORNECEDORES))
                cod_f = f"F{f_idx + 1:05d}"
                nat, natdesc = rnd.choice(NATUREZAS)
                banco = rnd.choice(BANCOS)
                valor = round(rnd.lognormvariate(8.2, 1.0), 2)
                cenario = rnd.choices(
                    ["titulo", "nf", "nf_rateio", "nf_semcc", "mov", "mov_semcc", "folha", "pa", "manual"],
                    weights=[24, 36, 14, 3, 5, 2, 4, 4, 5],
                )[0]
                reg = dict(
                    E5_DATA=dia.strftime("%Y%m%d"), E5_TIPODOC="VL", E5_MOTBX="NOR",
                    E5_PREFIXO="", E5_NUMERO="", E5_PARCELA="", E5_TIPO="",
                    E5_CLIFOR=cod_f, E5_LOJA="01", E5_SEQ="01", E5_VALOR=valor,
                    E5_BANCO=banco[0], E5_AGENCIA=banco[1], E5_CONTA=banco[2],
                    E5_HISTOR="", E5_NATUREZ=nat, E5_CCD="", E5_BENEF=FORNECEDORES[f_idx],
                    E2CC="", E2ORIG="", E2NAT=nat, E2HIST="", NOMEF=FORNECEDORES[f_idx],
                    NATDESC=natdesc,
                )
                num = f"{seq_tit:09d}"
                if cenario == "titulo":
                    cc = rnd.choice(CTT)[0] if rnd.random() > 0.03 else CC_FORA_CTT
                    reg.update(E5_PREFIXO="MAN", E5_NUMERO=num, E5_TIPO="BOL", E2CC=cc,
                               E2ORIG="FINA050", E2HIST="PAGAMENTO CONFORME CONTRATO")
                elif cenario.startswith("nf"):
                    reg.update(E5_PREFIXO="1", E5_NUMERO=num, E5_TIPO="NF", E2ORIG="MATA100",
                               E2HIST=f"NF {num}", E5_TIPODOC=rnd.choice(["VL", "BA"]))
                    if cenario == "nf":
                        ccs = rnd.sample([c for c, _ in CTT], rnd.choice([1, 1, 2, 3]))
                        for cc in ccs:
                            nf.append(dict(PREF="1", DUPL=num, FORN=cod_f, LOJA="01", SERIE="1",
                                           DOC=num, CC=cc, VAL=round(valor * rnd.uniform(0.3, 1.5), 2), RAT="N"))
                    elif cenario == "nf_rateio":
                        ccs = rnd.sample([c for c, _ in CTT], rnd.choice([2, 3, 4]))
                        percs = [rnd.randint(10, 50) for _ in ccs]
                        tot = sum(percs)
                        for cc, pc in zip(ccs, percs):
                            nf.append(dict(PREF="1", DUPL=num, FORN=cod_f, LOJA="01", SERIE="1",
                                           DOC=num, CC=cc, VAL=round(valor * pc / tot, 2), RAT="S"))
                    else:  # item da NF sem CC
                        nf.append(dict(PREF="1", DUPL=num, FORN=cod_f, LOJA="01", SERIE="1",
                                       DOC=num, CC="", VAL=valor, RAT="N"))
                elif cenario == "mov":
                    reg.update(E5_CLIFOR="", E5_LOJA="", E5_CCD=rnd.choice(CTT)[0],
                               E5_BENEF="TARIFA BANCARIA", E5_NATUREZ="20901",
                               NATDESC="TARIFAS BANCARIAS", E2NAT="", E5_HISTOR="TARIFA DE MANUTENCAO")
                    reg["E5_VALOR"] = round(rnd.uniform(15, 400), 2)
                elif cenario == "mov_semcc":
                    reg.update(E5_CLIFOR="", E5_LOJA="", E5_BENEF="IOF / ENCARGOS",
                               E5_NATUREZ="20901", NATDESC="TARIFAS BANCARIAS", E2NAT="",
                               E5_HISTOR="IOF S/ OPERACAO")
                    reg["E5_VALOR"] = round(rnd.uniform(5, 300), 2)
                elif cenario == "folha":
                    reg.update(E5_PREFIXO="GPE", E5_NUMERO=num, E5_TIPO="FOL", E2ORIG="GPEM670",
                               E5_CLIFOR="FOLHA", E5_LOJA="00", NOMEF="FOLHA DE PAGAMENTO",
                               E2NAT="20801", NATDESC="SALARIOS", E2HIST="FOLHA MENSAL")
                    reg["E5_VALOR"] = round(valor * 2.5, 2)
                elif cenario == "pa":
                    reg.update(E5_PREFIXO="PA", E5_NUMERO=num, E5_TIPO="PA", E5_TIPODOC="PA",
                               E2ORIG="FINA050", E2HIST="ADIANTAMENTO A FORNECEDOR")
                else:  # titulo manual sem CC
                    reg.update(E5_PREFIXO="MAN", E5_NUMERO=num, E5_TIPO="BOL", E2ORIG="FINA050",
                               E2HIST="TITULO MANUAL SEM CC")
                pag.append(reg)
        dia += dt.timedelta(days=1)
    return pd.DataFrame(pag), pd.DataFrame(nf)


def fetch_raw(inicio: dt.date, fim: dt.date) -> dict:
    pag, nf = _base()
    ini, fi = inicio.strftime("%Y%m%d"), fim.strftime("%Y%m%d")
    p = pag[(pag["E5_DATA"] >= ini) & (pag["E5_DATA"] <= fi)].reset_index(drop=True)
    chaves = set(zip(p["E5_PREFIXO"], p["E5_NUMERO"], p["E5_CLIFOR"], p["E5_LOJA"]))
    n = nf[[k in chaves for k in zip(nf["PREF"], nf["DUPL"], nf["FORN"], nf["LOJA"])]] if not nf.empty else nf
    ctt = pd.DataFrame(CTT, columns=["CTT_CUSTO", "CTT_DESC01"])
    return {"pagamentos": p, "cc_nf": n.reset_index(drop=True), "ctt": ctt, "erros": []}
