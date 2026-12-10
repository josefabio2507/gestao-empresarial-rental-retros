import calendar
import hashlib
import re
import json
import os
import platform
import secrets
import unicodedata
from io import BytesIO
from flask import current_app
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.services.email_service import enviar_email, smtp_configurado
from app.utils.datas import agora_brasil
from app.models import (
    CentroCusto,
    FinanceiroCartaoCredito,
    FinanceiroContaPagarTitulo,
    Departamento,
    Equipe,
    Modulo,
    NivelAcesso,
    OperacaoVeiculoEquipamento,
    PermissaoUsuarioModulo,
    SuprimentosAlcadaAprovacao,
    SuprimentosCategoriaItem,
    SuprimentosComprador,
    SuprimentosFornecedor,
    SuprimentosFornecedorItem,
    SuprimentosItem,
    SuprimentosCotacao,
    SuprimentosCotacaoProposta,
    SuprimentosRequisicaoCompra,
    SuprimentosRequisicaoCompraItem,
    SuprimentosOrdemCompra,
    SuprimentosOrdemCompraItem,
    SuprimentosOrdemCompraParcela,
    SuprimentosMovimentacaoEstoque,
    SuprimentosRecebimentoCompra,
    SuprimentosRecebimentoCompraItem,
    SuprimentosOrdemCompraItemEvidencia,
    SuprimentosUnidadeMedida,
    Usuario,
)

# Preservar o restante do arquivo conforme a revisao remota; patch substitui apenas a funcao alvo.
