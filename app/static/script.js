let carrinho = [];
let freteSelecionadoValor = 0;
let produtoTemp = null;
let galeriaImagemAmpliada = null;
let imagemOrigemAmpliada = null;
let indiceImagemAmpliada = 0;
const CHAVE_DADOS_CHECKOUT = 'enixs-checkout-cliente';

function trocarImagemProduto(botao, imagemUrl) {
    const galeria = botao.closest('.product-gallery');
    const imagemPrincipal = galeria ? galeria.querySelector('.product-main-image') : null;
    if (!imagemPrincipal) return;
    const requisicao = Number(galeria.dataset.imageRequest || 0) + 1;
    galeria.dataset.imageRequest = requisicao;
    const imagemPreparada = new Image();
    imagemPreparada.src = imagemUrl;
    imagemPreparada.decode().then(() => {
        if (Number(galeria.dataset.imageRequest) === requisicao) imagemPrincipal.src = imagemUrl;
    }).catch(() => {
        if (Number(galeria.dataset.imageRequest) === requisicao) imagemPrincipal.src = imagemUrl;
    });
    if (botao.dataset.fullSrc) imagemPrincipal.dataset.fullSrc = botao.dataset.fullSrc;
    const miniaturas = Array.from(galeria.querySelectorAll('button[data-gallery-src]'));
    miniaturas.forEach(thumbnail => {
        thumbnail.classList.remove('active');
        thumbnail.setAttribute('aria-selected', 'false');
    });
    botao.classList.add('active');
    botao.setAttribute('aria-selected', 'true');
    galeria.dataset.activeImage = String(miniaturas.indexOf(botao));
}

function precarregarImagemGaleria(botao, direcao = 0) {
    const galeria = botao.closest('.product-gallery');
    if (!galeria) return;
    const miniaturas = Array.from(galeria.querySelectorAll('button[data-gallery-src]'));
    let alvo = botao;
    if (direcao) {
        const atual = miniaturas.findIndex(miniatura => miniatura.classList.contains('active'));
        alvo = miniaturas[(atual + direcao + miniaturas.length) % miniaturas.length];
    }
    if (!alvo || alvo.dataset.preloaded) return;
    alvo.dataset.preloaded = 'true';
    const imagem = new Image();
    imagem.src = alvo.dataset.gallerySrc;
}

function navegarGaleria(botao, direcao) {
    const galeria = botao.closest('.product-gallery');
    if (!galeria) return;
    const miniaturas = Array.from(galeria.querySelectorAll('button[data-gallery-src]'));
    const atual = miniaturas.findIndex(miniatura => miniatura.classList.contains('active'));
    const proximo = (atual + direcao + miniaturas.length) % miniaturas.length;
    const miniatura = miniaturas[proximo];
    trocarImagemProduto(miniatura, miniatura.dataset.gallerySrc);
}

function abrirImagemProduto(imagem) {
    const modal = document.getElementById('productImageViewer');
    const galeria = imagem.closest('.product-gallery');
    if (!modal || !imagem.dataset.fullSrc) return;

    galeriaImagemAmpliada = galeria;
    imagemOrigemAmpliada = imagem;
    const miniaturas = galeria ? Array.from(galeria.querySelectorAll('button[data-gallery-src]')) : [];
    indiceImagemAmpliada = Math.max(0, miniaturas.findIndex(miniatura => miniatura.classList.contains('active')));
    atualizarImagemAmpliada();
    modal.style.display = 'flex';
    modal.setAttribute('aria-hidden', 'false');
    document.body.classList.add('image-viewer-open');
    modal.querySelector('.image-viewer-close').focus();
}

function atualizarImagemAmpliada() {
    const modal = document.getElementById('productImageViewer');
    const imagem = document.getElementById('productImageViewerImage');
    const contador = document.getElementById('productImageViewerCounter');
    if (!modal || !imagem || !contador) return;

    const miniaturas = galeriaImagemAmpliada
        ? Array.from(galeriaImagemAmpliada.querySelectorAll('button[data-gallery-src]'))
        : [];
    const principal = galeriaImagemAmpliada?.querySelector('.product-main-image') || imagemOrigemAmpliada;
    const miniatura = miniaturas[indiceImagemAmpliada];
    imagem.src = miniatura?.dataset.fullSrc || principal?.dataset.fullSrc || '';
    imagem.alt = miniatura?.getAttribute('aria-label') || principal?.alt || '';
    contador.textContent = miniaturas.length > 1 ? `${indiceImagemAmpliada + 1} / ${miniaturas.length}` : '';
    modal.querySelector('.image-viewer-prev').hidden = miniaturas.length < 2;
    modal.querySelector('.image-viewer-next').hidden = miniaturas.length < 2;
}

function navegarImagemAmpliada(direcao) {
    if (!galeriaImagemAmpliada) return;
    const miniaturas = Array.from(galeriaImagemAmpliada.querySelectorAll('button[data-gallery-src]'));
    if (miniaturas.length < 2) return;

    indiceImagemAmpliada = (indiceImagemAmpliada + direcao + miniaturas.length) % miniaturas.length;
    const miniatura = miniaturas[indiceImagemAmpliada];
    trocarImagemProduto(miniatura, miniatura.dataset.gallerySrc);
    atualizarImagemAmpliada();
}

function fecharVisualizadorProduto(evento) {
    const modal = document.getElementById('productImageViewer');
    if (!modal || (evento && evento.target !== modal)) return;

    modal.style.display = 'none';
    modal.setAttribute('aria-hidden', 'true');
    document.body.classList.remove('image-viewer-open');
    imagemOrigemAmpliada?.focus();
    galeriaImagemAmpliada = null;
    imagemOrigemAmpliada = null;
}

document.addEventListener('keydown', evento => {
    if (evento.key === 'Escape' && document.getElementById('gradeModal')?.style.display === 'flex') {
        fecharModalGrade();
    }
    const modal = document.getElementById('productImageViewer');
    if (!modal || modal.getAttribute('aria-hidden') === 'true') return;

    if (evento.key === 'Escape') fecharVisualizadorProduto();
    if (evento.key === 'ArrowLeft') navegarImagemAmpliada(-1);
    if (evento.key === 'ArrowRight') navegarImagemAmpliada(1);
});

