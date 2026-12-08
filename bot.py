import httpx
from telegram.request import HTTPXRequest
import asyncio
import logging
import os
import tempfile
import uuid
from pathlib import Path

from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from google_service import (
    _extrair_ano_e_mes,
    listar_contas_aba,
    registrar_pagamento,
)
from ia_service import analisar_comprovante

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
ALLOWED_USER_ID_RAW = os.getenv("ALLOWED_USER_ID", "").strip()
ALLOWED_USER_ID = int(ALLOWED_USER_ID_RAW) if ALLOWED_USER_ID_RAW.isdigit() else None

if not TELEGRAM_TOKEN:
    raise ValueError("TELEGRAM_BOT_TOKEN não encontrado no arquivo .env")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

TMP_DIR = Path(tempfile.gettempdir()) / "bot_faturas_tmp"
TMP_DIR.mkdir(parents=True, exist_ok=True)


def _usuario_autorizado(update: Update) -> bool:
    if ALLOWED_USER_ID is None:
        return False
    user = update.effective_user
    return user is not None and user.id == ALLOWED_USER_ID


def _montar_resumo_e_teclado(tx_id: str, dados: dict) -> tuple[str, InlineKeyboardMarkup]:
    texto = (
        "📄 *Comprovante analisado*\n\n"
        f"• *Aba (Mês):* {dados['mes_aba']}\n"
        f"• *Conta na planilha:* {dados['estabelecimento']}\n"
        f"• *Recebedor lido:* {dados['recebedor']}\n"
        f"• *Valor:* R$ {dados['valor']:.2f}\n"
        f"• *Data:* {dados['data_pagamento']}\n"
        f"• *Confiança da IA:* {dados['confianca']}\n\n"
        "Deseja lançar na planilha e salvar no Drive?"
    )
    teclado = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Confirmar e Salvar", callback_data=f"confirm:{tx_id}"),
            InlineKeyboardButton("❌ Cancelar", callback_data=f"cancel:{tx_id}"),
        ],
        [
            InlineKeyboardButton("✏️ Trocar Conta", callback_data=f"choose:{tx_id}"),
        ],
    ])
    return texto, teclado


async def comando_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return

    if ALLOWED_USER_ID is None:
        await update.message.reply_text(
            f"👋 Olá, {user.first_name}!\n\n"
            f"Seu User ID do Telegram é: `{user.id}`\n\n"
            "Para liberar o bot com segurança, adicione esta linha no seu arquivo `.env` e reinicie o script:\n"
            f"`ALLOWED_USER_ID={user.id}`",
            parse_mode="Markdown",
        )
        return

    if not _usuario_autorizado(update):
        await update.message.reply_text("⛔ Bot privado. Acesso não autorizado.")
        return

    await update.message.reply_text(
        "✅ Bot de Faturas ativo!\n"
        "Envie um *print (imagem)* ou *PDF* de comprovante para eu analisar e lançar na planilha.",
        parse_mode="Markdown",
    )


