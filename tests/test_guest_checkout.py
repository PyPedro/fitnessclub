import json
import sqlite3
from unittest.mock import patch

from app import create_app, db
from app.models import Pedido, Produto, Usuario
from sqlalchemy import inspect


def _criar_app_convidado(monkeypatch, estoque=12):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()
    app.config['TESTING'] = True

    with app.app_context():
        db.drop_all()
        db.create_all()
        produto = Produto(
            codigo='GUEST-001',
            nome='Calça jeans promocional',
            preco=80,
            etiqueta='TESTE',
            imagem_url='img/produto.jpg',
            em_promocao=True,
            preco_promocional=55,
            variantes=json.dumps([{
                'cor': 'Azul',
                'tamanhos': [{'nome': 'M', 'estoque': estoque, 'preco': 80}],
            }]),
        )
        db.session.add(produto)
        db.session.commit()
        return app, produto.id


def _item(produto_id, quantidade):
    return {
        'cartId': f'{produto_id}_Azul_M',
        'id': produto_id,
        'nome': 'Nome enviado pelo navegador não é confiável',
        'tamanho': 'M',
        'cor': 'Azul',
        'preco': 1,
        'quantidade': quantidade,
    }


def test_checkout_convidado_cria_pedido_promocional_visivel_no_kanban(monkeypatch):
    app, produto_id = _criar_app_convidado(monkeypatch)

    with app.test_client() as client:
        resposta = client.post('/api/pedidos/convidado', json={
            'nome': 'Cliente convidado',
            'whatsapp': '(81) 99999-9999',
            'carrinho': [_item(produto_id, 10)],
        })

        assert resposta.status_code == 201
        resultado = resposta.get_json()
        assert resultado['sucesso'] is True
        assert resultado['url_whatsapp'].startswith('https://wa.me/5581994597999?text=')

        with client.session_transaction() as sessao:
            sessao['admin_logado'] = True

        pedidos = client.get('/api/admin/pedidos').get_json()
        assert len(pedidos) == 1
        assert pedidos[0]['status'] == 'ABERTO'
        assert pedidos[0]['origem'] == 'SITE'
        assert pedidos[0]['forma_pagamento'] is None
        assert pedidos[0]['cliente'] == 'Cliente convidado'
        assert pedidos[0]['whatsapp'] == '81999999999'
        assert pedidos[0]['total'] == 550
        assert pedidos[0]['itens'][0]['preco'] == 55
        assert pedidos[0]['itens'][0]['nome'] == 'Calça jeans promocional'

        usuarios = client.get('/api/admin/usuarios').get_json()
        assert usuarios == []
        atualizado = client.post('/api/admin/pedidos/atualizar-status', json={
            'id': pedidos[0]['id'],
            'status': 'PAGAMENTO',
        })
        assert atualizado.get_json()['sucesso'] is True

    with app.app_context():
        pedido = Pedido.query.one()
        produto = Produto.query.get(produto_id)
        cliente = Usuario.query.one()
        assert pedido.status == 'PAGAMENTO'
        assert pedido.cliente_nome == 'Cliente convidado'
        assert pedido.cliente_whatsapp == '81999999999'
        assert cliente.whatsapp == '81999999999'
        assert produto.variantes_config[0]['tamanhos'][0]['estoque'] == 2


def test_checkout_convidado_rejeita_contato_invalido_e_falta_de_estoque(monkeypatch):
    app, produto_id = _criar_app_convidado(monkeypatch, estoque=5)

    with app.test_client() as client:
        contato_invalido = client.post('/api/pedidos/convidado', json={
            'nome': 'Cliente convidado',
            'whatsapp': '123',
            'carrinho': [_item(produto_id, 1)],
        })
        estoque_insuficiente = client.post('/api/pedidos/convidado', json={
            'nome': 'Cliente convidado',
            'whatsapp': '81999999999',
            'carrinho': [_item(produto_id, 6)],
        })

    assert contato_invalido.status_code == 400
    assert estoque_insuficiente.status_code == 409
    with app.app_context():
        assert Pedido.query.count() == 0
        assert Usuario.query.count() == 0
        assert Produto.query.get(produto_id).variantes_config[0]['tamanhos'][0]['estoque'] == 5


def test_checkout_autenticado_mantem_integracao_com_mercado_pago(monkeypatch):
    app, produto_id = _criar_app_convidado(monkeypatch)
    app.config['MERCADO_PAGO_ACCESS_TOKEN'] = 'TEST-TOKEN'

    with app.app_context():
        usuario = Usuario(
            nome='Cliente cadastrado',
            email='cliente-cadastrado@teste.com',
            senha='hash',
            whatsapp='81988888888',
        )
        item = _item(produto_id, 7)
        item['preco'] = 80
        db.session.add(usuario)
        db.session.flush()
        db.session.add(Pedido(
            usuario_id=usuario.id,
            status='ABERTO',
            itens=json.dumps([item]),
            valor_total=560,
        ))
        usuario_id = usuario.id
        db.session.commit()

    with app.test_client() as client:
        with client.session_transaction() as sessao:
            sessao['_user_id'] = str(usuario_id)
            sessao['_fresh'] = True

        with patch('app.routes.requests.post') as mock_post:
            mock_post.return_value.status_code = 201
            mock_post.return_value.json.return_value = {'init_point': 'https://pagamento.teste/checkout'}
            resposta = client.post('/checkout-infinitepay', json={'frete': 0})

    assert resposta.status_code == 200
    assert resposta.get_json()['url_pagamento'] == 'https://pagamento.teste/checkout'


def test_migracao_aditiva_preserva_pedidos_legados(monkeypatch, tmp_path):
    caminho_banco = tmp_path / 'legado.db'
    conexao = sqlite3.connect(caminho_banco)
    conexao.executescript("""
        CREATE TABLE usuario (
            id INTEGER PRIMARY KEY,
            nome VARCHAR(100) NOT NULL,
            email VARCHAR(120) NOT NULL UNIQUE,
            senha VARCHAR(200) NOT NULL,
            whatsapp VARCHAR(20),
            cliente_especial BOOLEAN NOT NULL DEFAULT FALSE
        );
        CREATE TABLE pedido (
            id INTEGER PRIMARY KEY,
            usuario_id INTEGER NOT NULL,
            status VARCHAR(50),
            itens TEXT,
            valor_total FLOAT,
            frete_tipo VARCHAR(100),
            endereco VARCHAR(255),
            data_atualizacao DATETIME
        );
        INSERT INTO usuario (id, nome, email, senha) VALUES (1, 'Cliente antigo', 'antigo@teste.com', 'hash');
        INSERT INTO pedido (id, usuario_id, status, itens, valor_total) VALUES (1, 1, 'ABERTO', '[]', 0);
    """)
    conexao.close()
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{str(caminho_banco).replace(chr(92), "/")}')
    app = create_app()

    with app.app_context():
        colunas = {coluna['name'] for coluna in inspect(db.engine).get_columns('pedido')}
        pedido = Pedido.query.get(1)
        status = pedido.status
        nome_cliente = pedido.cliente_nome
        origem = pedido.origem
        desconto = pedido.desconto

    assert {'cliente_nome', 'cliente_whatsapp', 'origem', 'forma_pagamento', 'desconto'}.issubset(colunas)
    assert status == 'ABERTO'
    assert nome_cliente is None
    assert origem == 'SITE'
    assert desconto == 0
