from io import BytesIO

from PIL import Image

from app import create_app, db
from app.category import categoria_por_nome
from app.models import ImagemSite, Produto, ProdutoImagem, Visita


def test_categoria_automatica_normaliza_acentos_e_separa_palavras():
    assert categoria_por_nome('Calça Jeans Cargo') == 'calcas'
    assert categoria_por_nome('Saia Midi') == 'saias'
    assert categoria_por_nome('Bermuda feminina') == 'shorts'
    assert categoria_por_nome('T-Shirt básica') == 'tops'
    assert categoria_por_nome('Vestido Midi') == 'vestidos'
    assert categoria_por_nome('Conjunto Macacão') == 'conjuntos'
    assert categoria_por_nome('Conjuntos fitness') == 'conjuntos'
    assert categoria_por_nome('Macaquinhos fitness') == 'macaquinhos'
    assert categoria_por_nome('Conjunto short e blusa') == 'conjuntos'
    assert categoria_por_nome('Laptop') == 'outros'


def test_homepage_hero_exibe_apenas_imagens_e_controles(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()

    with app.test_client() as client:
        resposta = client.get('/')

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'class="hero-section home-hero-section"' in html
    assert 'aria-label="Campanha principal Fitness Club"' in html
    assert 'aria-label="Campanha da coleção casual"' in html
    assert 'aria-label="Campanha da coleção em destaque"' in html
    assert 'home-hero-image' in html
    assert 'home-hero-content' not in html
    assert 'Moda fitness<br>para ir mais longe.' not in html
    assert 'Ver Coleção Atacado' not in html
    assert 'Cadastrar como Lojista' not in html
    assert 'aria-label="Cadastro de lojista"' in html
    assert "alternarAbaAuth('cadastro')" in html
    assert 'home-hero-prev' in html
    assert 'home-hero-next' in html
    assert 'home-hero-pagination' in html
    assert 'site-watermark' in html
    assert 'hero-slider.js' in html
    assert 'id="homeHeroModal" class="home-hero-modal" hidden' in html
    assert 'aria-modal="true"' in html
    assert 'aria-label="Fechar destaque"' in html
    assert 'loading="eager" fetchpriority="high"' in html
    assert 'Vitrine Promoção' not in html

    with app.test_client() as client:
        logo = client.get('/static/img/fitnessclub-watermark.png')
    assert logo.status_code == 200


def test_imagens_do_banner_e_categorias_podem_ser_atualizadas_no_admin(monkeypatch, tmp_path):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()
    app.config['UPLOAD_FOLDER'] = str(tmp_path)
    imagem_png = BytesIO()
    Image.new('RGB', (4, 4), color='red').save(imagem_png, format='PNG')
    conteudo_imagem = imagem_png.getvalue()

    with app.test_client() as client:
        with client.session_transaction() as sessao:
            sessao['admin_logado'] = True

        imagens = client.get('/api/admin/imagens-site').get_json()
        chaves = {imagem['chave'] for imagem in imagens}
        assert {'banner_hero', 'banner_lounge', 'banner_macaquinho'} <= chaves
        assert {
            'categoria_conjuntos', 'categoria_leggings', 'categoria_saias',
            'categoria_shorts', 'categoria_tops', 'categoria_macaquinhos',
            'categoria_vestidos', 'categoria_casacos', 'categoria_outros',
        } <= chaves

        for chave in ('banner_hero', 'categoria_saias'):
            resposta = client.post(
                f'/api/admin/imagens-site/{chave}',
                data={'imagem': (BytesIO(conteudo_imagem), f'{chave}.png')},
                content_type='multipart/form-data',
            )
            assert resposta.status_code == 200
            assert resposta.get_json()['sucesso'] is True

    with app.app_context():
        assert ImagemSite.query.filter_by(chave='banner_hero').first().imagem_url.startswith('uploads/')
        assert ImagemSite.query.filter_by(chave='categoria_saias').first().imagem_url.startswith('uploads/')


def test_hero_modal_fecha_com_backdrop_esc_e_guarda_estado_da_sessao(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()

    with app.test_client() as client:
        resposta = client.get('/static/hero-slider.js')

    script = resposta.get_data(as_text=True)
    assert resposta.status_code == 200
    assert "sessionStorage.getItem(storageKey)" in script
    assert "event.key === 'Escape'" in script
    assert 'event.target === modal' in script
    assert "document.body.classList.remove('hero-modal-open')" in script


def test_homepage_exibe_oferta_com_preco_promocional_e_filtros_com_estoque(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()

    with app.app_context():
        db.session.add_all([
            Produto(
                codigo='PROMO-001',
                nome='Calça jeans cargo',
                preco=80,
                etiqueta='NOVO',
                imagem_url='img/produto.jpg',
                em_promocao=True,
                preco_promocional=55,
                variantes='[{"cor":"Preto","tamanhos":[{"nome":"M","estoque":2,"preco":80}]}]',
            ),
            Produto(
                codigo='PROMO-002',
                nome='Saia midi sem estoque',
                preco=60,
                etiqueta='NOVO',
                imagem_url='img/produto.jpg',
                em_promocao=True,
                preco_promocional=45,
                variantes='[{"cor":"Preto","tamanhos":[{"nome":"M","estoque":0,"preco":60}]}]',
            ),
        ])
        db.session.commit()

    with app.test_client() as client:
        resposta = client.get('/')

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Vitrine Promoção' in html
    assert '55,00' in html
    assert '80,00' in html
    assert html.count('class="promotion-card"') == 1
    assert 'categoria=calcas' in html
    assert 'categoria=saias' in html
    assert 'aria-label="Ver categoria Calças"' in html
    assert 'aria-label="Ver categoria Saias"' in html
    assert 'class="cat-item" href="/?categoria=calcas#loja"' in html
    assert 'COMPRE POR CATEGORIA' not in html
    assert '<span class="cat-item-name">Calças</span>' in html
    assert '<span class="cat-item-name">Saias</span>' in html


def test_catalogo_categorias_dinamicas_filtram_e_preservam_aliases(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()

    with app.app_context():
        db.session.add_all([
            Produto(codigo='CAT-CJ', nome='Conjuntos fitness', preco=50, etiqueta='NOVO',
                    imagem_url='img/produto.jpg', variantes='[]'),
            Produto(codigo='CAT-MQ', nome='Macaquinhos fitness', preco=50, etiqueta='NOVO',
                    imagem_url='img/produto.jpg', variantes='[]'),
            Produto(codigo='CAT-SH', nome='Short fitness', preco=50, etiqueta='NOVO',
                    imagem_url='img/produto.jpg', variantes='[]'),
            Produto(codigo='CAT-TOP', nome='Top fitness', preco=50, etiqueta='NOVO',
                    imagem_url='img/produto.jpg', variantes='[]'),
            Produto(codigo='CAT-OFF', nome='Saia inativa', preco=50, etiqueta='NOVO',
                    imagem_url='img/produto.jpg', ativo=False, variantes='[]'),
        ])
        db.session.commit()

    with app.test_client() as client:
        catalogo = client.get('/catalogo')
        shorts = client.get('/catalogo?categoria=shorts')
        legado = client.get('/catalogo?categoria=vestidos-conjuntos')

    html = catalogo.get_data(as_text=True)
    assert catalogo.status_code == 200
    assert 'href="/catalogo?categoria=shorts#loja"' in html
    assert 'aria-label="Ver categoria Macaquinhos"' in html
    assert 'aria-label="Ver categoria Saias"' not in html
    assert 'COMPRE POR CATEGORIA' not in html
    assert '<span class="cat-item-name">Macaquinhos</span>' in html
    assert 'Moda fitness<br>para ir mais longe.' not in html

    shorts_html = shorts.get_data(as_text=True)
    assert 'Short fitness' in shorts_html
    assert 'Conjuntos fitness' not in shorts_html

    legado_html = legado.get_data(as_text=True)
    assert 'Conjuntos fitness' in legado_html
    assert 'Macaquinhos fitness' in legado_html
    assert 'Top fitness' not in legado_html


def test_admin_atualiza_preco_promocional_e_api_retorna_os_campos(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()

    with app.app_context():
        produto = Produto(
            codigo='PROMO-003',
            nome='Blusa básica',
            preco=80,
            etiqueta='NOVO',
            imagem_url='img/produto.jpg',
            variantes='[{"cor":"Preto","tamanhos":[{"nome":"M","estoque":1,"preco":80}]}]',
        )
        db.session.add(produto)
        db.session.commit()
        produto_id = produto.id

    with app.test_client() as client:
        with client.session_transaction() as sessao:
            sessao['admin_logado'] = True
        resposta = client.post(f'/api/admin/produtos/editar/{produto_id}', data={
            'codigo': 'PROMO-003',
            'nome': 'Blusa básica',
            'preco': '80',
            'grade': '[{"nome":"M","estoque":1,"preco":80}]',
            'cores': '["Preto"]',
            'variantes': '[{"cor":"Preto","tamanhos":[{"nome":"M","estoque":1,"preco":80}]}]',
            'eh_conjunto': 'false',
            'referencia_conjunto': '',
            'em_promocao': 'true',
            'preco_promocional': '55',
        })
        produtos = client.get('/api/admin/produtos').get_json()

    assert resposta.status_code == 200
    assert resposta.get_json()['sucesso'] is True
    produto_api = next(produto for produto in produtos if produto['id'] == produto_id)
    assert produto_api['em_promocao'] is True
    assert produto_api['preco_promocional'] == 55


def test_catalogo_e_publico_e_ignora_estoque(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()

    with app.app_context():
        db.session.add(Produto(
            codigo='CAT-001',
            nome='Produto sem estoque',
            preco=49.9,
            etiqueta='NOVO',
            imagem_url='img/produto.jpg',
            variantes='[{"cor":"Preto","tamanhos":[{"nome":"M","estoque":0,"preco":49.9}]}]',
        ))
        db.session.commit()

    with app.test_client() as client:
        resposta = client.get('/catalogo')

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Produto sem estoque' in html
    assert 'catalogo.js' in html
    assert 'authModal' not in html
    assert 'ENTRAR / CADASTRAR' not in html
    assert 'catalogCheckoutModal' in html
    assert 'Disponibilidade do item ou tamanhos estão sujeita a confirmação' in html
    assert 'catalogCartError' in html
    with app.app_context():
        assert Visita.query.count() == 0


def test_catalogo_aplica_desconto_no_preco_e_na_grade_de_compra(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()

    with app.app_context():
        db.session.add(Produto(
            codigo='CAT-PROMO-001',
            nome='Blusa promocional',
            preco=80,
            etiqueta='NOVO',
            imagem_url='img/produto.jpg',
            em_promocao=True,
            preco_promocional=55,
            variantes='[{"cor":"Preto","tamanhos":[{"nome":"M","estoque":2,"preco":80}]}]',
        ))
        db.session.commit()

    with app.test_client() as client:
        resposta = client.get('/catalogo')
        apenas_promocoes = client.get('/?promocao=1')

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert '<del>R$ 80,00</del><strong>A partir de R$ 55,00</strong>' in html
    assert '>-31%</span>' in html
    assert '"preco": 55' in html
    assert apenas_promocoes.status_code == 200
    assert 'Blusa promocional' in apenas_promocoes.get_data(as_text=True)


def test_vitrines_mostram_header_mobile_e_dots_sem_miniaturas(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()

    with app.app_context():
        produto = Produto(
            codigo='GAL-001',
            nome='Calça jeans reta',
            preco=80,
            etiqueta='NOVO',
            imagem_url='img/produto.jpg',
            variantes='[{"cor":"Azul","tamanhos":[{"nome":"M","estoque":2,"preco":80}]}]',
        )
        db.session.add(produto)
        db.session.flush()
        db.session.add(ProdutoImagem(produto_id=produto.id, imagem_url='img/produto-detalhe.jpg', ordem=0))
        db.session.commit()

    with app.test_client() as client:
        paginas = [client.get('/'), client.get('/catalogo')]
        script_home = client.get('/static/script.js').get_data(as_text=True)
        script_catalogo = client.get('/static/catalogo.js').get_data(as_text=True)

    for resposta in paginas:
        assert resposta.status_code == 200
        html = resposta.get_data(as_text=True)
        assert 'class="nav-menu-toggle"' in html
        assert 'class="logo">FITNESS<small>CLUB</small>' in html
        assert 'class="nav-dropdown"' in html
        assert 'class="product-gallery-dots"' in html
        assert 'class="product-thumbnail"' not in html
        assert 'class="gallery-counter"' not in html
        assert 'Modelagens anatômicas, tecidos de alta compressão e acabamento premium para sua loja girar rápido.' in html

    assert 'evento.pointerType === \'touch\'' in script_home
    assert 'evento.pointerType === \'touch\'' in script_catalogo


def test_script_do_catalogo_usa_carrinho_local_e_checkout_convidado(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()

    with app.test_client() as client:
        resposta = client.get('/static/catalogo.js')

    assert resposta.status_code == 200
    script = resposta.get_data(as_text=True)
    assert 'localStorage.setItem' in script
    assert 'localStorage.getItem(CHAVE_CARRINHO_CATALOGO)' in script
    assert "fetch('/api/pedidos/convidado'" in script
    assert 'window.location.href = dados.url_whatsapp' in script
    assert 'window.prompt' not in script
    assert 'window.alert' not in script
    assert 'if (total < 500)' in script
    assert 'confirmarEnvioPedido' in script
    assert "catalogCustomerWhatsapp" in script


def test_admin_desconto_em_lote_valida_todos_antes_de_alterar(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()

    with app.app_context():
        produtos = [
            Produto(
                codigo='LOTE-001',
                nome='Produto válido',
                preco=100,
                etiqueta='NOVO',
                imagem_url='img/produto.jpg',
                variantes='[{"cor":"Preto","tamanhos":[{"nome":"M","estoque":1,"preco":100}]}]',
            ),
            Produto(
                codigo='LOTE-002',
                nome='Produto sem preço',
                preco=0,
                etiqueta='NOVO',
                imagem_url='img/produto.jpg',
                variantes='[{"cor":"Preto","tamanhos":[{"nome":"M","estoque":1,"preco":0}]}]',
            ),
        ]
        db.session.add_all(produtos)
        db.session.commit()
        ids = [produto.id for produto in produtos]

    with app.test_client() as client:
        with client.session_transaction() as sessao:
            sessao['admin_logado'] = True
        resposta = client.post('/api/admin/produtos/desconto-lote', json={
            'ids': ids,
            'acao': 'aplicar',
            'tipo': 'percentual',
            'valor': 20,
        })

    assert resposta.status_code == 400
    with app.app_context():
        assert all(not produto.em_promocao and produto.preco_promocional is None for produto in Produto.query.order_by(Produto.id))

    with app.test_client() as client:
        with client.session_transaction() as sessao:
            sessao['admin_logado'] = True
        aplicar = client.post('/api/admin/produtos/desconto-lote', json={
            'ids': [ids[0]],
            'acao': 'aplicar',
            'tipo': 'percentual',
            'valor': 20,
        })
        assert aplicar.status_code == 200 and aplicar.get_json()['sucesso'] is True
        with app.app_context():
            produto_aplicado = db.session.get(Produto, ids[0])
            assert produto_aplicado.em_promocao is True
            assert produto_aplicado.preco_promocional == 80
        remover = client.post('/api/admin/produtos/desconto-lote', json={
            'ids': [ids[0]],
            'acao': 'remover',
        })

    assert remover.status_code == 200 and remover.get_json()['sucesso'] is True
    with app.app_context():
        produto = db.session.get(Produto, ids[0])
        assert produto.em_promocao is False
        assert produto.preco_promocional is None


def test_admin_altera_promocoes_por_referencia_e_estoque_zero_em_lote(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()

    with app.app_context():
        produto = Produto(
            codigo='ESTOQUE-001',
            nome='Produto sem estoque',
            preco=80,
            etiqueta='NOVO',
            imagem_url='img/produto.jpg',
            variantes='[{"cor":"Preto","tamanhos":[{"nome":"M","estoque":0,"preco":80}]}]',
        )
        db.session.add(produto)
        db.session.commit()
        produto_id = produto.id

    with app.test_client() as client:
        with client.session_transaction() as sessao:
            sessao['admin_logado'] = True
        adicionar = client.post('/api/admin/produtos/promocao', json={
            'referencia': 'estoque-001',
            'acao': 'adicionar',
        })
        remover = client.post('/api/admin/produtos/promocao', json={
            'id': produto_id,
            'acao': 'remover',
        })
        inativar = client.post('/api/admin/produtos/estoque-zero', json={'acao': 'inativar'})
        ativar = client.post('/api/admin/produtos/estoque-zero', json={'acao': 'ativar'})

    assert adicionar.status_code == 200 and adicionar.get_json()['sucesso'] is True
    assert remover.status_code == 200 and remover.get_json()['sucesso'] is True
    assert inativar.get_json()['afetados'] == 1
    assert ativar.get_json()['afetados'] == 1
    with app.app_context():
        produto = db.session.get(Produto, produto_id)
        assert produto.em_promocao is False
        assert produto.preco_promocional is None
        assert produto.ativo is True


def test_admin_pode_ativar_e_inativar_um_produto(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()

    with app.app_context():
        produto = Produto(
            codigo='STATUS-001',
            nome='Produto com status',
            preco=50,
            etiqueta='NOVO',
            imagem_url='img/produto.jpg',
            ativo=False,
        )
        db.session.add(produto)
        db.session.commit()
        produto_id = produto.id

    with app.test_client() as client:
        with client.session_transaction() as sessao:
            sessao['admin_logado'] = True
        ativar = client.post(f'/api/admin/produtos/{produto_id}/status', json={'ativo': True})
        inativar = client.post(f'/api/admin/produtos/{produto_id}/status', json={'ativo': False})

    assert ativar.status_code == 200 and ativar.get_json() == {'sucesso': True, 'ativo': True}
    assert inativar.status_code == 200 and inativar.get_json() == {'sucesso': True, 'ativo': False}
    with app.app_context():
        produto = db.session.get(Produto, produto_id)
        assert produto.ativo is False
