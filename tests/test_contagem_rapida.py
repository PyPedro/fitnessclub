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