function inicializarGestosGaleria() {
    const permiteHover = window.matchMedia('(hover: hover) and (pointer: fine)');
    document.querySelectorAll('.product-gallery').forEach(galeria => {
        const imagem = galeria.querySelector('.product-main-image');
        const pontos = Array.from(galeria.querySelectorAll('button[data-gallery-src]'));
        if (!imagem || pontos.length < 2) return;

        if (permiteHover.matches) {
            imagem.addEventListener('mouseenter', () => {
                trocarImagemProduto(pontos[1], pontos[1].dataset.gallerySrc);
            });
            imagem.addEventListener('mouseleave', () => {
                if (!document.body.classList.contains('image-viewer-open')) {
                    trocarImagemProduto(pontos[0], pontos[0].dataset.gallerySrc);
                }
            });
            pontos.slice(1).forEach(ponto => {
                ponto.addEventListener('pointerenter', () => trocarImagemProduto(ponto, ponto.dataset.gallerySrc));
            });
        }

        let inicioToque = null;
        galeria.addEventListener('pointerdown', evento => {
            if (evento.pointerType === 'touch') inicioToque = { x: evento.clientX, y: evento.clientY };
        });
        galeria.addEventListener('pointerup', evento => {
            if (!inicioToque || evento.pointerType !== 'touch') return;
            const deltaX = evento.clientX - inicioToque.x;
            const deltaY = evento.clientY - inicioToque.y;
            inicioToque = null;
            if (Math.abs(deltaX) < 40 || Math.abs(deltaX) <= Math.abs(deltaY)) return;
            navegarGaleria(galeria, deltaX < 0 ? 1 : -1);
            galeria.dataset.swipedAt = String(Date.now());
        });
        galeria.addEventListener('pointercancel', () => { inicioToque = null; });
        galeria.addEventListener('click', evento => {
            if (evento.target.closest('.product-main-image') && Date.now() - Number(galeria.dataset.swipedAt || 0) < 500) {
                evento.preventDefault();
                evento.stopPropagation();
            }
        }, true);
    });
}

inicializarGestosGaleria();

// ==========================================
// FUNÇÕES DE ALERTAS (MODAL CUSTOMIZADO)
// ==========================================
function mostrarAviso(mensagem, titulo = "Aviso Fitness Club") {
    const modal = document.getElementById('customModal');
    const msgElement = document.getElementById('modalMensagem');
    const tituloElement = document.getElementById('modalTitulo');
    
    if (modal && msgElement && tituloElement) {
        tituloElement.innerText = titulo;
        msgElement.innerHTML = mensagem.replace(/\n/g, '<br>');
        modal.style.display = 'flex';
    } else {
        alert(mensagem);
    }
}

function fecharModalCustom() {
    const modal = document.getElementById('customModal');
    if (modal) modal.style.display = 'none';
}

// ==========================================
// FUNÇÕES DE AUTENTICAÇÃO E LOGIN
// ==========================================
function abrirAuthModal() {
    const modal = document.getElementById('authModal');
    if (modal) modal.style.display = 'flex';
}

function fecharAuthModal() {
    const modal = document.getElementById('authModal');
    if (modal) modal.style.display = 'none';
}

function alternarAbaAuth(aba) {
    const formLogin = document.getElementById('formLogin');
    const formCadastro = document.getElementById('formCadastro');
    const btnLogin = document.getElementById('tabLoginBtn');
    const btnCadastro = document.getElementById('tabCadastroBtn');

    if (aba === 'login') {
        formLogin.style.display = 'block';
        formCadastro.style.display = 'none';
        btnLogin.style.color = 'var(--brand-purple)';
        btnLogin.style.borderBottom = '2px solid var(--brand-purple)';
        btnCadastro.style.color = '#888';
        btnCadastro.style.borderBottom = 'none';
    } else {
        formLogin.style.display = 'none';
        formCadastro.style.display = 'block';
        btnCadastro.style.color = 'var(--brand-purple)';
        btnCadastro.style.borderBottom = '2px solid var(--brand-purple)';
        btnLogin.style.color = '#888';
        btnLogin.style.borderBottom = 'none';
    }
}

function fazerLogin() {
    const email = document.getElementById('loginEmail').value;
    const senha = document.getElementById('loginSenha').value;

    if (!email || !senha) {
        mostrarAviso("Preencha todos os campos para entrar.", "Atenção");
        return;
    }

    fetch('/api/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, senha })
    })
    .then(res => res.json())
    .then(data => {
        if (data.sucesso) {
            window.location.reload();
        } else {
            mostrarAviso(data.mensagem, "Erro no Login");
        }
    });
}

function fazerCadastro() {
    const nome = document.getElementById('cadNome').value;
    const email = document.getElementById('cadEmail').value;
    const whatsapp = document.getElementById('cadWhatsapp').value;
    const senha = document.getElementById('cadSenha').value;

    if (!nome || !email || !senha) {
        mostrarAviso("Preencha os campos obrigatórios para criar sua conta.", "Atenção");
        return;
    }

    fetch('/api/cadastro', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ nome, email, senha, whatsapp })
    })
    .then(res => res.json())
    .then(data => {
        if (data.sucesso) {
            window.location.reload();
        } else {
            mostrarAviso(data.mensagem, "Erro no Cadastro");
        }
    });
}

// ==========================================
// CARRINHO E GRADE DE TAMANHOS
// ==========================================
function tentarAbrirCarrinho() {
    toggleCarrinho();
}

function toggleCarrinho() {
    const drawer = document.getElementById('cartDrawer');
    const overlay = document.getElementById('cartOverlay');
    if (drawer && overlay) {
        drawer.classList.toggle('open');
        overlay.classList.toggle('open');
    }
}

function tamanhosDisponiveis(produto) {
    const ordemTamanhos = ['PP', 'P', 'M', 'G', 'GG', 'XG', 'XGG', 'XXG'];
    const tamanhos = new Map();
    (produto.variantes || []).forEach(variante => {
        (variante.tamanhos || []).forEach(tamanho => {
            const nome = String(tamanho.nome || '').toUpperCase();
            if (!nome) return;
            const atual = tamanhos.get(nome) || { nome, estoque: 0, precos: [] };
            atual.estoque += Number(tamanho.estoque) || 0;
            atual.precos.push(Number(tamanho.preco) || 0);
            tamanhos.set(nome, atual);
        });
    });
    return Array.from(tamanhos.values()).sort((a, b) => {
        const numericoA = /^\d+(?:[.,]\d+)?$/.test(a.nome);
        const numericoB = /^\d+(?:[.,]\d+)?$/.test(b.nome);
        if (numericoA !== numericoB) return numericoA ? 1 : -1;
        if (numericoA && numericoB) return Number(a.nome.replace(',', '.')) - Number(b.nome.replace(',', '.'));
        const indiceA = ordemTamanhos.indexOf(a.nome);
        const indiceB = ordemTamanhos.indexOf(b.nome);
        if (indiceA !== indiceB) {
            return (indiceA < 0 ? ordemTamanhos.length : indiceA) - (indiceB < 0 ? ordemTamanhos.length : indiceB);
        }
        return a.nome.localeCompare(b.nome, 'pt-BR', { numeric: true, sensitivity: 'base' });
    });
}

