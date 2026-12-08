import mimetypes
import os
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

# Permissões mínimas necessárias:
# - drive.file: permite criar pastas e subir arquivos criados por este app
# - spreadsheets: permite ler e editar suas planilhas do Google Sheets
SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/spreadsheets",
]

BASE_DIR = Path(__file__).parent
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE = BASE_DIR / "token.json"


def autenticar_google() -> Credentials:
    """Faz login via OAuth 2.0 na 1ª vez e reutiliza/renova o token.json depois."""
    creds = None

    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            print("Renovando token de acesso automaticamente...")
            creds.refresh(Request())
        else:
            if not CREDENTIALS_FILE.exists():
                raise FileNotFoundError(
                    "Arquivo credentials.json não encontrado na raiz do projeto."
                )
            print("Abrindo navegador para autorizar acesso ao Google Drive e Sheets...")
            flow = InstalledAppFlow.from_client_secrets_file(
                str(CREDENTIALS_FILE), SCOPES
            )
            creds = flow.run_local_server(port=0)

        # Salva o token para não precisar logar novamente nas próximas execuções
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
        print(f"Token salvo em {TOKEN_FILE.name}")

    return creds


def obter_ou_criar_pasta(drive_service, nome_pasta: str, parent_id: str | None = None) -> str:
    """Procura uma pasta no Drive pelo nome; se não existir, cria e devolve o ID."""
    query = (
        f"name = '{nome_pasta}' "
        "and mimeType = 'application/vnd.google-apps.folder' "
        "and trashed = false"
    )
    if parent_id:
        query += f" and '{parent_id}' in parents"
    else:
        query += " and 'root' in parents"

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
    print(f"Pasta criada no Drive: {nome_pasta}")
    return pasta["id"]


def upload_comprovante(
    drive_service, caminho_arquivo: Path, nome_destino: str, pasta_id: str
) -> str:
    """Envia o arquivo para a pasta escolhida no Drive e devolve o link de visualização."""
    mime_type, _ = mimetypes.guess_type(caminho_arquivo)
    mime_type = mime_type or "application/octet-stream"

    file_metadata = {
        "name": nome_destino,
        "parents": [pasta_id],
    }
    media = MediaFileUpload(str(caminho_arquivo), mimetype=mime_type, resumable=True)

    arquivo = (
        drive_service.files()
        .create(body=file_metadata, media_body=media, fields="id, webViewLink")
        .execute()
    )
    return arquivo["webViewLink"]


def encontrar_linha_conta(worksheet, nome_conta: str) -> int:
    """Lê a coluna B (Estabelecimento) e retorna o número da linha da conta."""
    coluna_b = worksheet.col_values(2)  # Coluna B = índice 2
    alvo = nome_conta.strip().lower()

    for numero_linha, valor_celula in enumerate(coluna_b, start=1):
        if valor_celula.strip().lower() == alvo:
            return numero_linha

    raise ValueError(
        f"Conta '{nome_conta}' não encontrada na coluna B da aba '{worksheet.title}'."
    )


def main():
    # Dados simulando exatamente o que a Etapa 2 (IA) extraiu do comprovante_teste.pdf
    arquivo_teste = BASE_DIR / "comprovante_teste.pdf"
    if not arquivo_teste.exists():
        raise FileNotFoundError("Coloque o comprovante_teste.pdf na pasta para testar.")

    estabelecimento = "Luz/CPFL"
    valor = 180.25
    data_pagamento = "23/03/2026"
    mes_referencia = "Março"
    ano_referencia = "2026"

    # 1. Autentica no Google
    creds = autenticar_google()
    drive_service = build("drive", "v3", credentials=creds)
    sheets_client = gspread.authorize(creds)

    # 2. Cria estrutura de pastas: Comprovantes Faturas / 2026 / Março
    id_raiz = obter_ou_criar_pasta(drive_service, "Comprovantes Faturas")
    id_ano = obter_ou_criar_pasta(drive_service, ano_referencia, parent_id=id_raiz)
    id_mes = obter_ou_criar_pasta(drive_service, mes_referencia, parent_id=id_ano)

    # 3. Sobe o PDF com nome limpo e organizado
    nome_drive = "2026-03-23_Luz-CPFL_R$180.25.pdf"
    print(f"Enviando '{arquivo_teste.name}' para o Google Drive...")
    link_drive = upload_comprovante(drive_service, arquivo_teste, nome_drive, id_mes)
    print(f"Upload concluído! Link: {link_drive}")

    # 4. Abre a planilha e localiza a aba do mês e a linha da conta
    planilha = sheets_client.open_by_key(SPREADSHEET_ID)
    aba = planilha.worksheet(mes_referencia)
    linha = encontrar_linha_conta(aba, estabelecimento)
    print(f"Conta '{estabelecimento}' encontrada na aba '{mes_referencia}', linha {linha}.")

    # 5. Atualiza as colunas D (Valor), E (Pago), F (Data Pagto) e G (Comprovante)
    formula_link = f'=HYPERLINK("{link_drive}"; "Abrir")'
    aba.update(
        values=[[valor, True, data_pagamento, formula_link]],
        range_name=f"D{linha}:G{linha}",
        value_input_option="USER_ENTERED",
    )
    print("Planilha atualizada com sucesso!")


if __name__ == "__main__":
    main()