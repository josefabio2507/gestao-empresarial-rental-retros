import logging
import re
from datetime import date

from sqlalchemy import func, or_
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models import Cargo, Colaborador, Equipe, Usuario
from app.utils.mascaras_lgpd import (
    MENSAGEM_TELEFONE_INVALIDO,
    formatar_cpf_completo,
    formatar_telefone_completo,
    normalizar_telefone_brasil,
)


_CAMPO_NAO_INFORMADO = object()

logger = logging.getLogger(__name__)

FUNCOES_COLABORADOR = (
    "CHEFE DE BOLETIM",
    "ENCARREGADO",
    "SUPERVISOR",
)


def limpar_numeros(valor):
    if not valor:
        return ""

    return re.sub(r"\D", "", valor)


def limpar_cpf(cpf):
    return limpar_numeros(cpf)


def limpar_telefone(telefone):
    return limpar_numeros(telefone)


def formatar_cpf(cpf):
    return formatar_cpf_completo(cpf)


def formatar_telefone(telefone):
    return formatar_telefone_completo(telefone)


def normalizar_email(email):
    return email.strip().lower() if email else ""


def normalizar_data_nascimento(valor):
    if not valor:
        return None, ""
    try:
        nascimento = date.fromisoformat(str(valor))
    except (TypeError, ValueError):
        return None, "Informe uma data de nascimento válida."
    if nascimento > date.today():
        return None, "A data de nascimento não pode estar no futuro."
    return nascimento, ""


def normalizar_equipe_id(equipe_id):
    if equipe_id is None or isinstance(equipe_id, bool):
        return None

    try:
        return int(equipe_id)
    except (TypeError, ValueError):
        return None


def buscar_equipes_ativas():
    return (
        Equipe.query
        .filter_by(ativo=True)
        .order_by(Equipe.nome.asc())
        .all()
    )


def buscar_cargos_ativos():
    return (
        Cargo.query
        .filter_by(ativo=True)
        .order_by(Cargo.nome.asc())
        .all()
    )


def cargo_ativo_por_nome(nome):
    nome = nome.strip() if nome else ""

    if not nome:
        return None

    return (
        Cargo.query
        .filter(
            Cargo.ativo.is_(True),
            func.lower(func.trim(Cargo.nome)) == nome.lower(),
        )
        .first()
    )


def buscar_colaborador_por_id(colaborador_id):
    return Colaborador.query.get(colaborador_id)


def buscar_colaboradores(filtro_texto=None, equipe_id=None, status=None):
    query = Colaborador.query.join(Equipe)
    equipe_id = normalizar_equipe_id(equipe_id)

    if filtro_texto:
        filtro = filtro_texto.strip()
        filtro_numerico = limpar_numeros(filtro)

        condicoes = [
            Colaborador.nome.ilike(f"%{filtro}%"),
            Colaborador.matricula.ilike(f"%{filtro}%"),
        ]

        if filtro_numerico:
            condicoes.append(Colaborador.cpf.ilike(f"%{filtro_numerico}%"))

        query = query.filter(or_(*condicoes))

    if equipe_id:
        query = query.filter(Colaborador.equipe_id == equipe_id)

    if status == "ativo":
        query = query.filter(Colaborador.ativo.is_(True))
    elif status == "inativo":
        query = query.filter(Colaborador.ativo.is_(False))

    return query.order_by(Colaborador.nome.asc()).all()


def matricula_ja_existe(matricula, colaborador_id_ignorado=None):
    matricula = matricula.strip()

    query = Colaborador.query.filter_by(matricula=matricula)

    if colaborador_id_ignorado:
        query = query.filter(Colaborador.id != colaborador_id_ignorado)

    return query.first() is not None


def cpf_ja_existe(cpf, colaborador_id_ignorado=None):
    cpf = limpar_cpf(cpf)

    query = Colaborador.query.filter_by(cpf=cpf)

    if colaborador_id_ignorado:
        query = query.filter(Colaborador.id != colaborador_id_ignorado)

    return query.first() is not None


def validar_dados_colaborador(
    matricula,
    nome,
    cpf,
    equipe_id,
    telefone=None,
    email=None,
    colaborador_id_ignorado=None
):
    matricula = matricula.strip()
    nome = nome.strip()
    cpf_limpo = limpar_cpf(cpf)

    if not matricula:
        return False, "Matrícula é obrigatória."

    if len(matricula) > 40:
        return False, "Matrícula deve conter no máximo 40 caracteres."

    if matricula_ja_existe(matricula, colaborador_id_ignorado):
        return False, "Matrícula já cadastrada."

    if not nome:
        return False, "Nome é obrigatório."

    if len(nome) > 150:
        return False, "Nome deve conter no máximo 150 caracteres."

    if len(normalizar_email(email)) > 150:
        return False, "E-mail deve conter no máximo 150 caracteres."

    if not cpf_limpo:
        return False, "CPF é obrigatório."

    if len(cpf_limpo) != 11:
        return False, "CPF deve conter 11 números."

    if cpf_ja_existe(cpf_limpo, colaborador_id_ignorado):
        return False, "CPF já cadastrado."

    equipe_id_normalizado = normalizar_equipe_id(equipe_id)

    if equipe_id_normalizado is None:
        return False, "Equipe é obrigatória."

    equipe = Equipe.query.filter_by(
        id=equipe_id_normalizado,
        ativo=True,
    ).first()

    if not equipe:
        return False, "Equipe inválida ou inativa."

    try:
        normalizar_telefone_brasil(telefone)
    except ValueError:
        return False, MENSAGEM_TELEFONE_INVALIDO

    return True, ""


