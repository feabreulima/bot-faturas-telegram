import mimetypes
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

load_dotenv()

API_KEY = os.getenv("GEMINI_API_KEY")
if not API_KEY:
    raise ValueError("Chave GEMINI_API_KEY não encontrada no arquivo .env")


class DadosComprovante(BaseModel):
    estabelecimento_identificado: str = Field(
        description="Nome da conta da planilha que mais combina com o comprovante (ou 'Desconhecido')"
    )
    recebedor_no_documento: str = Field(
        description="Nome da empresa, pessoa ou banco que recebeu o pagamento, como aparece no documento"
    )
    valor: float = Field(
        description="Valor pago em reais usando ponto decimal (ex: 408.00)"
    )
    data_pagamento: str = Field(
        description="Data em que o pagamento foi feito no formato DD/MM/AAAA"
    )
    mes_referencia: str = Field(
        description="Nome do mês por extenso em português com inicial maiúscula (ex: Dezembro)"
    )
    confianca: str = Field(
        description="Nivel de certeza da leitura: Alta, Media ou Baixa"
    )


CONTAS_DA_PLANILHA = [
    "Porto Seguro (Fatura Cartão)",
    "Itaú/Pão de açucar (itaucard)",
    "Mercado Pago (Fatura Cartão)",
    "Rico (Fatura Cartão)",
    "Bradesco (cartão visa neo)",
    "IPTU Apto. (Imposto / IPTU)",
    "Água/Sanasa (Conta de Consumo)",
    "Luz/CPFL (Conta de Consumo)",
    "Condomínio (Taxa Condominial)",
    "Internet (wjnet)",
    "Gás (comgas)",
    "IPTU São Domingos (Imposto / IPTU)",
    "Alimentação (Mercado / Variável)",
]


def analisar_comprovante(caminho_arquivo: str) -> DadosComprovante:
    arquivo = Path(caminho_arquivo)
    if not arquivo.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {arquivo}")

    mime_type, _ = mimetypes.guess_type(arquivo)
    if not mime_type:
        raise ValueError("Não foi possível identificar o tipo do arquivo (use .pdf, .png ou .jpg)")

    bytes_arquivo = arquivo.read_bytes()
    tamanho_kb = len(bytes_arquivo) / 1024
    print(f"Arquivo lido: {arquivo.name} ({tamanho_kb:.1f} KB, tipo {mime_type})")

    prompt = f"""
    Analise este comprovante de pagamento (pode ser um PDF de banco ou um print de tela).
    Extraia os dados principais e compare o recebedor com a lista de contas da planilha abaixo:

    Contas cadastradas na planilha:
    {chr(10).join(f"- {conta}" for conta in CONTAS_DA_PLANILHA)}

    Regras:
    - Se o pagamento for de um boleto pago pelo app do Bradesco (ex: CPFL, Sanasa, Condomínio),
      NÃO classifique como 'Bradesco (cartão visa neo)'. Classifique pelo recebedor real do boleto.
    - Só escolha 'Bradesco (cartão visa neo)' se for pagamento de fatura do próprio cartão Bradesco.
    - Em 'estabelecimento_identificado', retorne apenas o nome principal antes dos parênteses (ex: 'Luz/CPFL').
    """

    client = genai.Client(
        api_key=API_KEY,
        http_options=types.HttpOptions(
            timeout=30_000,  # 30 segundos por tentativa
            retry_options=types.HttpRetryOptions(attempts=2),
        ),
    )

    inicio = time.perf_counter()
    print("Enviando para o Gemini (aguarde até 30s)...")

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        # Se preferir testar o 3.8 depois, troque o model para "gemini-3.8-flash"
        # e adicione dentro do GenerateContentConfig:
        # thinking_config=types.ThinkingConfig(thinking_level="LOW"),
        contents=[
            types.Part.from_bytes(data=bytes_arquivo, mime_type=mime_type),
            prompt,
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=DadosComprovante,
            temperature=0,
        ),
    )

    duracao = time.perf_counter() - inicio
    print(f"Resposta recebida em {duracao:.2f}s!")
    return DadosComprovante.model_validate_json(response.text)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso correto: python teste_ia.py nome_do_arquivo.pdf")
        sys.exit(1)

    try:
        resultado = analisar_comprovante(sys.argv[1])
        print("\n--- Resultado estruturado ---")
        print(resultado.model_dump_json(indent=2))
    except Exception as erro:
        print(f"\n[ERRO]: {type(erro).__name__}: {erro}")