function grupoDeTamanho(tamanho) {
    if (/^\d+(?:[.,]\d+)?$/.test(tamanho)) return 'numeric';
    if (/^[A-Z]+$/.test(tamanho)) return 'letter';
    return 'other';
}

function precosDisponiveisPorTamanho(produto, tamanho) {
    return (produto.variantes || []).flatMap(variante => (variante.tamanhos || [])
        .filter(opcao => String(opcao.nome).toUpperCase() === tamanho && Number(opcao.estoque) > 0)
        .map(opcao => Number(opcao.preco) || 0));
}

function precoMinimoPorTamanho(produto, tamanho) {
    const precos = precosDisponiveisPorTamanho(produto, tamanho);
    return precos.length ? Math.min(...precos) : 0;
}

function precoMaximoPorTamanho(produto, tamanho) {
    const precos = precosDisponiveisPorTamanho(produto, tamanho);
    return precos.length ? Math.max(...precos) : 0;
}

function escaparHtmlGrade(valor) {
    return String(valor).replace(/[&<>"']/g, caractere => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[caractere]);
}

function quantidadeNoCarrinho(produtoId, cor, tamanho) {
    return carrinho.reduce((total, item) => total + (
        item.id === produtoId && item.tamanho === tamanho && item.cor === cor ? item.quantidade : 0
    ), 0);
}

function estoqueDisponivelTamanho(produto, tamanho) {
    return (produto.variantes || []).reduce((total, variante) => {
        const item = (variante.tamanhos || []).find(opcao => String(opcao.nome).toUpperCase() === tamanho);
        return total + Math.max(0, (Number(item?.estoque) || 0) - quantidadeNoCarrinho(produto.id, variante.cor ?? null, tamanho));
    }, 0);
}

function formatarValor(valor) {
    return `R$ ${Number(valor || 0).toFixed(2).replace('.', ',')}`;
}

function faixaDePreco(produto, tamanho) {
    const valores = precosDisponiveisPorTamanho(produto, tamanho);
    if (!valores.length) return '';
    const menor = Math.min(...valores);
    const maior = Math.max(...valores);
    return menor === maior ? formatarValor(menor) : `${formatarValor(menor)} a ${formatarValor(maior)}`;
}

function abrirModalGrade(id, nome, variantes, imagem, ehConjunto = false, relacionado = null) {
    produtoTemp = { id, nome, imagem, variantes, ehConjunto, relacionado, modoCompra: 'individual' };
    document.getElementById('gradeNomeProduto').innerText = nome;
    document.getElementById('productColorChoices').textContent = 'Cores variadas. No atacado, as cores são enviadas de maneira aleatória.';
    const modos = document.getElementById('productPurchaseModes');
    modos.style.display = ehConjunto && relacionado ? 'flex' : 'none';
    if (relacionado) {
        document.getElementById('bundlePrimaryName').textContent = nome;
        document.getElementById('bundleRelatedName').textContent = relacionado.nome;
        preencherOpcoesTamanhoConjunto('bundlePrimarySize', produtoTemp);
        preencherOpcoesTamanhoConjunto('bundleRelatedSize', relacionado);
    }
    selecionarModoCompra('individual');
    document.getElementById('gradeModal').style.display = 'flex';
}

function selecionarModoCompra(modo) {
    if (!produtoTemp) return;
    produtoTemp.modoCompra = modo;
    const compraEmConjunto = modo === 'conjunto' && produtoTemp.ehConjunto && produtoTemp.relacionado;
    document.getElementById('productGradeRows').hidden = Boolean(compraEmConjunto);
    document.getElementById('bundlePurchasePanel').hidden = !compraEmConjunto;
    document.getElementById('gradeQuickActions').hidden = Boolean(compraEmConjunto);
    document.querySelectorAll('#productPurchaseModes [data-purchase-mode]').forEach(botao => {
        const selecionado = botao.dataset.purchaseMode === modo;
        botao.classList.toggle('active', selecionado);
        botao.setAttribute('aria-pressed', String(selecionado));
    });
    document.getElementById('gradeConfirmButton').textContent = compraEmConjunto ? 'Adicionar conjunto ao pedido' : 'Adicionar ao pedido';
    renderizarTamanhosProduto();
    atualizarPrecoCabecalhoGrade();
    if (produtoTemp.relacionado) atualizarDisponibilidadeConjunto();
}

function preencherOpcoesTamanhoConjunto(selectId, produto) {
    const seletor = document.getElementById(selectId);
    const anterior = seletor.value;
    seletor.replaceChildren();
    tamanhosDisponiveis(produto).forEach(tamanho => {
        const disponivel = estoqueDisponivelTamanho(produto, tamanho.nome);
        const opcao = new Option(`${tamanho.nome} · ${disponivel} un. · ${faixaDePreco(produto, tamanho.nome)}`, tamanho.nome, false, false);
        opcao.disabled = disponivel === 0;
        seletor.add(opcao);
    });
    if (Array.from(seletor.options).some(opcao => opcao.value === anterior && !opcao.disabled)) {
        seletor.value = anterior;
    } else {
        seletor.value = Array.from(seletor.options).find(opcao => !opcao.disabled)?.value || '';
    }
}

function atualizarDisponibilidadeConjunto() {
    if (!produtoTemp?.relacionado) return;
    const tamanhoPrincipal = document.getElementById('bundlePrimarySize').value;
    const tamanhoRelacionado = document.getElementById('bundleRelatedSize').value;
    const saldoPrincipal = estoqueDisponivelTamanho(produtoTemp, tamanhoPrincipal);
    const saldoRelacionado = estoqueDisponivelTamanho(produtoTemp.relacionado, tamanhoRelacionado);
    const limite = Math.min(saldoPrincipal, saldoRelacionado);
    const quantidade = document.getElementById('bundleQuantity');
    quantidade.max = limite;
    quantidade.disabled = limite === 0;
    quantidade.value = limite === 0 ? 0 : Math.min(Math.max(1, Number(quantidade.value) || 1), limite);
    const precoPrincipal = precoMinimoPorTamanho(produtoTemp, tamanhoPrincipal);
    const precoRelacionado = precoMinimoPorTamanho(produtoTemp.relacionado, tamanhoRelacionado);
    const precoMaximoPrincipal = precoMaximoPorTamanho(produtoTemp, tamanhoPrincipal);
    const precoMaximoRelacionado = precoMaximoPorTamanho(produtoTemp.relacionado, tamanhoRelacionado);
    const minimo = precoPrincipal + precoRelacionado;
    const maximo = precoMaximoPrincipal + precoMaximoRelacionado;
    document.getElementById('bundlePrice').textContent = minimo === maximo
        ? `Conjunto: ${formatarValor(minimo)} por par`
        : `Conjunto: ${formatarValor(minimo)} a ${formatarValor(maximo)} por par`;
    atualizarResumoGrade();
}

function renderizarTamanhosProduto() {
    const produto = produtoTemp;
    const tamanhos = tamanhosDisponiveis(produto);
    const temLetrasENumeros = tamanhos.some(tamanho => grupoDeTamanho(tamanho.nome) === 'letter')
        && tamanhos.some(tamanho => grupoDeTamanho(tamanho.nome) === 'numeric');
    let grupoAnterior = '';
    document.getElementById('productGradeRows').innerHTML = tamanhos.map((tamanho, indice) => {
        const disponivel = estoqueDisponivelTamanho(produto, tamanho.nome);
        const grupo = grupoDeTamanho(tamanho.nome);
        const rotulosGrupo = { letter: 'Tamanhos por letra', numeric: 'Tamanhos numéricos', other: 'Outros tamanhos' };
        const separador = temLetrasENumeros && grupo !== grupoAnterior
            ? `<h4 class="size-group-heading">${rotulosGrupo[grupo]}</h4>`
            : '';
        grupoAnterior = grupo;
        const nomeSeguro = escaparHtmlGrade(tamanho.nome);
        return `
            ${separador}<div class="size-row">
                <div class="size-row-label">
                    <span class="size-row-letter">${nomeSeguro}</span>
                    <span class="size-row-meta">${faixaDePreco(produto, tamanho.nome)}</span>
                </div>
                <div class="size-stepper">
                    <button type="button" aria-label="Diminuir quantidade do tamanho ${nomeSeguro}" onclick="alterarQuantidadeGrade(${indice}, -1)" ${disponivel === 0 ? 'disabled' : ''}>−</button>
                    <input type="number" inputmode="numeric" pattern="[0-9]*" id="inputGrade_${indice}" class="size-input" min="0" max="${disponivel}" data-preco="${precoMinimoPorTamanho(produto, tamanho.nome)}" data-preco-max="${precoMaximoPorTamanho(produto, tamanho.nome)}" value="0" oninput="atualizarResumoGrade()" onchange="normalizarQuantidadeGrade(this)" aria-label="Quantidade do tamanho ${nomeSeguro}" ${disponivel === 0 ? 'disabled' : ''}>
                    <button type="button" aria-label="Aumentar quantidade do tamanho ${nomeSeguro}" onclick="alterarQuantidadeGrade(${indice}, 1)" ${disponivel === 0 ? 'disabled' : ''}>+</button>
                </div>
            </div>
        `;
    }).join('');
    atualizarResumoGrade();
}

function atualizarPrecoCabecalhoGrade() {
    const elemento = document.getElementById('gradeUnitPrice');
    if (!elemento || !produtoTemp) return;
    if (produtoTemp.modoCompra === 'conjunto' && produtoTemp.relacionado) {
        elemento.textContent = 'Preço do conjunto varia conforme os tamanhos';
        return;
    }
    const precos = (produtoTemp.variantes || []).flatMap(variante => (variante.tamanhos || [])
        .filter(tamanho => Number(tamanho.estoque) > 0)
        .map(tamanho => Number(tamanho.preco) || 0));
    const precosUnicos = Array.from(new Set(precos.map(preco => preco.toFixed(2))));
    elemento.textContent = precosUnicos.length === 1
        ? `Preço unitário · ${formatarValor(Number(precosUnicos[0]))}`
        : 'Preço varia conforme tamanho ou cor';
}

function atualizarResumoGrade() {
    if (!produtoTemp) return;
    let quantidadeTotal = 0;
    let valorMinimo = 0;
    let valorMaximo = 0;
    if (produtoTemp.modoCompra === 'conjunto' && produtoTemp.ehConjunto && produtoTemp.relacionado) {
        const quantidadeConjuntos = Math.max(0, Math.floor(Number(document.getElementById('bundleQuantity').value) || 0));
        const precoPrincipal = precoMinimoPorTamanho(produtoTemp, document.getElementById('bundlePrimarySize').value);
        const precoRelacionado = precoMinimoPorTamanho(produtoTemp.relacionado, document.getElementById('bundleRelatedSize').value);
        const precoMaximoPrincipal = precoMaximoPorTamanho(produtoTemp, document.getElementById('bundlePrimarySize').value);
        const precoMaximoRelacionado = precoMaximoPorTamanho(produtoTemp.relacionado, document.getElementById('bundleRelatedSize').value);
        quantidadeTotal = quantidadeConjuntos * 2;
        valorMinimo = quantidadeConjuntos * (precoPrincipal + precoRelacionado);
        valorMaximo = quantidadeConjuntos * (precoMaximoPrincipal + precoMaximoRelacionado);
    } else {
        document.querySelectorAll('#productGradeRows .size-input').forEach(input => {
            const maximo = input.max === '' ? Infinity : Number(input.max);
            const quantidade = Math.min(maximo, Math.max(0, Math.floor(Number(input.value) || 0)));
            const linha = input.closest('.size-row');
            linha.classList.toggle('has-quantity', quantidade > 0);
            const botoes = linha.querySelectorAll('.size-stepper button');
            botoes[0].disabled = input.disabled || quantidade === 0;
            botoes[1].disabled = input.disabled || quantidade >= maximo;
            quantidadeTotal += quantidade;
            valorMinimo += quantidade * Number(input.dataset.preco || 0);
            valorMaximo += quantidade * Number(input.dataset.precoMax || input.dataset.preco || 0);
        });
    }
    const centavosMinimos = Math.round(valorMinimo * 100);
    const centavosMaximos = Math.round(valorMaximo * 100);
    const valorResumo = centavosMinimos === centavosMaximos
        ? formatarValor(centavosMinimos / 100)
        : `${formatarValor(centavosMinimos / 100)} a ${formatarValor(centavosMaximos / 100)}`;
    document.getElementById('gradeSelectionSummary').textContent =
        `${quantidadeTotal} ${quantidadeTotal === 1 ? 'peça' : 'peças'} • ${valorResumo}`;
    document.getElementById('gradeConfirmButton').disabled = quantidadeTotal === 0;
}

function normalizarQuantidadeGrade(input) {
    const maximo = input.max === '' ? Infinity : Number(input.max);
    input.value = String(Math.min(maximo, Math.max(0, Math.floor(Number(input.value) || 0))));
    atualizarResumoGrade();
}

function alterarQuantidadeGrade(indice, delta) {
    const input = document.getElementById(`inputGrade_${indice}`);
    if (!input || input.disabled) return;
    const maximo = input.max === '' ? Infinity : Number(input.max);
    input.value = String(Math.min(maximo, Math.max(0, Math.floor(Number(input.value) || 0) + delta)));
    atualizarResumoGrade();
}

function adicionarUmEmTodos() {
    document.querySelectorAll('#productGradeRows .size-input').forEach(input => {
        if (input.disabled) return;
        const maximo = input.max === '' ? Infinity : Number(input.max);
        input.value = String(Math.min(maximo, Math.max(0, Number(input.value) || 0) + 1));
    });
    atualizarResumoGrade();
}

function zerarQuantidadesGrade() {
    document.querySelectorAll('#productGradeRows .size-input').forEach(input => { input.value = '0'; });
    atualizarResumoGrade();
}

function fecharModalGrade() {
    document.getElementById('gradeModal').style.display = 'none';
}

function confirmarGrade() {
    if (!produtoTemp || document.getElementById('gradeConfirmButton').disabled) return;
    let novosItens = [];
    if (produtoTemp.modoCompra === 'conjunto' && produtoTemp.ehConjunto && produtoTemp.relacionado) {
        const tamanhoPrincipal = document.getElementById('bundlePrimarySize').value;
        const tamanhoRelacionado = document.getElementById('bundleRelatedSize').value;
        const quantidade = Number(document.getElementById('bundleQuantity').value) || 0;
        if (!quantidade) {
            mostrarAviso('Selecione tamanhos disponíveis e a quantidade de conjuntos.', 'Atenção');
            return;
        }
        const itensPrincipal = distribuirPorCor(produtoTemp, tamanhoPrincipal, quantidade);
        const itensRelacionado = distribuirPorCor(produtoTemp.relacionado, tamanhoRelacionado, quantidade);
        if (!itensPrincipal || !itensRelacionado) {
            mostrarAviso('Estoque insuficiente para completar o conjunto nos tamanhos escolhidos.', 'Estoque indisponível');
            return;
        }
        novosItens = [...itensPrincipal, ...itensRelacionado];
    } else {
        const tamanhos = tamanhosDisponiveis(produtoTemp);
        for (let indice = 0; indice < tamanhos.length; indice++) {
            const quantidade = Number(document.getElementById(`inputGrade_${indice}`).value) || 0;
            if (!quantidade) continue;
            const itens = distribuirPorCor(produtoTemp, tamanhos[indice].nome, quantidade);
            if (!itens) {
                mostrarAviso(`Estoque insuficiente para o tamanho ${tamanhos[indice].nome}.`, 'Estoque indisponível');
                return;
            }
            novosItens.push(...itens);
        }
    }

    if (!novosItens.length) {
        mostrarAviso('Selecione a quantidade de pelo menos 1 tamanho para adicionar à sacola.', 'Atenção');
        return;
    }
    novosItens.forEach(novo => {
        const existente = carrinho.find(item => item.cartId === novo.cartId);
        if (existente) existente.quantidade += novo.quantidade;
        else carrinho.push(novo);
    });
    fecharModalGrade();
    atualizarCarrinho();
    if (!document.getElementById('cartDrawer').classList.contains('open')) toggleCarrinho();
}

function distribuirPorCor(produto, tamanho, quantidade) {
    const candidatos = (produto.variantes || []).map(variante => {
        const item = (variante.tamanhos || []).find(opcao => String(opcao.nome).toUpperCase() === tamanho);
        const estoqueMax = Number(item?.estoque) || 0;
        const disponivel = Math.max(0, estoqueMax - quantidadeNoCarrinho(produto.id, variante.cor ?? null, tamanho));
        return { variante, item, estoqueMax, disponivel };
    }).filter(candidato => candidato.item && candidato.disponivel > 0);
    if (candidatos.reduce((total, candidato) => total + candidato.disponivel, 0) < quantidade) return null;

    const resultado = new Map();
    for (let unidade = 0; unidade < quantidade; unidade++) {
        const totalDisponivel = candidatos.reduce((total, candidato) => total + candidato.disponivel, 0);
        let sorteio = Math.floor(Math.random() * totalDisponivel);
        const escolhido = candidatos.find(candidato => {
            sorteio -= candidato.disponivel;
            return sorteio < 0;
        });
        escolhido.disponivel--;
        const cor = escolhido.variante.cor ?? null;
        const cartId = `${produto.id}_${cor ?? 'sem-cor'}_${tamanho}`;
        const existente = resultado.get(cartId);
        if (existente) existente.quantidade++;
        else resultado.set(cartId, {
            cartId,
            id: produto.id,
            tamanho,
            cor,
            corAleatoria: true,
            nome: produto.nome,
            preco: Number(escolhido.item.preco) || 0,
            quantidade: 1,
            imagem: produto.imagem || '',
            estoqueMax: escolhido.estoqueMax,
        });
    }
    return Array.from(resultado.values());
}

function alterarQuantidade(cartId, delta) {
    const item = carrinho.find(i => i.cartId === cartId);
    if (item) {
        const novaQtd = item.quantidade + delta;
        if (novaQtd > item.estoqueMax) {
            mostrarAviso(`Estoque insuficiente no tamanho ${item.tamanho}. Restam apenas ${item.estoqueMax} peças.`, "Limite de Estoque");
            return;
        }
        item.quantidade = novaQtd;
        if (item.quantidade <= 0) {
            carrinho = carrinho.filter(i => i.cartId !== cartId);
        }
    }
    atualizarCarrinho();
}

function removerItemCarrinho(cartId) {
    carrinho = carrinho.filter(item => item.cartId !== cartId);
    atualizarCarrinho();
}

function atualizarCarrinho() {
    const cartItemsContainer = document.getElementById('cartItems');
    const cartCount = document.getElementById('cartCount');
    const cartSubtotal = document.getElementById('cartSubtotal');
    const cartDrawerTotal = document.getElementById('cartDrawerTotal');

    if (!cartItemsContainer) return;

    const totalItensCount = carrinho.reduce((acc, item) => acc + item.quantidade, 0);
    if (cartCount) cartCount.innerText = totalItensCount;

    if (carrinho.length === 0) {
        cartItemsContainer.innerHTML = '<p class="empty-cart">Seu pedido está vazio.</p>';
        if (cartSubtotal) cartSubtotal.innerText = 'R$ 0,00';
        if (cartDrawerTotal) cartDrawerTotal.innerText = 'R$ 0,00';
    } else {
        let html = '';
        let subtotal = 0;

        // 1. Agrupa os itens do carrinho pelo ID do Produto (Junta os tamanhos)
        const produtosAgrupados = {};
        
        carrinho.forEach(item => {
            if (!produtosAgrupados[item.id]) {
                produtosAgrupados[item.id] = {
                    id: item.id,
                    nome: item.nome,
                    imagem: item.imagem,
                    preco: item.preco,
                    tamanhos: [],
                    totalValor: 0,
                    totalPecas: 0
                };
            }
            produtosAgrupados[item.id].tamanhos.push(item);
            produtosAgrupados[item.id].totalValor += (item.preco * item.quantidade);
            produtosAgrupados[item.id].totalPecas += item.quantidade;
            
            subtotal += (item.preco * item.quantidade);
        });

        // 2. Renderiza o HTML com os grupos e a grade compacta
        Object.values(produtosAgrupados).forEach(grupo => {
            html += `
                <div class="cart-item" style="margin-bottom: 15px; border-bottom: 1px solid var(--border-color); padding-bottom: 15px;">
                    <!-- Cabeçalho do Produto -->
                    <div style="display: flex; gap: 10px; align-items: flex-start;">
                        ${grupo.imagem ? `<img src="${grupo.imagem}" alt="${grupo.nome}" style="width: 55px; height: 55px; object-fit: cover; border-radius: 6px; border: 1px solid var(--border-color);">` : '<div role="img" aria-label="Sem foto cadastrada" style="width:55px;height:55px;display:grid;place-items:center;background:#f0edf1;color:#777;font-size:9px;text-align:center;border-radius:6px;border:1px solid var(--border-color);">Sem foto</div>'}
                        <div style="flex-grow: 1;">
                            <h4 style="font-size: 12px; margin: 0 0 4px 0; color: #111; line-height: 1.3;">${grupo.nome}</h4>
                            <span style="font-size: 11px; color: #666;">${grupo.tamanhos.map(t => `${t.tamanho}: R$ ${t.preco.toFixed(2).replace('.', ',')}`).join(' · ')}</span>
                        </div>
                        <div style="text-align: right;">
                            <strong style="font-size: 13px; color: var(--brand-purple);">R$ ${grupo.totalValor.toFixed(2).replace('.', ',')}</strong>
                            <div style="font-size: 10px; color: #888; font-weight: 700; margin-top: 3px; text-transform: uppercase;">${grupo.totalPecas} Peça(s)</div>
                        </div>
                    </div>
                    
                    <!-- Grade de Tamanhos Interna (Em uma única linha compacta) -->
                    <div style="display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; background: #f8fafc; border-radius: 6px; padding: 8px; border: 1px solid #e2e8f0;">
                        ${grupo.tamanhos.map(t => `
                            <div style="display: flex; align-items: center; gap: 5px; background: #ffffff; padding: 3px 6px; border-radius: 4px; border: 1px solid #cbd5e1; box-shadow: 0 1px 2px rgba(0,0,0,0.02);">
                                ${t.corAleatoria ? '<span class="cart-color-random">Cor variada</span>' : `<span class="cart-color-dot" style="background:${t.cor || '#1c1c1a'}" title="Cor selecionada"></span>`}<span style="font-size: 11px; font-weight: 800; color: var(--brand-purple); min-width: 16px; text-align: center;">${t.tamanho}</span>
                                <button onclick="alterarQuantidade('${t.cartId}', -1)" style="width: 20px; height: 20px; display: flex; align-items: center; justify-content: center; background: #e2e8f0; color: #475569; border: none; cursor: pointer; border-radius: 3px; font-weight: bold; transition: 0.2s;" onmouseover="this.style.background='#cbd5e1'" onmouseout="this.style.background='#e2e8f0'">-</button>
                                <span style="font-size: 12px; font-weight: 700; color: #0f172a; min-width: 14px; text-align: center;">${t.quantidade}</span>
                                <button onclick="alterarQuantidade('${t.cartId}', 1)" style="width: 20px; height: 20px; display: flex; align-items: center; justify-content: center; background: #e2e8f0; color: #475569; border: none; cursor: pointer; border-radius: 3px; font-weight: bold; transition: 0.2s;" onmouseover="this.style.background='#cbd5e1'" onmouseout="this.style.background='#e2e8f0'">+</button>
                                <button onclick="removerItemCarrinho('${t.cartId}')" aria-label="Remover tamanho ${t.tamanho} da sacola" title="Remover item" style="width: 24px; height: 24px; display: flex; align-items: center; justify-content: center; margin-left: 3px; background: #fff1f2; color: #be123c; border: 1px solid #fecdd3; cursor: pointer; border-radius: 4px; font-size: 17px; line-height: 1;">&times;</button>
                            </div>
                        `).join('')}
                    </div>
                </div>
            `;
        });

        cartItemsContainer.innerHTML = html;
        if (cartSubtotal) cartSubtotal.innerText = `R$ ${subtotal.toFixed(2).replace('.', ',')}`;

        const totalFinal = subtotal + freteSelecionadoValor;
        if (cartDrawerTotal) cartDrawerTotal.innerText = `R$ ${totalFinal.toFixed(2).replace('.', ',')}`;
    }

    let radioFrete = document.querySelector('input[name="opcaoFrete"]:checked');
    let tipoFrete = radioFrete ? radioFrete.getAttribute('data-tipo') : 'Não selecionado';

    if (usuarioLogado) {
        fetch('/api/carrinho/sync', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ 
                carrinho: carrinho, 
                frete: freteSelecionadoValor, 
                frete_tipo: tipoFrete 
            })
        })
        .then(response => response.json())
        .then(data => {
            if (data.sucesso || !data.item_indisponivel) return;

            const indisponivel = data.item_indisponivel;
            const item = carrinho.find(item =>
                indisponivel.cart_id &&
                item.cartId === indisponivel.cart_id &&
                item.quantidade === indisponivel.quantidade
            ) || carrinho.find(item =>
                item.id === indisponivel.id &&
                String(item.tamanho).toLowerCase() === String(indisponivel.tamanho).toLowerCase() &&
                (item.cor ?? null) === (indisponivel.cor ?? null) &&
                item.quantidade === indisponivel.quantidade
            );
            if (!item) return;

            carrinho = carrinho.filter(itemCarrinho => itemCarrinho !== item);
            atualizarCarrinho();
            mostrarAviso(data.mensagem, 'Sacola indisponível');
        })
        .catch(err => console.log("Sincronizando em background..."));
    }
}

