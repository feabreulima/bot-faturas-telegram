# Política de Privacidade — Bot Faturas Telegram

Este aplicativo (**Bot Faturas**) é uma ferramenta de automação pessoal de código aberto desenvolvida para uso privado do seu próprio operador.

## Dados acessados
- **Telegram:** Recebe imagens e PDFs de comprovantes enviados exclusivamente pelo usuário autorizado via `ALLOWED_USER_ID`.
- **Google Drive e Google Planilhas:** Salva os comprovantes enviados na conta Google do próprio operador e registra os valores extraídos na planilha pessoal configurada.
- **Gemini API:** Envia temporariamente o arquivo do comprovante para extração estruturada de valor, data e estabelecimento.

## Armazenamento e compartilhamento
Nenhum dado é vendido, compartilhado com terceiros ou armazenado em servidores externos além das APIs oficiais utilizadas pelo próprio dono da conta. Os arquivos temporários são excluídos localmente logo após o processamento.
