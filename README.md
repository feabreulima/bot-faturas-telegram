# Bot de Faturas no Telegram (Gemini AI + Google Drive & Sheets)

Automação pessoal em Python para controle financeiro mensal. O bot recebe comprovantes de pagamento (PDFs bancários ou prints de tela) pelo Telegram, extrai os dados estruturados via **Gemini API**, arquiva o documento organizado no **Google Drive** e atualiza a planilha de controle no **Google Sheets**.

## Fluxo da Arquitetura

1. **Recepção segura (`bot.py`):** Bot privado travado por `ALLOWED_USER_ID`, aceitando fotos comprimidas e documentos (PDF/PNG/JPG).
2. **Leitura dinâmica da planilha (`google_service.py`):** Consulta em tempo real as contas cadastradas na aba do mês correspondente antes de classificar o documento (novas linhas adicionadas na planilha passam a ser reconhecidas sem alterar o código).
3. **Extração estruturada (`ia_service.py`):** Envia o arquivo multimodal para a Gemini API usando `Pydantic` (`response_schema`) para garantir retorno JSON tipado, com fallback automático entre modelos (`gemini-3.5-flash-lite` → `gemini-3.8-flash` → `gemini-3.6-flash`).
4. **Confirmação humana (Inline Keyboards):** Antes de gravar qualquer dado, exibe os valores extraídos no Telegram com botões para **Confirmar e Salvar**, **Trocar Conta** ou **Cancelar**.
5. **Persistência organizada (`google_service.py`):** Cria a hierarquia `Comprovantes Faturas / Ano / Mês` no Google Drive, renomeia o arquivo no padrão `AAAA-MM-DD_Conta_R$Valor.ext` e atualiza a linha da planilha com valor, status pago (`TRUE`), data real e fórmula `=HYPERLINK`.

## Demonstração

**1. Análise multimodal e confirmação interativa no Telegram**

<p align="center">
  <img src="https://github.com/user-attachments/assets/ec8d3064-5433-407f-b61a-de6f7d48405a" alt="Bot do Telegram exibindo comprovante analisado pela Gemini API com botões de confirmação" width="560" />
</p>

**2. Lançamento automático no Google Sheets com link direto para o Google Drive**

![Planilha no Google Sheets atualizada automaticamente com valor, data, checkbox e hiperlink para o comprovante no Drive](https://github.com/user-attachments/assets/d457a7d9-d784-4933-af3a-ba78f9ec537a)

## Stack Utilizada

- **Linguagem:** Python 3.14
- **IA Generativa:** `google-genai` + `pydantic` (Structured Outputs)
- **Mensageria:** `python-telegram-bot` (assíncrono, com transporte `httpx` forçado para IPv4)
- **Integrações Google:** Google Drive API v3 & Google Sheets API (`gspread`, OAuth 2.0)
- **Infraestrutura local:** Arch Linux + `systemd` (`--user` service)

## Estrutura do Projeto

```text
├── bot.py               # Entrypoint do bot Telegram e fluxo de botões interativos
├── ia_service.py        # Cliente Gemini, prompt contextualizado e fallback de modelos
├── google_service.py    # Autenticação OAuth 2.0, upload no Drive e escrita no Sheets
├── requirements.txt     # Dependências do projeto
├── .env.example         # Modelo das variáveis de ambiente necessárias
└── PRIVACY.md           # Declaração de privacidade para uso pessoal via OAuth
```

## Configuração e Execução

### 1. Ambiente e dependências
```bash
git clone https://github.com/feabreulima/bot-faturas-telegram.git
cd bot-faturas-telegram
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
