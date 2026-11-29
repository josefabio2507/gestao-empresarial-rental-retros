import os


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "chave-local-desenvolvimento")
    APP_TEST_ENV_LABEL = os.getenv("APP_TEST_ENV_LABEL", "").strip()

    DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

    if DATABASE_URL and DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

    SQLALCHEMY_DATABASE_URI = DATABASE_URL or "sqlite:///app.db"

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    PEDIDO_TICKET_ENABLED = os.getenv("PEDIDO_TICKET_ENABLED", "true").strip().lower() == "true"
    PEDIDO_TICKET_UPLOAD_ENABLED = os.getenv("PEDIDO_TICKET_UPLOAD_ENABLED", "false").strip().lower() == "true"
    PEDIDO_TICKET_SIMULATION = os.getenv("PEDIDO_TICKET_SIMULATION", "false").strip().lower() == "true"
    PEDIDO_TICKET_PORTAL_URL = os.getenv("PEDIDO_TICKET_PORTAL_URL", "https://beneficios.ticket.com.br/").strip()
    PEDIDO_TICKET_PORTAL_LOGIN = os.getenv("PEDIDO_TICKET_PORTAL_LOGIN", "").strip()
    PEDIDO_TICKET_PORTAL_PASSWORD = os.getenv("PEDIDO_TICKET_PORTAL_PASSWORD", "")
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
    }
    AUTO_MIGRATE_ON_START = os.getenv(
        "AUTO_MIGRATE_ON_START",
        "true" if SQLALCHEMY_DATABASE_URI.startswith("postgresql://") else "false",
    ).lower() == "true"
    AUTO_SEED_MODULES_ON_START = os.getenv(
        "AUTO_SEED_MODULES_ON_START",
        "true" if SQLALCHEMY_DATABASE_URI.startswith("postgresql://") else "false",
    ).lower() == "true"
    AUTO_SEED_SUPRIMENTOS_UNIDADES_ON_START = os.getenv(
        "AUTO_SEED_SUPRIMENTOS_UNIDADES_ON_START",
        "true" if SQLALCHEMY_DATABASE_URI.startswith("postgresql://") else "false",
    ).lower() == "true"
    AUTO_SEED_SUPRIMENTOS_ITENS_ON_START = os.getenv(
        "AUTO_SEED_SUPRIMENTOS_ITENS_ON_START",
        "true" if SQLALCHEMY_DATABASE_URI.startswith("postgresql://") else "false",
    ).lower() == "true"
    AUTO_SEED_SUPRIMENTOS_ITENS_NAO_ESTOCAVEIS_ON_START = os.getenv(
        "AUTO_SEED_SUPRIMENTOS_ITENS_NAO_ESTOCAVEIS_ON_START",
        "false",
    ).lower() == "true"
    AUTO_SEED_OPERACAO_VEICULOS_ON_START = os.getenv(
        "AUTO_SEED_OPERACAO_VEICULOS_ON_START",
        "true" if SQLALCHEMY_DATABASE_URI.startswith("postgresql://") else "false",
    ).lower() == "true"

    MAIL_SERVER = os.getenv("MAIL_SERVER")
    MAIL_PORT = int(os.getenv("MAIL_PORT", "587"))
    MAIL_USE_TLS = os.getenv("MAIL_USE_TLS", "true").lower() == "true"
    MAIL_USE_SSL = os.getenv("MAIL_USE_SSL", "false").lower() == "true"
    MAIL_USERNAME = os.getenv("MAIL_USERNAME")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD")
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", MAIL_USERNAME)
    BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:5000").rstrip("/")
    BR_MOBILIDADE_ARQUIVO_ENCODING = os.getenv(
        "BR_MOBILIDADE_ARQUIVO_ENCODING",
        "cp1252",
    ).strip() or "cp1252"
    CITY_TRANSPORTES_ARQUIVO_ENCODING = os.getenv(
        "CITY_TRANSPORTES_ARQUIVO_ENCODING",
        "cp1252",
    ).strip() or "cp1252"
    CITY_TRANSPORTES_PORTAL_URL = os.getenv(
        "CITY_TRANSPORTES_PORTAL_URL",
        "https://webclient.citymais.com.br/wfm_Home.aspx",
    ).strip()
    CITY_TRANSPORTES_TIPO_DOCUMENTO = os.getenv(
        "CITY_TRANSPORTES_TIPO_DOCUMENTO",
        "CNPJ",
    ).strip().upper()
    CITY_TRANSPORTES_DOCUMENTO = os.getenv("CITY_TRANSPORTES_DOCUMENTO", "").strip()
    CITY_TRANSPORTES_SENHA = os.getenv("CITY_TRANSPORTES_SENHA", "")
    CITY_TRANSPORTES_HEADLESS = os.getenv("CITY_TRANSPORTES_HEADLESS", "true").lower() == "true"
    CITY_TRANSPORTES_TIMEOUT_MS = int(
        os.getenv("CITY_TRANSPORTES_TIMEOUT_MS", "20000")
    )
    CITY_TRANSPORTES_BROWSER_EXECUTABLE_PATH = os.getenv(
        "CITY_TRANSPORTES_BROWSER_EXECUTABLE_PATH",
        "",
    ).strip()
    BR_MOBILIDADE_PORTAL_URL = os.getenv(
        "BR_MOBILIDADE_PORTAL_URL",
        "https://portalvt.brmobilidadebs.com.br/wfm_default.aspx",
    ).strip()
    BR_MOBILIDADE_LOGIN = os.getenv("BR_MOBILIDADE_LOGIN", "").strip()
    BR_MOBILIDADE_SENHA = os.getenv("BR_MOBILIDADE_SENHA", "")
    BR_MOBILIDADE_HEADLESS = os.getenv(
        "BR_MOBILIDADE_HEADLESS",
        "true",
    ).lower() == "true"
    BR_MOBILIDADE_TIMEOUT_MS = int(
        os.getenv("BR_MOBILIDADE_TIMEOUT_MS", "30000")
    )
    BR_MOBILIDADE_BROWSER_EXECUTABLE_PATH = os.getenv(
        "BR_MOBILIDADE_BROWSER_EXECUTABLE_PATH",
        "",
    ).strip()
    BR_MOBILIDADE_AMBIENTE = os.getenv(
        "BR_MOBILIDADE_AMBIENTE",
        "producao" if SQLALCHEMY_DATABASE_URI.startswith("postgresql://") else "local",
    ).strip().lower()
    BR_MOBILIDADE_INTEGRACAO_ATIVA = os.getenv(
        "BR_MOBILIDADE_INTEGRACAO_ATIVA",
        "false",
    ).lower() == "true"
    BR_MOBILIDADE_EXECUCAO_SINCRONA = os.getenv(
        "BR_MOBILIDADE_EXECUCAO_SINCRONA",
        "false" if SQLALCHEMY_DATABASE_URI.startswith("postgresql://") else "true",
    ).lower() == "true"
    OUTLOOK_CLASSIC_EMAIL_ENABLED = os.getenv("OUTLOOK_CLASSIC_EMAIL_ENABLED", "auto").lower()
    RECUPERACAO_SENHA_EXPIRACAO_MINUTOS = int(
        os.getenv("RECUPERACAO_SENHA_EXPIRACAO_MINUTOS", "60")
    )

    GOOGLE_DRIVE_HOLERITES_FOLDER_ID = os.getenv(
        "GOOGLE_DRIVE_HOLERITES_FOLDER_ID",
        "",
    ).strip()
    GOOGLE_DRIVE_EVIDENCIAS_OC_FOLDER_ID = os.getenv(
        "GOOGLE_DRIVE_EVIDENCIAS_OC_FOLDER_ID",
        "",
    ).strip()
    GOOGLE_DRIVE_CUPONS_ABASTECIMENTO_FOLDER_ID = os.getenv(
        "GOOGLE_DRIVE_CUPONS_ABASTECIMENTO_FOLDER_ID",
        "",
    ).strip()
    GOOGLE_SERVICE_ACCOUNT_JSON = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    GOOGLE_SERVICE_ACCOUNT_FILE = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "").strip()
    GOOGLE_OAUTH_CLIENT_ID = os.getenv("GOOGLE_OAUTH_CLIENT_ID", os.getenv("GOOGLE_CLIENT_ID", "")).strip()
    GOOGLE_OAUTH_CLIENT_SECRET = os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", os.getenv("GOOGLE_CLIENT_SECRET", "")).strip()
    GOOGLE_OAUTH_REFRESH_TOKEN = os.getenv("GOOGLE_OAUTH_REFRESH_TOKEN", os.getenv("GOOGLE_REFRESH_TOKEN", "")).strip()
    GOOGLE_OAUTH_TOKEN_URI = os.getenv("GOOGLE_OAUTH_TOKEN_URI", "").strip()

    FISCAL_XML_DIR = os.getenv(
        "FISCAL_XML_DIR",
        r"G:\Meu Drive\App Rental Retros\XMLs",
    ).strip()
    FISCAL_DANFE_DIR = os.getenv(
        "FISCAL_DANFE_DIR",
        r"G:\Meu Drive\App Rental Retros\DANFs",
    ).strip()
    FISCAL_CERTIFICADOS_DIR = os.getenv(
        "FISCAL_CERTIFICADOS_DIR",
        os.path.join("instance", "fiscal", "certificados"),
    ).strip()
    FISCAL_CERTIFICADO_CRYPTO_KEY = os.getenv("FISCAL_CERTIFICADO_CRYPTO_KEY", "").strip()
    FISCAL_SEFAZ_UF = os.getenv("FISCAL_SEFAZ_UF", "SP").strip().lower()
    FISCAL_SEFAZ_HOMOLOGACAO = os.getenv("FISCAL_SEFAZ_HOMOLOGACAO", "false").lower() == "true"
    FISCAL_SEFAZ_CNPJ_AUTOMATICO = os.getenv(
        "FISCAL_SEFAZ_CNPJ_AUTOMATICO",
        "08026664000131",
    ).strip()
    FISCAL_CONSULTA_AUTOMATICA_ENABLED = os.getenv(
        "FISCAL_CONSULTA_AUTOMATICA_ENABLED",
        "true" if SQLALCHEMY_DATABASE_URI.startswith("postgresql://") else "false",
    ).lower() == "true"
    FISCAL_CONSULTA_AUTOMATICA_INTERVALO_SEGUNDOS = int(
        os.getenv("FISCAL_CONSULTA_AUTOMATICA_INTERVALO_SEGUNDOS", "60")
    )
    FERIAS_ALERTAS_AUTOMATICOS_ENABLED = os.getenv("FERIAS_ALERTAS_AUTOMATICOS_ENABLED", "false").lower() == "true"
    FERIAS_ALERTAS_INTERVALO_SEGUNDOS = int(os.getenv("FERIAS_ALERTAS_INTERVALO_SEGUNDOS", "86400"))
    FISCAL_CONSULTA_AUTOMATICA_MARGEM_MINUTOS = int(
        os.getenv("FISCAL_CONSULTA_AUTOMATICA_MARGEM_MINUTOS", "5")
    )
    FISCAL_SEFAZ_MAX_LOTES_POR_CICLO = int(
        os.getenv("FISCAL_SEFAZ_MAX_LOTES_POR_CICLO", "50")
    )
    FISCAL_SEFAZ_RECEPCAO_EVENTO_URL = os.getenv(
        "FISCAL_SEFAZ_RECEPCAO_EVENTO_URL",
        "",
    ).strip()