// ==========================================
// FRETE E CHECKOUT
// ==========================================
function calcularFrete() {
    const cepInput = document.getElementById('cepInput');
    const freteResultado = document.getElementById('freteResultado');
    
    if (!cepInput || !freteResultado) return;
    
    const cep = cepInput.value.replace(/\D/g, '');

    if (cep.length !== 8) {
        freteResultado.innerHTML = '<span style="color: red; font-size: 11px; display: block; margin-top: 8px;">Digite um CEP válido com 8 dígitos.</span>';
        return;
    }

    freteResultado.innerHTML = '<span style="color: #666; font-size: 11px; display: block; margin-top: 8px;">Calculando opções de frete...</span>';

    fetch('/calcular-frete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ cep: cep, carrinho: carrinho })
    })
    .then(response => response.json())
    .then(data => {
        if (data.sucesso) {
            let html = '<div style="margin-top: 12px;"><strong style="font-size: 12px; color: #111; display: block; margin-bottom: 8px;">Opções de Envio Disponíveis:</strong><div style="display: flex; flex-direction: column; gap: 8px;">';
            
            data.opcoes.forEach(opcao => {
                const isExcursao = opcao.transportadora === 'Excursão';
                const valorTexto = isExcursao ? 'A combinar' : `R$ ${opcao.valor.toFixed(2).replace('.', ',')}`;
                
                html += `
                    <label style="display: flex; align-items: center; justify-content: space-between; background: #faf8f5; padding: 10px 12px; border-radius: 8px; border: 1px solid #e5e0d8; cursor: pointer;">
                        <div style="display: flex; align-items: center; gap: 10px;">
                            <input type="radio" name="opcaoFrete" value="${opcao.valor}" data-tipo="${opcao.transportadora}" onchange="selecionarFrete(${opcao.valor}, '${opcao.transportadora}')" style="accent-color: #000; cursor: pointer;">
                            <div>
                                <span style="font-size: 12px; font-weight: 600; color: #111; display: block;">${opcao.transportadora} <span style="font-weight: 400; color: #666;">(${opcao.nome})</span></span>
                                <span style="font-size: 10px; color: #777;">Prazo: ${opcao.prazo}</span>
                            </div>
                        </div>
                        <strong style="font-size: 12px; color: #000;">${valorTexto}</strong>
                    </label>
                `;
            });
            
            html += '</div>';
            html += '<div id="excursaoAvisoBox" style="display: none; margin-top: 10px; background: #fff3cd; border: 1px solid #ffeeba; color: #856404; padding: 10px; border-radius: 6px; font-size: 11px; line-height: 1.4;"></div>';
            html += '</div>';
            
            freteResultado.innerHTML = html;
        } else {
            freteResultado.innerHTML = `<span style="color: red; font-size: 11px; display: block; margin-top: 8px;">${data.mensagem}</span>`;
        }
    })
    .catch(error => {
        freteResultado.innerHTML = '<span style="color: red; font-size: 11px; display: block; margin-top: 8px;">Erro ao calcular o frete.</span>';
    });
}