async def processar_comprovante(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _usuario_autorizado(update):
        await update.message.reply_text(
            "⛔ Acesso bloqueado. Se você é o dono do bot, rode /start para configurar seu ALLOWED_USER_ID."
        )
        return

    mensagem = update.message
    if not mensagem:
        return

    # 1. Identifica se veio como foto comprimida (print) ou arquivo (PDF / imagem)
    if mensagem.photo:
        tg_file = await mensagem.photo[-1].get_file()
        extensao = ".jpg"
        mime_type = "image/jpeg"
    elif mensagem.document:
        doc = mensagem.document
        mime_type = doc.mime_type or ""
        extensao = Path(doc.file_name or "comprovante").suffix.lower()

        tipos_aceitos = {
            "application/pdf": ".pdf",
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/webp": ".webp",
        }
        if mime_type not in tipos_aceitos:
            await mensagem.reply_text("⚠️ Envie apenas arquivos PDF ou imagens (PNG/JPG).")
            return
        extensao = extensao or tipos_aceitos[mime_type]
        tg_file = await doc.get_file()
    else:
        return

    msg_status = await mensagem.reply_text("⏳ Baixando e analisando comprovante com IA...")

    tx_id = uuid.uuid4().hex[:8]
    caminho_tmp = TMP_DIR / f"{tx_id}{extensao}"

    try:
        await tg_file.download_to_drive(custom_path=str(caminho_tmp))

        # Lê as contas cadastradas na planilha antes de enviar para a IA
        contas = await asyncio.to_thread(listar_contas_aba)
        rotulos = [c["rotulo_ia"] for c in contas]

        resultado = await asyncio.to_thread(
            analisar_comprovante, caminho_tmp, mime_type, rotulos
        )

        _, mes_aba = _extrair_ano_e_mes(
            resultado.data_pagamento, resultado.mes_referencia
        )

        # Atualiza a lista de contas especificamente da aba do mês do comprovante
        contas_aba = await asyncio.to_thread(listar_contas_aba, mes_aba)

        dados_tx = {
            "arquivo": str(caminho_tmp),
            "mime_type": mime_type,
            "estabelecimento": resultado.estabelecimento_identificado,
            "recebedor": resultado.recebedor_no_documento,
            "valor": resultado.valor,
            "data_pagamento": resultado.data_pagamento,
            "mes_aba": mes_aba,
            "confianca": resultado.confianca,
            "contas_aba": contas_aba,
        }
        context.user_data[tx_id] = dados_tx

        texto, teclado = _montar_resumo_e_teclado(tx_id, dados_tx)
        await msg_status.edit_text(texto, reply_markup=teclado, parse_mode="Markdown")

    except Exception as erro:
        logger.exception("Erro ao processar comprovante")
        caminho_tmp.unlink(missing_ok=True)
        await msg_status.edit_text(f"❌ Erro ao analisar comprovante:\n`{erro}`", parse_mode="Markdown")


async def tratar_botoes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    await query.answer()

    if not _usuario_autorizado(update):
        await query.edit_message_text("⛔ Acesso não autorizado.")
        return

    partes = (query.data or "").split(":")
    acao = partes[0]
    tx_id = partes[1] if len(partes) > 1 else ""

    dados_tx = context.user_data.get(tx_id)
    if not dados_tx:
        await query.edit_message_text("⚠️ Esta solicitação expirou. Envie o comprovante novamente.")
        return

    caminho_tmp = Path(dados_tx["arquivo"])

    if acao == "cancel":
        caminho_tmp.unlink(missing_ok=True)
        context.user_data.pop(tx_id, None)
        await query.edit_message_text("🚫 Lançamento cancelado. Nenhum dado foi alterado.")
        return

    if acao == "choose":
        botoes = [
            [InlineKeyboardButton(c["estabelecimento"], callback_data=f"setacc:{tx_id}:{i}")]
            for i, c in enumerate(dados_tx["contas_aba"])
        ]
        botoes.append([InlineKeyboardButton("⬅️ Voltar", callback_data=f"back:{tx_id}")])
        await query.edit_message_text(
            f"Escolha a conta correta na aba *{dados_tx['mes_aba']}*:",
            reply_markup=InlineKeyboardMarkup(botoes),
            parse_mode="Markdown",
        )
        return

    if acao == "setacc" and len(partes) == 3:
        indice = int(partes[2])
        conta_escolhida = dados_tx["contas_aba"][indice]["estabelecimento"]
        dados_tx["estabelecimento"] = conta_escolhida
        texto, teclado = _montar_resumo_e_teclado(tx_id, dados_tx)
        await query.edit_message_text(texto, reply_markup=teclado, parse_mode="Markdown")
        return

    if acao == "back":
        texto, teclado = _montar_resumo_e_teclado(tx_id, dados_tx)
        await query.edit_message_text(texto, reply_markup=teclado, parse_mode="Markdown")
        return

    if acao == "confirm":
        if dados_tx["estabelecimento"].lower() == "desconhecido":
            await query.answer("Escolha uma conta antes de confirmar!", show_alert=True)
            return

        await query.edit_message_text("☁️ Salvando comprovante no Drive e atualizando a planilha...")

        try:
            res = await asyncio.to_thread(
                registrar_pagamento,
                caminho_tmp,
                dados_tx["mime_type"],
                dados_tx["estabelecimento"],
                dados_tx["valor"],
                dados_tx["data_pagamento"],
                dados_tx["mes_aba"],
            )
            await query.edit_message_text(
                "✅ *Pago e registrado com sucesso!*\n\n"
                f"• *Aba:* {res['aba']} (linha {res['linha']})\n"
                f"• *Conta:* {dados_tx['estabelecimento']}\n"
                f"• *Valor:* R$ {dados_tx['valor']:.2f}\n"
                f"• *Arquivo no Drive:* `{res['nome_drive']}`\n"
                f"• [Abrir comprovante no Drive]({res['link_drive']})",
                parse_mode="Markdown",
                disable_web_page_preview=True,
            )
        except Exception as erro:
            logger.exception("Erro ao gravar no Google")
            await query.edit_message_text(
                f"❌ Erro ao salvar no Google:\n`{erro}`",
                parse_mode="Markdown",
            )
        finally:
            caminho_tmp.unlink(missing_ok=True)
            context.user_data.pop(tx_id, None)


def _criar_request() -> HTTPXRequest:
    return HTTPXRequest(
        connect_timeout=20.0,
        read_timeout=20.0,
        write_timeout=20.0,
        httpx_kwargs={
            # Força conexão via IPv4 para evitar travamento em redes com IPv6 instável
            "transport": httpx.AsyncHTTPTransport(local_address="0.0.0.0")
        },
    )


def main() -> None:
    logger.info("Iniciando Bot de Faturas...")
    app = (
        ApplicationBuilder()
        .token(TELEGRAM_TOKEN)
        .request(_criar_request())
        .get_updates_request(_criar_request())
        .build()
    )

    app.add_handler(CommandHandler("start", comando_start))
    app.add_handler(
        MessageHandler(filters.PHOTO | filters.Document.ALL, processar_comprovante)
    )
    app.add_handler(CallbackQueryHandler(tratar_botoes))

    # Tenta reconectar até 5 vezes na inicialização caso a rede oscile
    app.run_polling(bootstrap_retries=5)


if __name__ == "__main__":
    main()
