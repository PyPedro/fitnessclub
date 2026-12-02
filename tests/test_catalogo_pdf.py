from io import BytesIO

import pymupdf
import pytest
from PIL import Image

from app import create_app, db
from app.catalogo_pdf import ler_catalogo_pdf
from app.models import Produto


def criar_pdf_catalogo(produtos):
    documento = pymupdf.open()
    for produto in produtos:
        pagina = documento.new_page(width=400, height=600)
        pagina.insert_text(
            (50, 50),
            f"FITNESS CLUB\nREF. {produto['referencia']}\n{produto['nome']}",
            fontsize=12,
        )
        foto = BytesIO()
        Image.new('RGB', (32, 48), color=produto.get('cor', 'red')).save(foto, format='JPEG')
        pagina.insert_image(pymupdf.Rect(40, 100, 300, 500), stream=foto.getvalue())
    conteudo = documento.tobytes()
    documento.close()
    return conteudo


def test_le_catalogo_pdf_com_nome_referencia_e_foto():
    conteudo = criar_pdf_catalogo([{'referencia': '015', 'nome': 'Regata Fitness'}])

    produto = ler_catalogo_pdf(conteudo)[0]

    assert produto['referencia'] == '015'
    assert produto['nome'] == 'Regata Fitness'
    assert produto['extensao'] in {'jpg', 'jpeg'}
    with Image.open(BytesIO(produto['imagem'])) as imagem:
        assert imagem.size == (32, 48)


def test_importa_catalogo_pdf_sem_alterar_referencias_existentes(monkeypatch, tmp_path):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    app = create_app()
    app.config['TESTING'] = True
    app.config['UPLOAD_FOLDER'] = str(tmp_path)

    with app.app_context():
        db.session.add(Produto(
            codigo='016',
            nome='Produto cadastrado manualmente',
            preco=45,
            etiqueta='EXISTENTE',
            imagem_url='img/default.jpg',
            estoque_p=3,
        ))
        db.session.commit()

    conteudo = criar_pdf_catalogo([
        {'referencia': '015', 'nome': 'Regata Fitness', 'cor': 'blue'},
        {'referencia': '016', 'nome': 'Nome do catálogo', 'cor': 'green'},
    ])
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True
        resposta = client.post(
            '/api/admin/importar-catalogo-pdf',
            data={'arquivo': (BytesIO(conteudo), 'catalogo.pdf')},
            content_type='multipart/form-data',
        )

    assert resposta.status_code == 200
    dados = resposta.get_json()
    assert dados['produtos'] == 1
    assert dados['ignorados'] == 1

    with app.app_context():
        novo = Produto.query.filter_by(codigo='015').one()
        existente = Produto.query.filter_by(codigo='016').one()
        assert novo.nome == 'Regata Fitness'
        assert novo.preco == 0
        assert novo.estoque_p == 0
        assert novo.imagem_url.startswith('uploads/')
        nome_imagem = novo.imagem_url.split('/', 1)[1]
        assert (tmp_path / nome_imagem).is_file()
        assert existente.nome == 'Produto cadastrado manualmente'
        assert existente.preco == 45
        assert existente.estoque_p == 3

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['admin_logado'] = True
        repeticao = client.post(
            '/api/admin/importar-catalogo-pdf',
            data={'arquivo': (BytesIO(conteudo), 'catalogo.pdf')},
            content_type='multipart/form-data',
        )

    assert repeticao.status_code == 200
    assert repeticao.get_json()['produtos'] == 0
    with app.app_context():
        assert Produto.query.count() == 2


def test_catalogo_pdf_invalido_e_rejeitado():
    with pytest.raises(ValueError, match='PDF válido'):
        ler_catalogo_pdf(b'conteudo que nao e PDF')