function selecionarFrete(valor, tipoTransportadora) {
    freteSelecionadoValor = parseFloat(valor);
    const rowFrete = document.getElementById('rowFrete');
    const cartFreteValue = document.getElementById('cartFreteValue');
    const excursaoBox = document.getElementById('excursaoAvisoBox');

    if (rowFrete && cartFreteValue) {
        rowFrete.style.display = 'flex';
        if (tipoTransportadora === 'Excursão') {
            cartFreteValue.innerText = 'A combinar';
            if (excursaoBox) {
                excursaoBox.style.display = 'block';
                excursaoBox.innerHTML = '<strong>Como funciona o frete por excursão?</strong><br>Ao selecionar esta opção, fique tranquilo(a): Entraremos em contato e o valor do frete será tratado diretamente entre você e a excursão após a conclusão do seu pedido. O tipo de frete neste caso pode ser alterado após a finalização da compra.';
            }
        } else {
            cartFreteValue.innerText = `R$ ${freteSelecionadoValor.toFixed(2).replace('.', ',')}`;
            if (excursaoBox) {
                excursaoBox.style.display = 'none';
            }
        }
    }
    atualizarCarrinho();
}

function finalizarPedido() {
    if (carrinho.length === 0) {
        mostrarAviso('Seu carrinho está vazio.', 'Carrinho Vazio');
        return;
    }

    const subtotalAtual = carrinho.reduce((acc, item) => acc + (item.preco * item.quantidade), 0);
    if (subtotalAtual < 500.00) {
        const falta = 500.00 - subtotalAtual;
        mostrarAviso(`O pedido mínimo é de <strong>R$ 500,00</strong>. Adicione mais <strong>R$ ${falta.toFixed(2).replace('.', ',')}</strong> em produtos para finalizar.`, "Pedido incompleto");
        return;
    }

    if (!usuarioLogado) {
        abrirCheckoutConvidado();
        return;
    }

    const btnCheckout = document.querySelector('.btn-checkout');
    if (btnCheckout) {
        btnCheckout.innerText = 'Validando pedido...';
        btnCheckout.disabled = true;
    }

    fetch('/checkout-infinitepay', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
            carrinho: carrinho, 
            frete: freteSelecionadoValor 
        })
    })
    .then(response => response.json())
    .then(data => {
        if (data.sucesso && data.url_whatsapp) {
            window.open(data.url_whatsapp, '_blank');
            mostrarAviso('Resumo enviado para o WhatsApp da loja. Aguarde o atendimento para confirmar o pedido.', 'Cliente especial');
            if (btnCheckout) {
                btnCheckout.innerText = 'Finalizar Pedido';
                btnCheckout.disabled = false;
            }
        } else if (data.sucesso && data.url_pagamento) {
            window.location.href = data.url_pagamento;
        } else {
            mostrarAviso(data.mensagem || 'Não foi possível concluir o pedido.', 'Atenção');
            if (btnCheckout) {
                btnCheckout.innerText = 'Finalizar Pedido';
                btnCheckout.disabled = false;
            }
        }
    })
    .catch(error => {
        mostrarAviso('Erro de conexão ao processar o pedido.', 'Erro de Conexão');
        if (btnCheckout) {
            btnCheckout.innerText = 'Finalizar Pedido';
            btnCheckout.disabled = false;
        }
    });
}

