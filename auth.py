import hashlib
import hmac
import secrets
from datetime import datetime
from pathlib import Path

import openpyxl
import streamlit as st


def _esta_na_nuvem() -> bool:
    """Retorna True se estiver no Streamlit Cloud com API_TOKEN configurado."""
    try:
        if hasattr(st, "secrets") and "API_TOKEN" in st.secrets:
            return True
    except Exception:
        pass
    return False


# --- Backend Excel (local) ---

def _caminho_excel() -> Path:
    """Retorna o caminho do arquivo Excel local de usuários."""
    return Path(__file__).parent / "usuarios.xlsx"


COLUNAS = [
    "id", "nome", "usuario", "senha_hash", "salt",
    "administrador", "ativo", "criado_em", "areas", "trocar_senha",
]
ITERACOES_HASH = 600_000  # Iterações do PBKDF2 para hash de senha


def _excel_ler() -> list[dict]:
    """Lê a lista de usuários do arquivo Excel local."""
    path = _caminho_excel()
    if not path.exists():
        return []
    wb = openpyxl.load_workbook(path)
    ws = wb.active
    usuarios = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row[0] is None:
            continue
        reg = dict(zip(COLUNAS, row))
        # Compatibilidade com arquivos antigos (sem as colunas "areas"/"trocar_senha").
        reg.setdefault("areas", "")
        reg.setdefault("trocar_senha", 0)
        usuarios.append(reg)
    wb.close()
    return usuarios


