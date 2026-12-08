# Bot de Faturas no Telegram (Gemini AI + Google Drive & Sheets)

Automação pessoal em Python para controle de faturas e contas mensais. O bot recebe comprovantes (PDFs bancários ou prints de tela) diretamente pelo Telegram, extrai os dados estruturados via **Gemini API**, arquiva o documento organizado no **Google Drive** e atualiza automaticamente a planilha de controle no **Google Sheets**.

## Funcionalidades
- **Leitura multimodal com IA (`ia_service.py`):** analisa imagens (JPG/PNG) e PDFs usando `google-genai` com saída estruturada via `Pydantic` e fallback automático entre modelos (`gemini-3.5-flash-lite`, `gemini-3.8-flash`, `gemini-3.6-flash`).
- **Classificação dinâmica:** lê em tempo real as contas cadastradas na aba do mês correspondente da planilha antes de consultar a IA.
- **Arquivamento e registro (`google_service.py`):** organiza os comprovantes em `Comprovantes Faturas / Ano / Mês` no Google Drive, marca o pagamento como concluído (`TRUE`), preenche valor, data real e insere um `=HYPERLINK` direto para o arquivo.
- **Fluxo interativo e privado (`bot.py`):** restrito ao `ALLOWED_USER_ID` do operador, com botões inline no Telegram para confirmar, cancelar ou trocar a conta antes de gravar qualquer dado.
- **Execução contínua:** preparado para rodar em segundo plano no Linux via `systemd` (`--user`), com transporte HTTP configurado para priorizar IPv4.

## Tecnologias
- Python 3.14
- `python-telegram-bot`
- `google-genai` + `pydantic`
- Google Drive API v3 + Google Sheets API (`gspread`, OAuth 2.0)
- `python-dotenv`

## Como configurar localmente
1. Clone o repositório e crie um ambiente virtual:
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
