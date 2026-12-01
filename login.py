"""
login.py
--------
Tela de login do dashboard - mesmo padrao do Dashboard de Compras
(dashboard-suplly): mesmos usuarios e senhas (usuarios.xlsx no repositorio
privado biocazdev/Dash-GPE, lido com o segredo API_TOKEN no Streamlit Cloud;
localmente, usuarios.xlsx nesta pasta) e registro de acessos no portal.
"""

from __future__ import annotations

import base64
import os

import streamlit as st

import acessos
from auth import autenticar_usuario, cadastrar_usuario, inicializar_banco, listar_usuarios

DETALHE = "Financeiro — Pagamentos por Centro de Custo"
AREA = "financeiro"


def _garantir_admin() -> None:
    """Cria um administrador SO se nao houver nenhum e se ADMIN_USER /
    ADMIN_PASSWORD estiverem nos Secrets (sem senha padrao fixa)."""
    try:
        if any(u["administrador"] for u in listar_usuarios()):
            return
        usuario = st.secrets.get("ADMIN_USER", "")
        senha = st.secrets.get("ADMIN_PASSWORD", "")
    except Exception:
        return
    if usuario and senha:
        try:
            cadastrar_usuario(nome="Administrador", usuario=usuario, senha=senha, administrador=True)
        except ValueError:
            pass


def _tela_login(logo_path: str) -> None:
    st.markdown(
        """
        <style>
            .titulo-login { text-align: center; color: #0C1B7D; font-size: 30px; font-weight: 700;
                            margin-top: 10px; margin-bottom: 4px; }
            .subtitulo-login { text-align: center; color: #6B7280; font-size: 15px; margin-bottom: 24px; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    if os.path.exists(logo_path):
        with open(logo_path, "rb") as f:
            dados = base64.b64encode(f.read()).decode()
        st.markdown(
            f'<div style="text-align:center; margin: 12px 0 4px 0;">'
            f'<img src="data:image/png;base64,{dados}" width="300px" style="max-width:100%; height:auto;"/></div>',
            unsafe_allow_html=True,
        )
    st.markdown(
        '<div class="titulo-login">💸 Acesso ao Dashboard de Pagamentos por Centro de Custo</div>'
        '<div class="subtitulo-login">Informe seu usuário e sua senha para continuar.</div>',
        unsafe_allow_html=True,
    )
    _, col, _ = st.columns([1, 2.2, 1])
    with col:
        with st.form("formulario_login"):
            usuario = st.text_input("Usuário", placeholder="Digite seu usuário")
            senha = st.text_input("Senha", type="password", placeholder="Digite sua senha")
            entrar = st.form_submit_button("Entrar", width="stretch")
        if entrar:
            dados = autenticar_usuario(usuario=usuario, senha=senha)
            if dados is None:
                acessos.registrar_acesso_imediato(usuario=usuario, nome="", tipo="login_falho",
                                                  detalhe=DETALHE, area=AREA)
                st.error("Usuário ou senha inválidos, ou acesso ainda não liberado.")
                return
            acessos.registrar_acesso_imediato(usuario=dados["usuario"], nome=dados["nome"],
                                              tipo="dashboard_login", detalhe=DETALHE, area=AREA)
            st.session_state.update(
                autenticado=True, usuario_id=dados["id"], usuario=dados["usuario"],
                nome_usuario=dados["nome"], administrador=dados["administrador"],
                trocar_senha_pendente=bool(dados.get("trocar_senha", False)),
            )
            st.rerun()


def exigir_login(logo_path: str) -> None:
    """Chame logo apos st.set_page_config: para o app ate o usuario entrar."""
    inicializar_banco()
    _garantir_admin()
    if not st.session_state.get("autenticado", False):
        _tela_login(logo_path)
        st.stop()
    if st.session_state.get("trocar_senha_pendente", False):
        st.warning("Você entrou com uma senha provisória. Altere sua senha no portal de dashboards para continuar.")
        st.stop()


def botao_sair() -> None:
    """Nome do usuario + botao Sair (usar dentro do st.sidebar)."""
    st.caption(f"👤 {st.session_state.get('nome_usuario', '')}")
    if st.button("Sair", width="stretch", key="botao_sair"):
        acessos.sincronizar_acessos()
        st.session_state.clear()
        st.rerun()
