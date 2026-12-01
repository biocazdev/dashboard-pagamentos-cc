# ============================================================
# RASTREABILIDADE DE ACESSOS — PORTAL
# ============================================================
# Registra quem acessa o portal e os dashboards (login, falhas e
# aberturas de dashboard), gravando em acessos.xlsx localmente.
# Em nuvem (Streamlit Cloud) o arquivo é sincronizado com o
# repositório privado via API_TOKEN.

import base64
import csv
import io
import random
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import openpyxl
import streamlit as st

from auth import _esta_na_nuvem

COLUNAS_ACESSOS = ["id", "data_hora", "usuario", "nome", "tipo", "detalhe", "area"]

TIPO_ROTULO = {
    "login": "Login",
    "login_falho": "Login falho",
    "dashboard": "Abertura de dashboard",
    "dashboard_login": "Login no dashboard",
}

FUSO_BR = ZoneInfo("America/Sao_Paulo")
FORMATO_DATA_HORA = "%d-%m-%Y %H:%M:%S"
FORMATO_ANTIGO = "%Y-%m-%d %H:%M:%S"
FORMATOS_DATA_HORA = (FORMATO_DATA_HORA, FORMATO_ANTIGO)


def _agora_br() -> datetime:
    """Retorna a data/hora atual no fuso horário de Brasília."""
    return datetime.now(FUSO_BR)


def _chave_ordenacao(reg: dict) -> datetime:
    """Converte data_hora para datetime aceitando o formato atual
    (dd-mm-aaaa hh:mm:ss) e o antigo (aaaa-mm-dd hh:mm:ss), para que a
    ordenação continue correta mesmo com registros antigos."""
    texto = str(reg.get("data_hora", "")).strip()
    for fmt in FORMATOS_DATA_HORA:
        try:
            return datetime.strptime(texto, fmt)
        except ValueError:
            continue
    return datetime.min

REPO = "biocazdev/Dash-GPE"
_GITHUB_URL = "https://api.github.com/repos/{REPO}/contents/acessos.xlsx".format(REPO=REPO)
_GITHUB_HEADERS = {"Accept": "application/vnd.github.v3+json"}


def _caminho_excel() -> Path:
    return Path(__file__).resolve().parent / "acessos.xlsx"


def _github_headers():
    # Usa o esquema "Bearer": funciona com PAT clássico e fine-grained.
    return {**_GITHUB_HEADERS, "Authorization": f"Bearer {st.secrets['API_TOKEN']}"}


def _excel_para_bytes(registros: list[dict]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Acessos"
    ws.append(COLUNAS_ACESSOS)
    for r in registros:
        ws.append([r.get(col) for col in COLUNAS_ACESSOS])
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def _bytes_para_excel(dados: bytes) -> list[dict]:
    wb = openpyxl.load_workbook(io.BytesIO(dados))
    ws = wb.active
    registros = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row[0] is None:
            continue
        reg = dict(zip(COLUNAS_ACESSOS, row))
        reg.setdefault("nome", "")
        reg.setdefault("area", "")
        registros.append(reg)
    wb.close()
    return registros


def _excel_ler() -> list[dict]:
    caminho = _caminho_excel()
    if not caminho.is_file():
        return []
    return _bytes_para_excel(caminho.read_bytes())


def _excel_salvar(registros: list[dict]) -> None:
    caminho = _caminho_excel()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(_excel_para_bytes(registros))


def _github_ler() -> list[dict]:
    import requests
    resp = requests.get(_GITHUB_URL, headers=_github_headers())
    if resp.status_code == 404:
        return []
    resp.raise_for_status()
    return _bytes_para_excel(base64.b64decode(resp.json()["content"]))


def _github_salvar(registros: list[dict]) -> None:
    import requests
    headers = _github_headers()
    for _tentativa in range(3):
        get_resp = requests.get(_GITHUB_URL, headers=headers)
        sha = get_resp.json().get("sha") if get_resp.status_code == 200 else None
        conteudo = base64.b64encode(_excel_para_bytes(registros)).decode()
        data = {
            "message": "Atualizar acessos.xlsx [Portal]",
            "content": conteudo,
            "branch": "main",
        }
        if sha:
            data["sha"] = sha
        resp = requests.put(_GITHUB_URL, headers=headers, json=data)
        if resp.status_code in (200, 201):
            return
        # Conflito de escrita (portal e GPE podem sincronizar juntos): relê e
        # tenta novamente com o sha mais recente.
        if resp.status_code in (409, 422):
            continue
        resp.raise_for_status()
    resp.raise_for_status()


# --- Registro de acessos ---


def _novo_registro(usuario: str, nome: str, tipo: str, detalhe: str, area: str) -> dict:
    agora = _agora_br()
    return {
        "id": int(agora.timestamp() * 1000) + random.randint(0, 999),
        "data_hora": agora.strftime(FORMATO_DATA_HORA),
        "usuario": (usuario or "—").strip(),
        "nome": (nome or "").strip(),
        "tipo": tipo,
        "detalhe": (detalhe or "").strip(),
        "area": (area or "").strip(),
    }


def registrar_acesso(
    usuario: str, nome: str, tipo: str, detalhe: str, area: str = ""
) -> None:
    """Registra um acesso (login, login_falho ou abertura de dashboard)."""
    reg = _novo_registro(usuario, nome, tipo, detalhe, area)
    if _esta_na_nuvem():
        pendentes = st.session_state.setdefault("_acessos_pendentes", [])
        pendentes.append(reg)
    else:
        registros = _excel_ler()
        registros.append(reg)
        _excel_salvar(registros)


def registrar_acesso_imediato(
    usuario: str, nome: str, tipo: str, detalhe: str, area: str = ""
) -> None:
    """Registra um acesso e, na nuvem, envia imediatamente para o GitHub.

    Usado pelos dashboards (ex.: GPE) para que o login no dashboard já fique
    visível na rastreabilidade do portal sem depender do botão de sincronizar.
    """
    registrar_acesso(usuario, nome, tipo, detalhe, area)
    if _esta_na_nuvem():
        sincronizar_acessos()


def _regs_atuais() -> list[dict]:
    """Retorna todos os registros (GitHub + pendentes na nuvem; arquivo local)."""
    if _esta_na_nuvem():
        try:
            registros = _github_ler()
        except Exception:
            registros = []
        registros = registros + st.session_state.get("_acessos_pendentes", [])
        return sorted(registros, key=_chave_ordenacao)
    return sorted(_excel_ler(), key=_chave_ordenacao)


def listar_acessos() -> list[dict]:
    """Lista os acessos registrados (mais recentes primeiro)."""
    return list(reversed(_regs_atuais()))


def sincronizar_acessos() -> bool:
    """Envia os acessos pendentes para o GitHub (nuvem). Retorna True em caso de sucesso."""
    if not _esta_na_nuvem():
        return True
    pendentes = st.session_state.get("_acessos_pendentes", [])
    if not pendentes:
        return True
    try:
        try:
            registros = _github_ler()
        except Exception:
            registros = []
        registros.extend(pendentes)
        _github_salvar(registros)
        st.session_state["_acessos_pendentes"] = []
        return True
    except Exception:
        return False


def acessos_para_csv(registros: list[dict]) -> str:
    buffer = io.StringIO()
    escritor = csv.DictWriter(buffer, fieldnames=COLUNAS_ACESSOS)
    escritor.writeheader()
    for r in registros:
        escritor.writerow({col: r.get(col, "") for col in COLUNAS_ACESSOS})
    return buffer.getvalue()
