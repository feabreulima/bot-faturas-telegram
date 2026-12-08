import os
import re
from datetime import datetime
from pathlib import Path

import gspread
from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

load_dotenv()

SPREADSHEET_ID = os.getenv("SPREADSHEET_ID")
if not SPREADSHEET_ID:
    raise ValueError("SPREADSHEET_ID não encontrado no arquivo .env")

SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/spreadsheets",
]

BASE_DIR = Path(__file__).parent
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE = BASE_DIR / "token.json"

MESES_PT = {
    1: "Janeiro",
    2: "Fevereiro",
    3: "Março",
    4: "Abril",
    5: "Maio",
    6: "Junho",
    7: "Julho",
    8: "Agosto",
    9: "Setembro",
    10: "Outubro",
    11: "Novembro",
    12: "Dezembro",
}


def autenticar_google() -> Credentials:
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CREDENTIALS_FILE.exists():
                raise FileNotFoundError("credentials.json não encontrado na raiz.")
            flow = InstalledAppFlow.from_client_secrets_file(
                str(CREDENTIALS_FILE), SCOPES
            )
            creds = flow.run_local_server(port=0)

        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")

    return creds


def listar_contas_aba(nome_aba: str | None = None) -> list[dict]:
    """Lê Estabelecimento (col B) e Tipo (col C) da aba informada (ou do mês atual)."""
    if not nome_aba:
        nome_aba = MESES_PT[datetime.now().month]

    creds = autenticar_google()
    sheets_client = gspread.authorize(creds)
    planilha = sheets_client.open_by_key(SPREADSHEET_ID)
    aba = planilha.worksheet(nome_aba)

    linhas = aba.get("A3:C50")
    contas = []
    for idx, linha in enumerate(linhas, start=3):
        col_a = linha[0].strip() if len(linha) > 0 else ""
        if "total" in col_a.lower():
            break

        estab = linha[1].strip() if len(linha) > 1 else ""
        tipo = linha[2].strip() if len(linha) > 2 else ""

        if estab:
            contas.append({
                "linha": idx,
                "estabelecimento": estab,
                "tipo": tipo,
                "rotulo_ia": f"{estab} ({tipo})" if tipo else estab,
            })

    return contas


def _obter_ou_criar_pasta(
    drive_service, nome_pasta: str, parent_id: str | None = None
) -> str:
    query = (
        f"name = '{nome_pasta}' "
        "and mimeType = 'application/vnd.google-apps.folder' "
        "and trashed = false"
    )
    query += f" and '{parent_id}' in parents" if parent_id else " and 'root' in parents"

    resposta = (
        drive_service.files()
        .list(q=query, spaces="drive", fields="files(id, name)")
        .execute()
    )
    arquivos = resposta.get("files", [])
    if arquivos:
        return arquivos[0]["id"]

    metadata = {
        "name": nome_pasta,
        "mimeType": "application/vnd.google-apps.folder",
    }
    if parent_id:
        metadata["parents"] = [parent_id]

    pasta = drive_service.files().create(body=metadata, fields="id").execute()
    return pasta["id"]


def _limpar_nome_arquivo(texto: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", texto).strip("-")


def _extrair_ano_e_mes(data_pagamento: str, mes_fallback: str) -> tuple[str, str]:
    """Extrai ano e garante o nome exato da aba em português a partir de DD/MM/AAAA."""
    partes = data_pagamento.strip().split("/")
    if len(partes) == 3 and partes[1].isdigit() and partes[2].isdigit():
        mes_num = int(partes[1])
        ano = partes[2]
        if 1 <= mes_num <= 12:
            return ano, MESES_PT[mes_num]
    return str(datetime.now().year), mes_fallback


def registrar_pagamento(
    caminho_arquivo: Path,
    mime_type: str,
    estabelecimento: str,
    valor: float,
    data_pagamento: str,
    mes_referencia: str,
) -> dict:
    """Sobe o comprovante no Google Drive e atualiza a linha da conta no Google Sheets."""
    creds = autenticar_google()
    drive_service = build("drive", "v3", credentials=creds)
    sheets_client = gspread.authorize(creds)

    ano_ref, mes_aba = _extrair_ano_e_mes(data_pagamento, mes_referencia)

    # 1. Abre a aba do mês e encontra a linha exata da conta
    planilha = sheets_client.open_by_key(SPREADSHEET_ID)
    aba = planilha.worksheet(mes_aba)

    coluna_b = aba.col_values(2)
    alvo = estabelecimento.strip().lower()
    linha_alvo = None
    for numero_linha, celula in enumerate(coluna_b, start=1):
        if celula.strip().lower() == alvo:
            linha_alvo = numero_linha
            break

    if not linha_alvo:
        raise ValueError(
            f"A conta '{estabelecimento}' não foi encontrada na coluna B da aba '{mes_aba}'."
        )

    # 2. Cria pastas no Drive: Comprovantes Faturas / Ano / Mês
    id_raiz = _obter_ou_criar_pasta(drive_service, "Comprovantes Faturas")
    id_ano = _obter_ou_criar_pasta(drive_service, ano_ref, parent_id=id_raiz)
    id_mes = _obter_ou_criar_pasta(drive_service, mes_aba, parent_id=id_ano)

    # 3. Nomeia o arquivo no padrão AAAA-MM-DD_Conta_R$Valor.ext
    partes_data = data_pagamento.split("/")
    data_iso = (
        f"{partes_data[2]}-{partes_data[1]}-{partes_data[0]}"
        if len(partes_data) == 3
        else datetime.now().strftime("%Y-%m-%d")
    )
    ext = caminho_arquivo.suffix or ".pdf"
    nome_drive = f"{data_iso}_{_limpar_nome_arquivo(estabelecimento)}_R${valor:.2f}{ext}"

    media = MediaFileUpload(str(caminho_arquivo), mimetype=mime_type, resumable=True)
    arquivo_drive = (
        drive_service.files()
        .create(
            body={"name": nome_drive, "parents": [id_mes]},
            media_body=media,
            fields="id, webViewLink",
        )
        .execute()
    )
    link_drive = arquivo_drive["webViewLink"]

    # 4. Atualiza Valor (D), Pago (E), Data Pagto (F) e Comprovante (G)
    formula_link = f'=HYPERLINK("{link_drive}"; "Abrir")'
    aba.update(
        values=[[valor, True, data_pagamento, formula_link]],
        range_name=f"D{linha_alvo}:G{linha_alvo}",
        value_input_option="USER_ENTERED",
    )

    return {
        "aba": mes_aba,
        "linha": linha_alvo,
        "link_drive": link_drive,
        "nome_drive": nome_drive,
    }