function mascararWhatsAppCheckout(campo) {
    let numeros = campo.value.replace(/\D/g, '');
    if (numeros.startsWith('55') && (numeros.length === 12 || numeros.length === 13)) numeros = numeros.slice(2);
    numeros = numeros.slice(0, 11);
    if (numeros.length > 10) {
        campo.value = `(${numeros.slice(0, 2)}) ${numeros.slice(2, 7)}-${numeros.slice(7)}`;
    } else if (numeros.length > 6) {
        campo.value = `(${numeros.slice(0, 2)}) ${numeros.slice(2, 6)}-${numeros.slice(6)}`;
    } else if (numeros.length > 2) {
        campo.value = `(${numeros.slice(0, 2)}) ${numeros.slice(2)}`;
    } else if (numeros.length) {
        campo.value = `(${numeros}`;
    }
}

function abrirCheckoutConvidado() {
    const modal = document.getElementById('guestCheckoutModal');
    const nome = document.getElementById('guestCustomerName');
    const whatsapp = document.getElementById('guestCustomerWhatsapp');
    const erro = document.getElementById('guestCheckoutError');
    if (!modal || !nome || !whatsapp || !erro) {
        mostrarAviso('Não foi possível abrir o formulário de finalização. Atualize a página e tente novamente.', 'Erro no pedido');
        return;
    }
    try {
        const dadosSalvos = JSON.parse(localStorage.getItem(CHAVE_DADOS_CHECKOUT) || '{}');
        nome.value = typeof dadosSalvos.nome === 'string' ? dadosSalvos.nome : '';
        whatsapp.value = typeof dadosSalvos.whatsapp === 'string' ? dadosSalvos.whatsapp : '';
        mascararWhatsAppCheckout(whatsapp);
    } catch (erroStorage) {
        console.warn('Não foi possível carregar os dados de contato salvos.', erroStorage);
    }
    erro.hidden = true;
    erro.textContent = '';
    modal.hidden = false;
    (nome.value ? whatsapp : nome).focus();
}

