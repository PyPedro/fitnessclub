import json

from app import create_app, db
from app.models import Pedido, Produto, Usuario


def _app_com_produto_pdv(monkeypatch, estoque=8):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()
    app.config['TESTING'] = True
    with app.app_context():
        produto = Produto(
            codigo='PDV-001',
            nome='Calça para PDV',
            preco=80,
            etiqueta='TESTE',
            imagem_url='img/produto.jpg',
            em_promocao=True,
            preco_promocional=55,
            variantes=json.dumps([{
                'cor': 'Azul',
                'tamanhos': [
                    {'nome': 'M', 'estoque': estoque, 'preco': 80},
                    {'nome': 'G', 'estoque': 3, 'preco': 90},
                ],
            }]),
        )
        db.session.add(produto)
        db.session.commit()
        return app, produto.id


def _cliente_admin(app):
    cliente = app.test_client()
    with cliente.session_transaction() as sessao:
        sessao['admin_logado'] = True
    return cliente


def test_pdv_registra_venda_promocional_com_desconto_e_baixa_estoque(monkeypatch):
    app, produto_id = _app_com_produto_pdv(monkeypatch)
    cliente = _cliente_admin(app)

    resposta = cliente.post('/api/admin/pdv/venda', json={
        'cliente_nome': '  Cliente   Presencial ',
        'cliente_whatsapp': '(81) 99999-9999',
        'forma_pagamento': 'pix',
        'desconto': {'tipo': 'percentual', 'valor': 20},
        'itens': [
            {'produto_id': produto_id, 'cor': 'Azul', 'tamanho': 'M', 'quantidade': 2},
            {'produto_id': produto_id, 'cor': 'Azul', 'tamanho': 'M', 'quantidade': 1},
        ],
    })

    assert resposta.status_code == 201
    dados = resposta.get_json()
    assert dados['subtotal'] == 165
    assert dados['desconto'] == 33
    assert dados['total'] == 132
    assert dados['itens'][0]['preco'] == 55
    assert dados['itens'][0]['quantidade'] == 3

    pedidos = cliente.get('/api/admin/pedidos').get_json()
    assert len(pedidos) == 1
    assert pedidos[0]['status'] == 'CONCLUIDO'
    assert pedidos[0]['origem'] == 'PDV'
    assert pedidos[0]['forma_pagamento'] == 'Pix'
    assert pedidos[0]['desconto'] == 33
    assert pedidos[0]['cliente'] == 'Cliente Presencial'
    assert pedidos[0]['whatsapp'] == '81999999999'
    assert cliente.get('/api/admin/usuarios').get_json() == []
    dashboard = cliente.get('/api/admin/dashboard').get_json()
    marketing = cliente.get('/api/admin/marketing').get_json()
    assert dashboard['kpis']['faturamento'] == 132
    assert dashboard['kpis']['pecas_vendidas'] == 3
    assert marketing['funil']['pagos'] == 1
    assert marketing['usuarios'] == []

    with app.app_context():
        pedido = Pedido.query.one()
        produto = db.session.get(Produto, produto_id)
        usuario_sistema = Usuario.query.one()
        assert pedido.valor_total == 132
        assert pedido.origem == 'PDV'
        assert pedido.forma_pagamento == 'Pix'
        assert pedido.desconto == 33
        assert usuario_sistema.email == 'guest+pdv@checkout.invalid'
        azul = produto.variantes_config[0]
        assert next(item for item in azul['tamanhos'] if item['nome'] == 'M')['estoque'] == 5
        assert produto.estoque_m == 5


def test_pdv_usa_venda_balcao_e_rejeita_estoque_insuficiente_sem_alterar_dados(monkeypatch):
    app, produto_id = _app_com_produto_pdv(monkeypatch, estoque=2)
    cliente = _cliente_admin(app)

    resposta = cliente.post('/api/admin/pdv/venda', json={
        'forma_pagamento': 'dinheiro',
        'itens': [{'produto_id': produto_id, 'cor': 'Azul', 'tamanho': 'M', 'quantidade': 3}],
    })

    assert resposta.status_code == 409
    assert 'Estoque insuficiente' in resposta.get_json()['mensagem']
    with app.app_context():
        assert Pedido.query.count() == 0
        assert Usuario.query.count() == 0
        produto = db.session.get(Produto, produto_id)
        assert produto.variantes_config[0]['tamanhos'][0]['estoque'] == 2


def test_pdv_aceita_desconto_em_reais_e_cliente_opcional(monkeypatch):
    app, produto_id = _app_com_produto_pdv(monkeypatch)
    cliente = _cliente_admin(app)

    resposta = cliente.post('/api/admin/pdv/venda', json={
        'forma_pagamento': 'dinheiro',
        'desconto': {'tipo': 'valor', 'valor': 10},
        'itens': [{'produto_id': produto_id, 'cor': 'Azul', 'tamanho': 'M', 'quantidade': 1}],
    })

    assert resposta.status_code == 201
    dados = resposta.get_json()
    assert dados['cliente'] == 'Venda Balcão'
    assert dados['subtotal'] == 55
    assert dados['desconto'] == 10
    assert dados['total'] == 45
    pedidos = cliente.get('/api/admin/pedidos').get_json()
    assert pedidos[0]['cliente'] == 'Venda Balcão'
    assert pedidos[0]['whatsapp'] is None
    assert cliente.get('/api/admin/usuarios').get_json() == []


def test_pdv_rejeita_desconto_maior_que_subtotal_e_forma_invalida(monkeypatch):
    app, produto_id = _app_com_produto_pdv(monkeypatch)
    cliente = _cliente_admin(app)
    payload = {
        'forma_pagamento': 'pix',
        'desconto': {'tipo': 'valor', 'valor': 1000},
        'itens': [{'produto_id': produto_id, 'cor': 'Azul', 'tamanho': 'M', 'quantidade': 1}],
    }

    desconto_excessivo = cliente.post('/api/admin/pdv/venda', json=payload)
    forma_invalida = cliente.post('/api/admin/pdv/venda', json={
        **payload,
        'forma_pagamento': ['pix'],
        'desconto': {'tipo': 'valor', 'valor': 0},
    })

    assert desconto_excessivo.status_code == 400
    assert forma_invalida.status_code == 400
    with app.app_context():
        assert Pedido.query.count() == 0
        assert Usuario.query.count() == 0


def test_pdv_exige_sessao_administrativa(monkeypatch):
    app, produto_id = _app_com_produto_pdv(monkeypatch)
    with app.test_client() as cliente:
        resposta = cliente.post('/api/admin/pdv/venda', json={
            'forma_pagamento': 'pix',
            'itens': [{'produto_id': produto_id, 'cor': 'Azul', 'tamanho': 'M', 'quantidade': 1}],
        })

    assert resposta.status_code == 401


def test_admin_renderiza_contagem_rapida_e_pdv(monkeypatch):
    app, _ = _app_com_produto_pdv(monkeypatch)
    cliente = _cliente_admin(app)

    resposta = cliente.get('/admin')

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'id="page-contagem-rapida"' in html
    assert 'id="page-pdv"' in html
    assert 'id="pdv-barra-fixa"' in html
    assert 'Contagem Rápida' in html
    assert 'Finalizar Venda' in html
