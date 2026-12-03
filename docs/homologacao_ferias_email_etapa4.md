# Homologação controlada — Avisos de férias

**Etapa:** 4 — homologação controlada  
**Data:** 03/12/2026  
**Deploy base verificado:** commit `c969c718e70bd968979bae13c485a39979edba1a`  
**Ambiente de produção:** serviço `apprentalretros` no Render

## Evidências verificadas

- A migration `feriasemail001` foi aplicada em produção; a tabela `ferias_email_notificacoes` existe no PostgreSQL.
- A chave `FERIAS_EMAIL_AUTOMATICO_ENABLED` não foi ativada nem alterada; o envio automático permanece desligado.
- Os testes automatizados usam registros fictícios e substituem o transporte SMTP por um mock; nenhum e-mail real foi enviado.
- Validado o assunto com o nome do colaborador e o corpo com matrícula, período aquisitivo, período de gozo, último dia, retorno previsto e aviso de mensagem automática.
- Validado envio isolado por colaborador, mesmo para término na mesma data.
- Validado filtro de aprovação e cancelamento.
- Validado bloqueio de reenvio após nova execução e registro de falha sem reenvio automático incerto.
- Não há alteração nos demais módulos nem envio de mensagem na homologação.

## Resultado

Homologação automatizada aprovada. A ativação final depende da configuração dos destinatários no Render e da habilitação da chave na Etapa 5. O primeiro envio deverá ser conferido com Gerência, RH e Segurança do Trabalho.