function fecharCheckoutConvidado() {
    const modal = document.getElementById('guestCheckoutModal');
    if (modal) modal.hidden = true;
}

async function confirmarPedidoConvidado(evento) {
    evento.preventDefault();
    const nome = document.getElementById('guestCustomerName').value.trim();
    const whatsappCampo = document.getElementById('guestCustomerWhatsapp');
    const whatsapp = whatsappCampo.value.replace(/\D/g, '').replace(/^55(?=\d{10,11}$)/, '');
    const erro = document.getElementById('guestCheckoutError');
    const botao = document.getElementById('guestCheckoutSubmit');
    if (!nome || nome.length > 100 || ![10, 11].includes(whatsapp.length)) {
        erro.textContent = !nome ? 'Informe seu nome.' : 'Informe um WhatsApp com DDD válido.';
        erro.hidden = false;
        (!nome ? document.getElementById('guestCustomerName') : whatsappCampo).focus();
        return;
    }

    botao.disabled = true;
    botao.textContent = 'Registrando pedido...';
    erro.hidden = true;
    try {
        const resposta = await fetch('/api/pedidos/convidado', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ nome, whatsapp, carrinho }),
        });
        const dados = await resposta.json();
        if (!resposta.ok || !dados.sucesso) {
            erro.textContent = dados.mensagem || 'Não foi possível registrar o pedido.';
            erro.hidden = false;
            return;
        }
        try {
            localStorage.setItem(CHAVE_DADOS_CHECKOUT, JSON.stringify({ nome, whatsapp }));
        } catch (erroStorage) {
            console.warn('Não foi possível salvar os dados de contato neste navegador.', erroStorage);
        }
        carrinho = [];
        freteSelecionadoValor = 0;
        atualizarCarrinho();
        fecharCheckoutConvidado();
        window.location.href = dados.url_whatsapp;
    } catch (erroConexao) {
        console.error('Não foi possível registrar o pedido de convidado.', erroConexao);
        erro.textContent = 'Erro de conexão ao registrar o pedido. Tente novamente.';
        erro.hidden = false;
    } finally {
        botao.disabled = false;
        botao.textContent = 'Registrar pedido';
    }
}

