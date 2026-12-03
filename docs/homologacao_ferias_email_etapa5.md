# Homologação da Etapa 5 — ativação dos avisos de férias

## Configuração de produção

O serviço Render `apprentalretros` utiliza estas variáveis para ativar o envio:

- `FERIAS_EMAIL_AUTOMATICO_ENABLED=true`
- `FERIAS_EMAIL_DESTINATARIOS`: endereços da Gerência, RH e Segurança do Trabalho aprovados para receber os avisos.

A configuração deve ser aplicada por merge seguro das variáveis, preservando as demais configurações do serviço. O agendador verifica os avisos periodicamente e processa os registros a partir das 08:00 no fuso de São Paulo. Cada colaborador elegível recebe mensagem individual com nome no assunto, período aquisitivo e período de gozo. O texto informa que é o último dia de férias e que a mensagem é automática, sem necessidade de resposta.

## Proteções e operação

- Avisos consideram somente férias aprovadas, não canceladas e que terminam na data local corrente.
- Uma chave única por registro de férias impede envio repetido em execuções seguintes.
- O estado de envio fica registrado no banco de dados.
- Falhas de envio ficam registradas para análise e não são reenviadas automaticamente, evitando duplicidade quando o resultado do SMTP é incerto.
- Para interromper novos avisos, defina `FERIAS_EMAIL_AUTOMATICO_ENABLED=false`; isso não remove o histórico nem altera os demais módulos.
- A validação automatizada usa SMTP simulado. Não são enviados e-mails reais como teste.

## Resultado

A etapa de ativação exige deploy de código já homologado e aplicação das duas variáveis acima no serviço Render. Confirmar o estado `live` do deploy após cada operação e conferir logs do serviço. A entrega real depende da configuração SMTP já utilizada pelo sistema.
