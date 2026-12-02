import json

from app import create_app, db
from app.models import Produto


def _app_com_produto(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()
    app.config['TESTING'] = True
    with app.app_context():
        produto = Produto(
            codigo='COUNT-01',
            nome='Produto de contagem',
            preco=50,
            etiqueta='TESTE',
            imagem_url='img/produto.jpg',
            variantes=json.dumps([
                {
                    'cor': 'Azul',
                    'tamanhos': [
                        {'nome': 'M', 'estoque': 3, 'preco': 50},
                        {'nome': 'G', 'estoque': 2, 'preco': 50},
                    ],
                },
                {
                    'cor': 'Preto',
                    'tamanhos': [
                        {'nome': 'M', 'estoque': 4, 'preco': 50},
                        {'nome': 'G', 'estoque': 1, 'preco': 50},
                    ],
                },
            ]),
        )
        db.session.add(produto)
        db.session.commit()
        return app, produto.id


def test_contagem_rapida_substitui_e_soma_estoque_da_variacao(monkeypatch):
    app, produto_id = _app_com_produto(monkeypatch)
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True

        substituir = client.post('/api/admin/estoque/contagem', json={
            'produto_id': produto_id,
            'cor': 'Azul',
            'tamanho': 'M',
            'quantidade': 6,
            'modo': 'substituir',
            'estoque_esperado': 3,
        })
        somar = client.post('/api/admin/estoque/contagem', json={
            'produto_id': produto_id,
            'cor': 'Azul',
            'tamanho': 'M',
            'quantidade': 2,
            'modo': 'somar',
            'estoque_esperado': 6,
        })
        desfazer = client.post('/api/admin/estoque/contagem', json={
            'produto_id': produto_id,
            'cor': 'Azul',
            'tamanho': 'M',
            'quantidade': 6,
            'modo': 'substituir',
            'estoque_esperado': 8,
        })

    assert substituir.status_code == 200
    assert substituir.get_json()['estoque_atual'] == 6
    assert somar.status_code == 200
    assert somar.get_json()['estoque_anterior'] == 6
    assert somar.get_json()['estoque_atual'] == 8
    assert desfazer.status_code == 200
    assert desfazer.get_json()['estoque_atual'] == 6
    with app.app_context():
        produto = db.session.get(Produto, produto_id)
        azul = next(variante for variante in produto.variantes_config if variante['cor'] == 'Azul')
        preto = next(variante for variante in produto.variantes_config if variante['cor'] == 'Preto')
        assert next(item for item in azul['tamanhos'] if item['nome'] == 'M')['estoque'] == 6
        assert next(item for item in preto['tamanhos'] if item['nome'] == 'M')['estoque'] == 4
        assert produto.estoque_m == 10


def test_contagem_rapida_rejeita_saldo_desatualizado_e_quantidade_invalida(monkeypatch):
    app, produto_id = _app_com_produto(monkeypatch)
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True
        saldo_desatualizado = client.post('/api/admin/estoque/contagem', json={
            'produto_id': produto_id,
            'cor': 'Azul',
            'tamanho': 'M',
            'quantidade': 9,
            'modo': 'substituir',
            'estoque_esperado': 2,
        })
        quantidade_decimal = client.post('/api/admin/estoque/contagem', json={
            'produto_id': produto_id,
            'cor': 'Azul',
            'tamanho': 'M',
            'quantidade': 1.5,
            'modo': 'somar',
        })
        tamanho_invalido = client.post('/api/admin/estoque/contagem', json={
            'produto_id': produto_id,
            'cor': 'Azul',
            'tamanho': 'Tamanho inexistente',
            'quantidade': 1,
            'modo': 'somar',
        })

    assert saldo_desatualizado.status_code == 409
    assert quantidade_decimal.status_code == 400
    assert tamanho_invalido.status_code == 409
    with app.app_context():
        produto = db.session.get(Produto, produto_id)
        azul = next(variante for variante in produto.variantes_config if variante['cor'] == 'Azul')
        assert next(item for item in azul['tamanhos'] if item['nome'] == 'M')['estoque'] == 3


def test_contagem_rapida_exige_sessao_administrativa(monkeypatch):
    app, produto_id = _app_com_produto(monkeypatch)
    with app.test_client() as client:
        resposta = client.post('/api/admin/estoque/contagem', json={
            'produto_id': produto_id,
            'cor': 'Azul',
            'tamanho': 'M',
            'quantidade': 1,
            'modo': 'somar',
        })

    assert resposta.status_code == 401


def test_contagem_rapida_cria_tamanho_ou_cor_e_salva_o_saldo(monkeypatch):
    app, produto_id = _app_com_produto(monkeypatch)
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True

        tamanho_novo = client.post('/api/admin/estoque/contagem', json={
            'produto_id': produto_id,
            'cor': 'Azul',
            'tamanho': '38',
            'quantidade': 5,
            'modo': 'substituir',
            'criar_variacao': True,
        })
        cor_nova = client.post('/api/admin/estoque/contagem', json={
            'produto_id': produto_id,
            'cor': 'Verde',
            'tamanho': '38',
            'quantidade': 2,
            'modo': 'somar',
            'criar_variacao': True,
        })
        combinacao_duplicada = client.post('/api/admin/estoque/contagem', json={
            'produto_id': produto_id,
            'cor': 'Verde',
            'tamanho': '38',
            'quantidade': 9,
            'modo': 'substituir',
            'criar_variacao': True,
        })

    assert tamanho_novo.status_code == 200
    assert tamanho_novo.get_json()['variacao_criada'] is True
    assert tamanho_novo.get_json()['estoque_atual'] == 5
    assert cor_nova.status_code == 200
    assert cor_nova.get_json()['estoque_atual'] == 2
    assert combinacao_duplicada.status_code == 409
    with app.app_context():
        produto = db.session.get(Produto, produto_id)
        azul = next(variante for variante in produto.variantes_config if variante['cor'] == 'Azul')
        verde = next(variante for variante in produto.variantes_config if variante['cor'] == 'Verde')
        assert next(item for item in azul['tamanhos'] if item['nome'] == '38')['estoque'] == 5
        assert next(item for item in verde['tamanhos'] if item['nome'] == '38')['estoque'] == 2


def test_contagem_rapida_cadastra_produto_sem_foto_e_com_saldos_usados_pelo_pdv(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()
    app.config['TESTING'] = True
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True

        cadastro = client.post('/api/admin/estoque/contagem/produto', json={
            'codigo': 'COUNT-NOVO',
            'nome': 'Calça de balanço',
            'preco': '89.90',
            'ativo': True,
            'variantes': [
                {'cor': 'Azul', 'tamanhos': [
                    {'nome': 'M', 'quantidade': 5},
                    {'nome': 'G', 'quantidade': 2},
                ]},
                {'cor': 'Preto', 'tamanhos': [
                    {'nome': 'M', 'quantidade': 3},
                ]},
            ],
        })

        assert cadastro.status_code == 201
        dados_cadastro = cadastro.get_json()
        produto_id = dados_cadastro['produto_id']
        assert dados_cadastro['variantes'][0]['tamanhos'][0]['estoque'] == 5
        rascunho = client.post('/api/admin/estoque/contagem/produto', json={
            'codigo': 'COUNT-RASCUNHO',
            'nome': 'Produto sem foto',
            'preco': '49.90',
            'ativo': False,
            'variantes': [{'cor': None, 'tamanhos': [{'nome': 'P', 'quantidade': 0}]}],
        })
        assert rascunho.status_code == 201

        produtos = client.get('/api/admin/produtos').get_json()
        produto_api = next(produto for produto in produtos if produto['id'] == produto_id)
        assert produto_api['ativo'] is True
        assert produto_api['imagem_url'] == 'img/default.jpg'
        produto_rascunho = next(produto for produto in produtos if produto['codigo'] == 'COUNT-RASCUNHO')
        assert produto_rascunho['ativo'] is False

        venda = client.post('/api/admin/pdv/venda', json={
            'forma_pagamento': 'pix',
            'itens': [{
                'produto_id': produto_id,
                'cor': 'Azul',
                'tamanho': 'M',
                'quantidade': 1,
            }],
        })

    assert venda.status_code == 201
    with app.app_context():
        produto = db.session.get(Produto, produto_id)
        azul = next(variante for variante in produto.variantes_config if variante['cor'] == 'Azul')
        preto = next(variante for variante in produto.variantes_config if variante['cor'] == 'Preto')
        assert next(item for item in azul['tamanhos'] if item['nome'] == 'M')['estoque'] == 4
        assert next(item for item in preto['tamanhos'] if item['nome'] == 'M')['estoque'] == 3
        assert produto.estoque_m == 7


def test_cadastro_rapido_rejeita_referencia_duplicada_e_grade_invalida(monkeypatch):
    app, _ = _app_com_produto(monkeypatch)
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True

        dados = {
            'codigo': 'COUNT-01',
            'nome': 'Produto duplicado',
            'preco': 50,
            'ativo': False,
            'variantes': [{'cor': None, 'tamanhos': [{'nome': 'P', 'quantidade': 1}]}],
        }
        duplicado = client.post('/api/admin/estoque/contagem/produto', json=dados)
        dados['codigo'] = 'COUNT-NOVO'
        dados['variantes'] = [{'cor': 'Azul', 'tamanhos': [
            {'nome': 'M', 'quantidade': 1},
            {'nome': 'm', 'quantidade': 2},
        ]}]
        grade_repetida = client.post('/api/admin/estoque/contagem/produto', json=dados)

    assert duplicado.status_code == 409
    assert grade_repetida.status_code == 400
    with app.app_context():
        assert Produto.query.filter_by(codigo='COUNT-NOVO').first() is None
