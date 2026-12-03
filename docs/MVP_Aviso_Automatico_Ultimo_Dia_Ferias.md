# MVP - Aviso automático do último dia de férias

## Objetivo
Enviar automaticamente e-mails à Gerência, ao RH e à Segurança do Trabalho no último dia das férias de cada colaborador.

## Escopo funcional
- Considerar férias aprovadas e não canceladas, usando `fim_ferias` como último dia.
- Enviar uma mensagem individual por colaborador/período, com nome, matrícula, período aquisitivo, período de gozo, último dia e data prevista de retorno (dia seguinte).
- Mesmo que vários colaboradores terminem as férias no mesmo dia, cada um recebe seu próprio e-mail.
- Não enviar ao colaborador nesta versão.
- Evitar duplicidades após retries, reinicializações ou múltiplas instâncias; registrar sucesso/falha.

## Fora do MVP
- Lembretes antes do fim das férias.
- Confirmação de retorno, alteração automática de status ou integração com calendário.
- E-mail ao colaborador.

## Etapas

### Etapa 1 — Regras e preparação
- Destinatários: Gerência, RH e Segurança do Trabalho, em um e-mail conjunto por colaborador. Os endereços específicos serão mantidos apenas como variável segura no Render, nunca codificados ou publicados no repositório.
- Horário: 08:00 no fuso `America/Sao_Paulo`, no próprio último dia.
- Elegibilidade: `aprovacao_status = aprovada` e `status != cancelada`; férias com status operacional concluída também são elegíveis se aprovadas e terminarem hoje.
- Assunto: `Aviso: último dia de férias - {nome do colaborador}`.
- Corpo profissional e resumido: nome, matrícula, período aquisitivo, período de gozo; informar que a data final é o último dia de férias e a data prevista de retorno; encerrar com: “Esta é uma mensagem automática. Não é necessário responder.”
- Manter `FERIAS_EMAIL_AUTOMATICO_ENABLED=false` até concluir a homologação.
- Proteger processamento concorrente entre instâncias Render e manter registro persistente por período para impedir duplicidade. Definir a menor migration necessária na implementação.
- Destinatários informados pelo usuário, mantidos fora do repositório.
- Entrega: regras e destinatários definidos.
- GitHub/Render: PR, validação, merge e deploy com a automação desligada.

### Etapa 2 — Envio do e-mail
- Reutilizar o SMTP existente.
- Implementar o assunto e corpo padronizados definidos acima.
- Configurar destinatários, horário e ativação por variáveis de ambiente; não gravar credenciais no código.
- Validar em ambiente controlado antes de qualquer envio aos endereços reais.
- GitHub/Render: PR, merge e deploy; manter automação desligada.

### Etapa 3 — Agendamento e prevenção de duplicidade
- Integrar ao scheduler de férias, executando a partir das 08:00 no fuso de São Paulo.
- Implementar registro persistente e processamento seguro com múltiplas instâncias.
- Registrar sucesso/falha e impedir reenvio automático do mesmo período. Como o SMTP pode retornar erro depois de aceitar uma mensagem, falhas ficam para conferência manual; não há repetição automática de resultado incerto.
- Validar férias aprovadas, canceladas, pendentes e já notificadas.
- Migration cria a tabela de controle idempotente e é aplicada no deploy.
- GitHub/Render: PR, validação, merge e deploy com flag desligada.

### Etapa 4 — Homologação controlada
- Validar mensagem, destinatários configuráveis, horário, fuso, regras de elegibilidade, envio individual, duplicidade, reinício e falha SMTP.
- Usar dados fictícios e SMTP simulado; nenhum teste é enviado aos destinatários reais.
- Registrar evidências e checklist.
- GitHub/Render: PR, validação, merge e deploy da etapa.

### Etapa 5 — Ativação e acompanhamento em produção
- Configurar destinatários como variável de ambiente no Render e ativar após homologação.
- Acompanhar logs e primeiro envio; confirmar recebimento.
- Documentar desativação e recuperação.
- GitHub/Render: PR final, merge, deploy e confirmação da operação.

## Critérios de aceite
1. Aviso individual no último dia correto para cada período aprovado e não cancelado.
2. Assunto contém o nome do colaborador.
3. Corpo contém matrícula, período aquisitivo, período de gozo, indicação de último dia, retorno previsto e aviso de mensagem automática sem necessidade de resposta.
4. Vários colaboradores com término no mesmo dia recebem mensagens separadas.
5. Não há duplicidade após múltiplas execuções ou reinício.
6. Falhas são registradas e não geram reenvio automático incerto; novas tentativas exigem conferência manual.
7. Flag desativa a automação sem afetar o módulo de férias ou outros módulos.
8. Logs e configuração não expõem credenciais SMTP.

## Variáveis de ambiente previstas
- `FERIAS_EMAIL_AUTOMATICO_ENABLED` — inicia como `false`.
- `FERIAS_EMAIL_DESTINATARIOS` — endereços de Gerência, RH e Segurança do Trabalho configurados como segredo no Render.
- Horário configurado no código como 08:00, fuso `America/Sao_Paulo`.
- Reutilizar `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS`, `MAIL_USE_SSL`, `MAIL_USERNAME`, `MAIL_PASSWORD` e `MAIL_DEFAULT_SENDER`.

## Ciclo obrigatório por etapa
Validar em ambiente apropriado, revisar diff e migration, abrir/atualizar PR no GitHub, fazer merge após validação e acompanhar deploy no Render. Uma etapa só se conclui após confirmação de deploy e verificação de produção. Se o deploy falhar, corrigir antes de avançar.
