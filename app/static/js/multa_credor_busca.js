(() => {
    "use strict";

    const normalizar = (texto) => texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();

    document.querySelectorAll("select[data-credor-pesquisavel]").forEach((select) => {
        const id = select.id;
        const credores = Array.from(select.options).filter((opcao) => opcao.value).map((opcao) => ({
            id: opcao.value, nome: opcao.textContent.trim(), busca: normalizar(opcao.textContent)
        }));
        const wrapper = document.createElement("div");
        wrapper.className = "multa-credor-busca";
        const input = document.createElement("input");
        input.id = id;
        input.type = "search";
        input.placeholder = "Digite para filtrar por nome ou documento";
        input.autocomplete = "off";
        input.required = select.required;
        input.setAttribute("role", "combobox");
        input.setAttribute("aria-autocomplete", "list");
        input.setAttribute("aria-expanded", "false");
        input.setAttribute("aria-controls", id + "_resultados");

        const painel = document.createElement("div");
        painel.className = "multa-credor-painel";
        painel.hidden = true;
        const lista = document.createElement("ul");
        lista.id = id + "_resultados";
        lista.setAttribute("role", "listbox");
        lista.setAttribute("aria-label", "Credores encontrados");
        const aviso = document.createElement("div");
        aviso.className = "multa-credor-aviso";
        aviso.setAttribute("role", "status");
        painel.append(lista, aviso);
        wrapper.append(input, painel);
        select.before(wrapper);
        select.id = id + "_id";
        select.required = false;
        select.hidden = true;
        select.style.display = "none";

        let resultados = [];
        let ativo = -1;
        const atual = credores.find((credor) => credor.id === select.value);
        if (atual) input.value = atual.nome;

        const fechar = () => {
            painel.hidden = true;
            input.setAttribute("aria-expanded", "false");
            input.removeAttribute("aria-activedescendant");
            ativo = -1;
        };
        const escolher = (credor) => {
            select.value = credor.id;
            input.value = credor.nome;
            input.setCustomValidity("");
            fechar();
        };
        const destacar = (indice) => {
            ativo = indice;
            Array.from(lista.children).forEach((item, i) => {
                item.setAttribute("aria-selected", String(i === indice));
                item.classList.toggle("ativo", i === indice);
            });
            if (indice >= 0) {
                input.setAttribute("aria-activedescendant", lista.children[indice].id);
                lista.children[indice].scrollIntoView({block: "nearest"});
            } else {
                input.removeAttribute("aria-activedescendant");
            }
        };
        const filtrar = () => {
            const termo = normalizar(input.value);
            const partes = termo.split(/\s+/).filter(Boolean);
            const encontrados = credores.filter((credor) => partes.every((parte) => {
                if (/^[0-9.\/-]+$/.test(parte)) return credor.busca.replace(/\D/g, "").includes(parte.replace(/\D/g, ""));
                return credor.busca.includes(parte);
            }));
            resultados = encontrados.slice(0, 80);
            lista.replaceChildren();
            ativo = -1;
            input.removeAttribute("aria-activedescendant");
            resultados.forEach((credor, indice) => {
                const item = document.createElement("li");
                item.id = id + "_opcao_" + indice;
                item.setAttribute("role", "option");
                item.setAttribute("aria-selected", "false");
                item.textContent = credor.nome;
                item.addEventListener("pointerdown", (event) => event.preventDefault());
                item.addEventListener("click", () => escolher(credor));
                lista.appendChild(item);
            });
            aviso.textContent = encontrados.length === 0 ? "Nenhum credor encontrado."
                : encontrados.length > resultados.length ? "Exibindo 80 resultados. Refine a pesquisa."
                : encontrados.length + " credor(es) encontrado(s).";
            painel.hidden = false;
            input.setAttribute("aria-expanded", "true");
        };
        input.addEventListener("focus", () => { filtrar(); if (select.value) input.select(); });
        input.addEventListener("input", () => {
            select.value = "";
            input.setCustomValidity(input.value.trim() ? "Selecione um credor da lista." : "");
            filtrar();
        });
        input.addEventListener("keydown", (event) => {
            if (event.key === "Escape") { fechar(); return; }
            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
                event.preventDefault();
                if (painel.hidden) filtrar();
                if (!resultados.length) return;
                const proximo = event.key === "ArrowDown" ? Math.min(ativo + 1, resultados.length - 1)
                    : Math.max(ativo - 1, 0);
                destacar(proximo);
            } else if (event.key === "Enter" && !painel.hidden) {
                event.preventDefault();
                if (ativo >= 0) escolher(resultados[ativo]);
            }
        });
        wrapper.addEventListener("focusout", (event) => {
            if (!wrapper.contains(event.relatedTarget)) fechar();
        });
        if (select.form) select.form.addEventListener("submit", (event) => {
            if (!select.value) {
                event.preventDefault();
                input.setCustomValidity("Selecione um credor da lista.");
                input.reportValidity();
            }
        });
    });

    document.querySelectorAll("form[data-cobrancas-financeiro]").forEach((form) => {
        const cobrancas = Array.from(form.querySelectorAll('input[name="numeros_cobranca"]:not(:disabled)'));
        if (!cobrancas.length) return;
        const validarSelecao = () => cobrancas[0].setCustomValidity(cobrancas.some((campo) => campo.checked)
            ? "" : "Selecione ao menos um boleto para enviar.");
        cobrancas.forEach((campo) => campo.addEventListener("change", validarSelecao));
        validarSelecao();
    });
})();