document.getElementById('guestCustomerWhatsapp')?.addEventListener('input', evento => mascararWhatsAppCheckout(evento.currentTarget));

// ==========================================
// SISTEMA DE BUSCA EM TEMPO REAL
// ==========================================
function abrirBuscaModal() {
    const modal = document.getElementById('searchModal');
    if (modal) {
        modal.style.display = 'flex';
        setTimeout(() => document.getElementById('searchInput').focus(), 100);
        
        const lojaSecao = document.getElementById('loja');
        const headerHeight = document.querySelector('.main-header').offsetHeight;
        window.scrollTo({
            top: lojaSecao.getBoundingClientRect().top + window.scrollY - headerHeight - 20,
            behavior: 'smooth'
        });
    }
}

function fecharBuscaModal() {
    const modal = document.getElementById('searchModal');
    if (modal) modal.style.display = 'none';
}

function filtrarProdutos() {
    const termo = document.getElementById('searchInput').value.toLowerCase().trim();
    const cards = document.querySelectorAll('.product-card');
    const feedback = document.getElementById('searchFeedback');
    
    let produtosEncontrados = 0;

    cards.forEach(card => {
        const nomeProduto = card.querySelector('.product-name').innerText.toLowerCase();
        
        if (nomeProduto.includes(termo)) {
            card.style.display = 'flex';
            produtosEncontrados++;
        } else {
            card.style.display = 'none';
        }
    });

    if (feedback) {
        feedback.style.display = 'block';
        if (produtosEncontrados === 0) {
            feedback.innerHTML = `<span style="color: red;">Nenhum produto encontrado para "${termo}".</span>`;
        } else {
            feedback.innerHTML = `Mostrando ${produtosEncontrados} produto(s).`;
        }
    }
}

document.addEventListener('keydown', function(event) {
    if (event.key === 'Escape') fecharCheckoutConvidado();
    if (event.key === "Escape" || event.key === "Enter") {
        fecharBuscaModal();
    }
});