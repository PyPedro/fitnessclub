import csv
import io
import json

from app import create_app, db
from app.models import Produto


def _criar_csv(linhas, campos=None, delimitador=';'):
    buffer = io.StringIO()
    campos = campos or [
        'Nome', 'Preço', 'referencia', 'Estoque-Saldo',
        'Variacao1', 'Variavel1', 'Variacao2', 'Variavel2',
        'Variacao3', 'Variavel3', 'Variacao4', 'Variavel4',
    ]
    escritor = csv.DictWriter(buffer, fieldnames=campos, delimiter=delimitador)
    escritor.writeheader()
    escritor.writerows(linhas)
    return io.BytesIO(buffer.getvalue().encode('utf-8-sig'))


def test_importar_csv_cria_produtos_com_variantes_e_estoque(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()
    app.config['TESTING'] = True
    linhas = [
        {
            'Nome': 'Produto de teste', 'Preço': '29.90', 'referencia': 'CSV-001',
            'Estoque-Saldo': '3', 'Variacao1': 'GRADE', 'Variavel1': 'M',
            'Variacao2': 'Cores disponíveis', 'Variavel2': 'Azul',
        },
        {
            'Nome': 'Produto de teste', 'Preço': '29.90', 'referencia': 'CSV-001',
            'Estoque-Saldo': '4', 'Variacao1': 'GRADE', 'Variavel1': 'G',
            'Variacao2': 'Cores disponíveis', 'Variavel2': 'Preto',
        },
    ]

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True
        resposta = client.post(
            '/admin/importar-csv',
            data={'arquivo': (_criar_csv(linhas), 'produtos.csv')},
            content_type='multipart/form-data',
            follow_redirects=True,
        )

    assert resposta.status_code == 200
    assert '1 produtos importados' in resposta.get_data(as_text=True)
    with app.app_context():
        produto = Produto.query.filter_by(codigo='CSV-001').one()
        assert produto.preco == 29.90
        assert produto.estoque_m == 3
        assert produto.estoque_g == 4
        assert json.loads(produto.cores) == ['Azul', 'Preto']
        variantes = json.loads(produto.variantes)
        assert variantes == [
            {'cor': 'Azul', 'tamanhos': [{'nome': 'M', 'estoque': 3, 'preco': 29.9}]},
            {'cor': 'Preto', 'tamanhos': [{'nome': 'G', 'estoque': 4, 'preco': 29.9}]},
        ]


def test_importa_formato_exportado_completo_com_colunas_extras_e_csv_excel(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()
    app.config['TESTING'] = True
    campos = [
        'Nome', 'Preço', 'Descrição', 'referencia', 'Categoria',
        'Embalagem-Largura', 'Embalagem-Altura', 'Embalagem-Comprimento',
        'Embalagem-Peso', 'Embalagem-Transporte', 'Estoque-Saldo',
        'Variacao1', 'Variavel1', 'Variacao2', 'Variavel2',
        'Variacao3', 'Variavel3', 'Variacao4', 'Variavel4',
        'Fiscal-NCM', 'Fiscal-CEST', 'Fiscal-Origem', 'Fiscal-Unidade',
        'Fiscal-PesoLiquido', 'Fiscal-PesoBruto',
    ]
    linhas = [{
        'Nome': 'Calça jeans teste', 'Preço': '62,00',
        'Descrição': '<p>Produto, descrição</p>', 'referencia': 'CSV-004',
        'Categoria': 'Jeans masculino', 'Embalagem-Largura': '35',
        'Embalagem-Altura': '3', 'Embalagem-Comprimento': '32',
        'Embalagem-Peso': '1.00', 'Embalagem-Transporte': 'caixa',
        'Estoque-Saldo': '77', 'Variacao1': 'GRADS', 'Variavel1': '40',
        'Variacao2': '', 'Variavel2': '',
    }]
    arquivo = _criar_csv(linhas, campos=campos, delimitador=',').getvalue().decode('utf-8-sig').encode('cp1252')

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True
        resposta = client.post(
            '/admin/importar-csv?formato=json',
            data={'arquivo': (io.BytesIO(arquivo), 'produtos.csv')},
            content_type='multipart/form-data',
        )

    assert resposta.status_code == 200
    assert resposta.get_json()['sucesso'] is True
    with app.app_context():
        produto = Produto.query.filter_by(codigo='CSV-004').one()
        assert produto.preco == 62
        assert json.loads(produto.grade) == [{'nome': '40', 'estoque': 77, 'preco': 62}]


def test_importa_formato_com_codigo_da_planilha_de_estoque(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()
    app.config['TESTING'] = True
    campos = [
        'Nome', 'Preço', 'Descrição', 'Código', 'Categoria',
        'Embalagem-Largura', 'Embalagem-Altura', 'Embalagem-Comprimento',
        'Embalagem-Peso', 'Embalagem-Transporte', 'Estoque-Saldo',
        'Variacao1', 'Variavel1', 'Variacao2', 'Variavel2',
    ]
    linhas = [
        {
            'Nome': 'Calça jeans', 'Preço': '62,00', 'Descrição': '<p>Calça azul</p>',
            'Código': 'JEANS-001', 'Categoria': 'Jeans masculino',
            'Embalagem-Largura': '35', 'Embalagem-Altura': '3',
            'Embalagem-Comprimento': '32', 'Embalagem-Peso': '1.00',
            'Embalagem-Transporte': 'caixa', 'Estoque-Saldo': '8',
            'Variacao1': 'GRADS', 'Variavel1': '40',
            'Variacao2': 'Cores disponíveis', 'Variavel2': 'BEGE',
        },
        {
            'Nome': 'Calça jeans', 'Preço': '62,00', 'Descrição': '<p>Calça preta</p>',
            'Código': 'JEANS-001', 'Categoria': 'Jeans masculino',
            'Embalagem-Largura': '35', 'Embalagem-Altura': '3',
            'Embalagem-Comprimento': '32', 'Embalagem-Peso': '1.00',
            'Embalagem-Transporte': 'caixa', 'Estoque-Saldo': '5',
            'Variacao1': 'GRADS', 'Variavel1': '42',
            'Variacao2': 'Cores disponíveis', 'Variavel2': 'PRETO',
        },
    ]

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True
        resposta = client.post(
            '/admin/importar-csv?formato=json',
            data={'arquivo': (_criar_csv(linhas, campos=campos), 'estoque.csv')},
            content_type='multipart/form-data',
        )

    assert resposta.status_code == 200
    assert resposta.get_json()['sucesso'] is True
    with app.app_context():
        produto = Produto.query.filter_by(codigo='JEANS-001').one()
        assert produto.preco == 62
        assert json.loads(produto.cores) == ['BEGE', 'PRETO']
        assert json.loads(produto.variantes) == [
            {'cor': 'BEGE', 'tamanhos': [{'nome': '40', 'estoque': 8, 'preco': 62}]},
            {'cor': 'PRETO', 'tamanhos': [{'nome': '42', 'estoque': 5, 'preco': 62}]},
        ]


def test_baixar_modelo_csv_no_painel(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True
        resposta = client.get('/admin/modelo-csv')

    conteudo = resposta.get_data(as_text=True)
    assert resposta.status_code == 200
    assert resposta.mimetype == 'text/csv'
    assert resposta.headers['Content-Disposition'].startswith('attachment;')
    assert resposta.headers['Content-Disposition'] == 'attachment; filename="modelo-importacao-estoque.csv"'
    assert conteudo.startswith('\ufeffNome;Preço;Descrição;Código;Categoria;')
    assert 'Estoque-Saldo;Variacao1;Variavel1;Variacao2;Variavel2' in conteudo


def test_importar_csv_falha_sem_gravar_se_houver_dado_invalido(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()
    app.config['TESTING'] = True
    linhas = [{
        'Nome': 'Produto inválido', 'Preço': 'valor inválido', 'referencia': 'CSV-002',
        'Estoque-Saldo': '5', 'Variacao1': 'GRADE', 'Variavel1': 'M',
    }]

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True
        resposta = client.post(
            '/admin/importar-csv',
            data={'arquivo': (_criar_csv(linhas), 'produtos.csv')},
            content_type='multipart/form-data',
            follow_redirects=True,
        )

    assert resposta.status_code == 200
    assert 'Não foi possível importar o CSV' in resposta.get_data(as_text=True)
    with app.app_context():
        assert Produto.query.filter_by(codigo='CSV-002').count() == 0


def test_importacao_em_lote_aceita_csv_e_retorna_json(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()
    app.config['TESTING'] = True
    linhas = [{
        'Nome': 'Produto do botão em lote', 'Preço': '15.00', 'referencia': 'CSV-003',
        'Estoque-Saldo': '2', 'Variacao1': 'GRADE', 'Variavel1': 'P',
    }]

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True
        resposta = client.post(
            '/admin/importar-csv?formato=json',
            data={'arquivo': (_criar_csv(linhas), 'produtos.csv')},
            content_type='multipart/form-data',
        )

    assert resposta.status_code == 200
    assert resposta.get_json() == {
        'sucesso': True,
        'mensagem': 'Importação concluída com sucesso: 1 produtos importados.',
        'produtos': 1,
    }
    with app.app_context():
        assert Produto.query.filter_by(codigo='CSV-003').one().estoque_p == 2


def test_rota_importacao_estoque_encaminha_csv_e_ignora_colunas_extras(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()
    app.config['TESTING'] = True
    campos = [
        'Nome', 'Preço', 'referencia', 'Estoque-Saldo',
        'Variacao1', 'Variavel1', 'Variacao2', 'Variavel2', 'Coluna extra', '',
    ]
    linhas = [
        {
            'Nome': 'Produto com valores brasileiros', 'Preço': '1.234,50',
            'referencia': 'CSV-005', 'Estoque-Saldo': '77,0',
            'Variacao1': 'GRADE', 'Variavel1': '40',
            'Coluna extra': 'ignorar este conteúdo',
        },
        {
            'Nome': 'Produto com valores vazios', 'Preço': '',
            'referencia': 'CSV-006', 'Estoque-Saldo': '',
            'Variacao1': 'GRADE', 'Variavel1': 'M',
        },
    ]

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True
        resposta = client.post(
            '/api/admin/importar-estoque',
            data={'arquivo': (_criar_csv(linhas, campos=campos), 'produtos.CSV')},
            content_type='multipart/form-data',
        )

    assert resposta.status_code == 200
    assert resposta.get_json()['sucesso'] is True
    with app.app_context():
        produto_brasileiro = Produto.query.filter_by(codigo='CSV-005').one()
        produto_vazio = Produto.query.filter_by(codigo='CSV-006').one()
        assert produto_brasileiro.preco == 1234.5
        assert json.loads(produto_brasileiro.grade) == [
            {'nome': '40', 'estoque': 77, 'preco': 1234.5},
        ]
        assert produto_vazio.preco == 0
        assert json.loads(produto_vazio.grade) == [
            {'nome': 'M', 'estoque': 0, 'preco': 0},
        ]


def test_rota_lote_reconhece_csv_com_extensao_txt_pelo_cabecalho(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()
    app.config['TESTING'] = True
    campos = [
        'ID', 'Nome', 'Preço', 'Descrição', 'Código', 'Categoria',
        'Embalagem-Largura', 'Embalagem-Altura', 'Embalagem-Comprimento',
        'Embalagem-Peso', 'Embalagem-Transporte', 'Estoque-Saldo',
        'Variacao1', 'Variavel1',
    ]
    linhas = [{
        'ID': '66e04b0e5e95e672b5635deb3',
        'Nome': 'Calça jeans masculina RF1199DPS',
        'Preço': '62.00',
        'Descrição': '<p>Calça jeans linha premium</p>',
        'Código': '1199DPS',
        'Categoria': 'Jeans masculino',
        'Embalagem-Largura': '35',
        'Embalagem-Altura': '3',
        'Embalagem-Comprimento': '32',
        'Embalagem-Peso': '1.00',
        'Embalagem-Transporte': 'caixa',
        'Estoque-Saldo': '76',
        'Variacao1': 'GRADS',
        'Variavel1': '40',
    }]

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True
        resposta = client.post(
            '/api/admin/importar-estoque',
            data={'arquivo': (_criar_csv(linhas, campos=campos), 'produtos.txt')},
            content_type='multipart/form-data',
        )

    assert resposta.status_code == 200
    assert resposta.get_json()['sucesso'] is True
    with app.app_context():
        produto = Produto.query.filter_by(codigo='1199DPS').one()
        assert produto.nome == 'Calça jeans masculina RF1199DPS'
        assert produto.preco == 62
        assert json.loads(produto.grade) == [{'nome': '40', 'estoque': 76, 'preco': 62}]


def test_rota_lote_reconhece_csv_com_extensao_txt_e_cabecalho_minimo(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()
    app.config['TESTING'] = True

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True
        resposta = client.post(
            '/api/admin/importar-estoque',
            data={
                'arquivo': (
                    io.BytesIO(
                        b'Nome;Pre\xc3\xa7o;referencia;Estoque-Saldo\n'
                        b'Produto de teste;10.00;007;5\n'
                    ),
                    'estoque.txt',
                ),
            },
            content_type='multipart/form-data',
        )

    assert resposta.status_code == 200
    assert resposta.get_json()['sucesso'] is True
    with app.app_context():
        produto = Produto.query.filter_by(codigo='007').one()
        assert produto.nome == 'Produto de teste'
        assert json.loads(produto.grade) == [{'nome': 'Único', 'estoque': 5, 'preco': 10}]


def test_formulario_de_importacao_csv_no_painel(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True
        resposta = client.get('/admin')

    html = resposta.get_data(as_text=True)
    assert resposta.status_code == 200
    assert 'action="/admin/importar-csv"' in html
    assert 'enctype="multipart/form-data"' in html
    assert 'type="file" accept=".csv" name="arquivo" required' in html
    assert 'href="/admin/modelo-csv"' in html
    assert 'download="modelo-importacao-estoque.csv"' in html
    assert 'Baixar modelo CSV' in html
    assert 'Importar CSV' in html
    assert "arquivo.name.toLocaleLowerCase().endsWith('.csv')" in html
    assert 'accept=".txt,.csv,.pdf,text/plain,application/pdf"' in html
    assert "arquivo.name.toLocaleLowerCase().endsWith('.pdf')" in html
    assert "'/api/admin/importar-catalogo-pdf'" in html
    assert "'/api/admin/importar-estoque'" in html
