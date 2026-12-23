(() => {
    "use strict";

    document.querySelectorAll("select[data-credor-pesquisavel]").forEach((select) => {
        const id = select.id;
        const lista = document.createElement("datalist");
        lista.id = id + "_lista";
        const input = document.createElement("input");
        input.type = "search";
        input.id = id;
        input.setAttribute("list", lista.id);
        input.placeholder = "Digite o nome ou documento do credor";
        input.autocomplete = "off";
        input.required = select.required;
        input.style.width = "100%";
        input.style.maxWidth = "100%";
        const credores = new Map();

        Array.from(select.options).forEach((opcao) => {
            if (!opcao.value) return;
            const nome = opcao.textContent.trim();
            credores.set(nome, opcao.value);
            const item = document.createElement("option");
            item.value = nome;
            lista.appendChild(item);
            if (opcao.selected) input.value = nome;
        });

        const sincronizar = () => {
            const valor = input.value.trim();
            const credorId = credores.get(valor) || "";
            select.value = credorId;
            input.setCustomValidity(valor && !credorId
                ? "Selecione um credor da lista de cadastros." : "");
        };

        select.id = id + "_id";
        select.required = false;
        select.hidden = true;
        select.style.display = "none";
        select.before(input);
        select.after(lista);
        input.addEventListener("input", sincronizar);
        input.addEventListener("change", sincronizar);
        if (select.form) {
            select.form.addEventListener("submit", (event) => {
                sincronizar();
                if (!select.value) {
                    event.preventDefault();
                    input.reportValidity();
                }
            });
        }
        sincronizar();
    });
    document.querySelectorAll("form[data-cobrancas-financeiro]").forEach((form) => {
        const cobrancas = Array.from(form.querySelectorAll('input[name="numeros_cobranca"]:not(:disabled)'));
        if (!cobrancas.length) return;

        const validarSelecao = () => {
            const selecionada = cobrancas.some((campo) => campo.checked);
            cobrancas[0].setCustomValidity(selecionada ? "" : "Selecione ao menos um boleto para enviar.");
        };
        cobrancas.forEach((campo) => campo.addEventListener("change", validarSelecao));
        validarSelecao();
    });
})();