def criar_colaborador(
    matricula,
    nome,
    cpf,
    email,
    telefone,
    cargo,
    funcao,
    equipe_id,
    vale_transporte_optante=False,
    ativo=True,
    data_nascimento=None
):
    equipe_id = normalizar_equipe_id(equipe_id)
    data_nascimento, erro_data = normalizar_data_nascimento(data_nascimento)
    if erro_data:
        return False, erro_data

    valido, mensagem = validar_dados_colaborador(
        matricula=matricula,
        nome=nome,
        cpf=cpf,
        equipe_id=equipe_id,
        telefone=telefone,
        email=email,
    )

    if not valido:
        return False, mensagem

    cargo_selecionado = cargo_ativo_por_nome(cargo)
    funcao_normalizada = (funcao or "").strip().upper()
    if funcao_normalizada and funcao_normalizada not in FUNCOES_COLABORADOR:
        return False, "Função inválida."

    if cargo and not cargo_selecionado:
        return False, "Cargo inválido ou inativo."

    colaborador = Colaborador(
        matricula=matricula.strip(),
        nome=nome.strip(),
        cpf=limpar_cpf(cpf),
        data_nascimento=data_nascimento,
        email=normalizar_email(email),
        telefone=normalizar_telefone_brasil(telefone),
        cargo=cargo_selecionado.nome if cargo_selecionado else "",
        funcao=funcao_normalizada or None,
        equipe_id=equipe_id,
        vale_transporte_optante=bool(vale_transporte_optante),
        ativo=ativo,
    )

    try:
        db.session.add(colaborador)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception("Falha de banco de dados ao criar colaborador.")
        return (
            False,
            "Não foi possível salvar o colaborador. "
            "Revise os dados e tente novamente.",
        )

    return True, "Colaborador criado com sucesso."


def atualizar_colaborador(
    colaborador,
    matricula,
    nome,
    cpf,
    email,
    telefone,
    cargo,
    funcao,
    equipe_id,
    vale_transporte_optante=False,
    ativo=True,
    data_nascimento=_CAMPO_NAO_INFORMADO
):
    equipe_id = normalizar_equipe_id(equipe_id)
    if data_nascimento is _CAMPO_NAO_INFORMADO:
        data_nascimento = colaborador.data_nascimento
    else:
        data_nascimento, erro_data = normalizar_data_nascimento(data_nascimento)
        if erro_data:
            return False, erro_data

    valido, mensagem = validar_dados_colaborador(
        matricula=matricula,
        nome=nome,
        cpf=cpf,
        equipe_id=equipe_id,
        telefone=telefone,
        email=email,
        colaborador_id_ignorado=colaborador.id,
    )

    if not valido:
        return False, mensagem

    cargo_normalizado = cargo.strip() if cargo else ""
    funcao_normalizada = (funcao or "").strip().upper()
    if funcao_normalizada and funcao_normalizada not in FUNCOES_COLABORADOR:
        return False, "Função inválida."
    cargo_selecionado = cargo_ativo_por_nome(cargo_normalizado)
    cargo_historico_mantido = (
        cargo_normalizado
        and colaborador.cargo
        and cargo_normalizado.casefold() == colaborador.cargo.strip().casefold()
    )

    if cargo_normalizado and not cargo_selecionado and not cargo_historico_mantido:
        return False, "Cargo inválido ou inativo."

    colaborador.matricula = matricula.strip()
    colaborador.nome = nome.strip()
    colaborador.cpf = limpar_cpf(cpf)
    colaborador.data_nascimento = data_nascimento
    colaborador.email = normalizar_email(email)
    colaborador.telefone = normalizar_telefone_brasil(telefone)
    colaborador.cargo = (
        cargo_selecionado.nome if cargo_selecionado else cargo_normalizado
    )
    colaborador.funcao = funcao_normalizada or None
    colaborador.equipe_id = equipe_id
    colaborador.vale_transporte_optante = bool(vale_transporte_optante)
    colaborador_ativo_anterior = colaborador.ativo
    colaborador.ativo = ativo

    if colaborador_ativo_anterior and not colaborador.ativo:
        inativar_usuarios_vinculados(colaborador)

    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception(
            "Falha de banco de dados ao atualizar colaborador id=%s.",
            colaborador.id,
        )
        return (
            False,
            "Não foi possível salvar as alterações. "
            "Revise os dados e tente novamente.",
        )

    return True, "Colaborador atualizado com sucesso."


def inativar_usuarios_vinculados(colaborador):
    usuarios_ativos = Usuario.query.filter(
        Usuario.colaborador_id == colaborador.id,
        Usuario.ativo.is_(True),
    ).all()

    for usuario in usuarios_ativos:
        usuario.ativo = False

    return len(usuarios_ativos)


def alterar_status_colaborador(colaborador):
    colaborador.ativo = not colaborador.ativo

    usuarios_inativados = 0

    if not colaborador.ativo:
        usuarios_inativados = inativar_usuarios_vinculados(colaborador)

    db.session.commit()

    if colaborador.ativo:
        return True, "Colaborador ativado com sucesso."

    if usuarios_inativados:
        return (
            True,
            "Colaborador inativado com sucesso. "
            f"{usuarios_inativados} usuário(s) vinculado(s) também foram inativados.",
        )

    return True, "Colaborador inativado com sucesso."