def _excel_salvar(usuarios: list[dict]) -> None:
    """Salva a lista de usuários no arquivo Excel local."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Usuarios"
    ws.append(COLUNAS)
    for u in usuarios:
        ws.append([u.get(col) for col in COLUNAS])
    wb.save(_caminho_excel())
    wb.close()


# --- Backend GitHub (nuvem) ---

REPO = "biocazdev/Dash-GPE"
_GITHUB_URL = f"https://api.github.com/repos/{REPO}/contents/usuarios.xlsx"
_GITHUB_HEADERS = {
    "Accept": "application/vnd.github.v3+json",
}


def _github_headers():
    """Monta os headers HTTP com autenticação via token do GitHub."""
    # Usa o esquema "Bearer": funciona com PAT clássico e fine-grained.
    return {**_GITHUB_HEADERS, "Authorization": f"Bearer {st.secrets['API_TOKEN']}"}


def _excel_para_bytes(usuarios: list[dict]) -> bytes:
    """Converte a lista de usuários em bytes de um arquivo Excel."""
    import io
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Usuarios"
    ws.append(COLUNAS)
    for u in usuarios:
        ws.append([u.get(col) for col in COLUNAS])
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def _bytes_para_excel(dados: bytes) -> list[dict]:
    """Converte bytes de um arquivo Excel de volta para lista de dicionários."""
    import io
    wb = openpyxl.load_workbook(io.BytesIO(dados))
    ws = wb.active
    usuarios = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row[0] is None:
            continue
        reg = dict(zip(COLUNAS, row))
        # Compatibilidade com arquivos antigos (sem as colunas "areas"/"trocar_senha").
        reg.setdefault("areas", "")
        reg.setdefault("trocar_senha", 0)
        usuarios.append(reg)
    wb.close()
    return usuarios


def _github_ler() -> list[dict]:
    """Baixa o usuarios.xlsx do repositório via GitHub API."""
    import requests
    resp = requests.get(_GITHUB_URL, headers=_github_headers())
    if resp.status_code == 404:
        return []
    if resp.status_code == 401:
        raise RuntimeError("Token GitHub inválido ou sem acesso ao repositório.")
    resp.raise_for_status()
    import base64
    conteudo = base64.b64decode(resp.json()["content"])
    return _bytes_para_excel(conteudo)


def _github_salvar(usuarios: list[dict]) -> None:
    """Envia o usuarios.xlsx para o repositório via GitHub API (cria ou atualiza)."""
    import requests, base64
    headers = _github_headers()
    get_resp = requests.get(_GITHUB_URL, headers=headers)
    if get_resp.status_code == 401:
        raise RuntimeError("Token GitHub inválido ou sem acesso ao repositório.")
    sha = get_resp.json().get("sha") if get_resp.status_code == 200 else None

    conteudo = base64.b64encode(_excel_para_bytes(usuarios)).decode()
    data = {
        "message": "Atualizar usuarios.xlsx [GPE]",
        "content": conteudo,
        "branch": "main",
    }
    if sha:
        data["sha"] = sha
    resp = requests.put(_GITHUB_URL, headers=headers, json=data)
    if resp.status_code in (401, 403, 404):
        raise RuntimeError(
            f"GitHub API retornou {resp.status_code}. "
            "Verifique se o token tem permissão de escrita (repo scope)."
        )
    resp.raise_for_status()


# --- Seleção automática do backend ---


def _proximo_id(usuarios: list[dict]) -> int:
    """Retorna o próximo ID disponível para um novo usuário."""
    if not usuarios:
        return 1
    return max(u["id"] for u in usuarios) + 1


# --- Funções públicas (mesma interface) ---


def inicializar_banco() -> None:
    """Garante que o arquivo de usuários exista (Excel local ou no repositório)."""
    if _esta_na_nuvem():
        try:
            _github_ler()
        except Exception:
            try:
                _github_salvar([])
            except Exception:
                # Sem acesso ao repositório (token inválido/expirado?): mantém o
                # app utilizável com uma base local temporária e avisa o admin.
                _excel_salvar([])
                st.warning(
                    "⚠️ Não foi possível sincronizar os usuários com o "
                    "repositório GitHub (o token `API_TOKEN` pode estar "
                    "inválido ou expirado). Verifique o segredo no Streamlit "
                    "Cloud. Enquanto isso, está sendo usada uma base local "
                    "temporária."
                )
    elif not _caminho_excel().exists():
        _excel_salvar([])


def gerar_hash_senha(senha: str, salt: str | None = None) -> tuple[str, str]:
    """Gera hash PBKDF2 da senha com salt aleatório ou fornecido."""
    if salt is None:
        salt = secrets.token_hex(32)
    senha_hash = hashlib.pbkdf2_hmac(
        "sha256", senha.encode("utf-8"),
        salt.encode("utf-8"), ITERACOES_HASH,
    ).hex()
    return senha_hash, salt


def _ler_usuarios() -> list[dict]:
    """Lê usuários do backend apropriado (GitHub na nuvem, Excel local)."""
    if _esta_na_nuvem():
        try:
            return _github_ler()
        except Exception:
            # GitHub indisponível/token inválido: usa a base local temporária.
            return _excel_ler()
    return _excel_ler()


def _salvar_usuarios(usuarios: list[dict]) -> None:
    """Salva usuários no backend apropriado (GitHub na nuvem, Excel local)."""
    if _esta_na_nuvem():
        try:
            _github_salvar(usuarios)
        except Exception:
            # GitHub indisponível/token inválido: salva na base local temporária.
            _excel_salvar(usuarios)
    else:
        _excel_salvar(usuarios)


def cadastrar_usuario(
    nome: str, usuario: str, senha: str,
    administrador: bool = False, trocar_senha: bool = False,
) -> None:
    """Cadastra um novo usuário com senha hasheada."""
    nome = nome.strip()
    usuario = usuario.strip().lower()
    if not nome:
        raise ValueError("Informe o nome do usuário.")
    if not usuario:
        raise ValueError("Informe o usuário de acesso.")
    if len(senha) < 6:
        raise ValueError("A senha precisa ter pelo menos 6 caracteres.")

    usuarios = _ler_usuarios()
    if any(u["usuario"] == usuario for u in usuarios):
        raise ValueError("Esse usuário já está cadastrado.")
    senha_hash, salt = gerar_hash_senha(senha)
    usuarios.append({
        "id": _proximo_id(usuarios),
        "nome": nome, "usuario": usuario,
        "senha_hash": senha_hash, "salt": salt,
        "administrador": int(administrador),
        "ativo": 1,
        "criado_em": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "trocar_senha": int(trocar_senha),
    })
    _salvar_usuarios(usuarios)


def autenticar_usuario(usuario: str, senha: str) -> dict | None:
    """Autentica um usuário comparando a senha informada com o hash armazenado."""
    usuario = usuario.strip().lower()
    usuarios = _ler_usuarios()
    for reg in usuarios:
        if reg["usuario"] == usuario:
            if not reg["ativo"]:
                return None
            senha_informada_hash, _ = gerar_hash_senha(senha, reg["salt"])
            if not hmac.compare_digest(senha_informada_hash, reg["senha_hash"]):
                return None
            return {
                "id": reg["id"], "nome": reg["nome"],
                "usuario": reg["usuario"],
                "administrador": bool(reg["administrador"]),
                "trocar_senha": bool(reg.get("trocar_senha", 0)),
            }
    return None


def listar_usuarios() -> list[dict]:
    """Retorna a lista de usuários ordenada por nome."""
    usuarios = _ler_usuarios()
    return sorted(usuarios, key=lambda u: u["nome"])


def alterar_status_usuario(usuario_id: int, ativo: bool) -> None:
    """Ativa ou desativa um usuário pelo ID."""
    usuarios = _ler_usuarios()
    for u in usuarios:
        if u["id"] == usuario_id:
            u["ativo"] = int(ativo)
            break
    _salvar_usuarios(usuarios)


def alterar_perfil_administrador(usuario_id: int, administrador: bool) -> None:
    """Concede ou remove privilégios de administrador de um usuário."""
    usuarios = _ler_usuarios()
    for u in usuarios:
        if u["id"] == usuario_id:
            u["administrador"] = int(administrador)
            break
    _salvar_usuarios(usuarios)


def redefinir_senha(
    usuario_id: int, nova_senha: str, trocar_senha: bool = False
) -> None:
    """Redefine a senha de um usuário com novo hash."""
    if len(nova_senha) < 6:
        raise ValueError("A nova senha precisa ter pelo menos 6 caracteres.")
    senha_hash, salt = gerar_hash_senha(nova_senha)
    usuarios = _ler_usuarios()
    for u in usuarios:
        if u["id"] == usuario_id:
            u["senha_hash"] = senha_hash
            u["salt"] = salt
            u["trocar_senha"] = int(trocar_senha)
            break
    _salvar_usuarios(usuarios)


def alterar_propria_senha(usuario_id: int, nova_senha: str) -> None:
    """Altera a própria senha e limpa a obrigatoriedade de troca."""
    if len(nova_senha) < 6:
        raise ValueError("A nova senha precisa ter pelo menos 6 caracteres.")
    senha_hash, salt = gerar_hash_senha(nova_senha)
    usuarios = _ler_usuarios()
    for u in usuarios:
        if u["id"] == usuario_id:
            u["senha_hash"] = senha_hash
            u["salt"] = salt
            u["trocar_senha"] = 0
            break
    _salvar_usuarios(usuarios)


def obter_areas_usuario(usuario: dict) -> list[str]:
    """Retorna a lista de áreas (setores) liberadas para o usuário."""
    texto = usuario.get("areas", "") or ""
    return [item.strip() for item in texto.split(",") if item.strip()]


def atualizar_areas_usuario(usuario_id: int, areas: list[str] | None) -> None:
    """Define as áreas (setores) que o usuário pode acessar."""
    areas_texto = ",".join(sorted(set(areas or [])))
    usuarios = _ler_usuarios()
    for u in usuarios:
        if u["id"] == usuario_id:
            u["areas"] = areas_texto
            break
    _salvar_usuarios(usuarios)
