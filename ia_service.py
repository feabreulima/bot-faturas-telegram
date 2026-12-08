import os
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
        description="Nome exato da conta da planilha (antes dos parênteses) ou 'Desconhecido'"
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
        description="Nome do mês por extenso em português com inicial maiúscula (ex: Março)"
    )
    confianca: str = Field(
        description="Nível de certeza da leitura: Alta, Media ou Baixa"
    )


def analisar_comprovante(
    caminho_arquivo: Path,
    mime_type: str,
    contas_disponiveis: list[str],
) -> DadosComprovante:
    bytes_arquivo = caminho_arquivo.read_bytes()

    lista_formatada = "\n".join(f"- {conta}" for conta in contas_disponiveis)
    prompt = f"""
    Analise este comprovante de pagamento (pode ser um PDF de banco ou um print de tela).
    Extraia os dados principais e compare o recebedor com a lista de contas da planilha abaixo:

    Contas cadastradas na planilha:
    {lista_formatada}

    Regras:
    - Se o pagamento for de um boleto pago pelo app do Bradesco (ex: CPFL, Sanasa, Condomínio),
      NÃO classifique como 'Bradesco (cartão visa neo)'. Classifique pelo recebedor real do boleto.
    - Só escolha 'Bradesco' se for pagamento de fatura do próprio cartão Bradesco.
    - Em 'estabelecimento_identificado', retorne EXATAMENTE o nome principal antes dos parênteses
      (ex: 'Luz/CPFL'). Se nenhuma conta da lista combinar, retorne 'Desconhecido'.
    """

    client = genai.Client(
        api_key=API_KEY,
        http_options=types.HttpOptions(
            timeout=30_000,
            retry_options=types.HttpRetryOptions(attempts=2),
        ),
    )

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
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

    return DadosComprovante.model_validate_json(response.text)
