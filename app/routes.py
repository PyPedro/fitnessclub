import csv
import hashlib
import io
import math
import os
import secrets
from PIL import Image, ImageOps, UnidentifiedImageError
from flask import Blueprint, render_template, request, jsonify, redirect, url_for, session, current_app, flash
from app.models import Produto, ProdutoImagem, Usuario, Pedido, Admin, Visita, ImagemSite, ImportacaoEstoque, completar_tamanhos
from app.category import CATEGORIAS, categorias_para_filtro, categoria_por_nome
from app import db
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from sqlalchemy import or_, text
from sqlalchemy.exc import IntegrityError
from werkzeug.datastructures import FileStorage
import requests
import json
import re
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from app.catalogo_pdf import ler_catalogo_pdf

main_bp = Blueprint('main', __name__)
EXTENSOES_IMAGEM = {'.jpg', '.jpeg', '.png', '.webp', '.gif'}
VALOR_MINIMO_PEDIDO = 500.00
USUARIO_SISTEMA_PDV_EMAIL = 'guest+pdv@checkout.invalid'
FORMAS_PAGAMENTO_PDV = {
    'pix': 'Pix',
    'dinheiro': 'Dinheiro',
    'cartao_credito': 'Cartão de Crédito',
    'cartao_debito': 'Cartão de Débito',
    'link_outro': 'Link / Outro',
}

CORES_HEX = {
    'açaí': '#59213c', 'amarelo manteiga': '#f2df9b', 'azul': '#2456a6', 'azul bebê': '#a8d6ee',
    'azul marinho': '#172b4d', 'azul neblina': '#a9c5d6', 'azul royal': '#2450bd', 'azul turquesa': '#27a9b5',
    'bege': '#d8c3a5', 'bordô': '#702637', 'branco': '#f8f8f5', 'caramelo': '#a9663d', 'cacau': '#684b3c',
    'cinza': '#858585', 'fúcsia': '#d21a79', 'grafite': '#45464b', 'laranja': '#e77832', 'lilás': '#b8a2cf',
    'marrom': '#593d32', 'marsala': '#713947', 'mostarda': '#bd941e', 'nude': '#c8a68d', 'office white': '#f4f1e9',
    'pink cereja': '#c51e62', 'preto': '#1c1c1a', 'rosa bebê': '#f0c5d1', 'rosa pink': '#df4e92',
    'rosa quente': '#df5a83', 'rosé': '#d99aa5', 'telha': '#a94e3b', 'terracota': '#b75b45', 'uva': '#54284f',
    'verde': '#5b865d', 'verde água': '#8bc9b5', 'verde jade': '#3c9b79', 'verde limão': '#93b83e',
    'verde militar': '#536247', 'verde musgo': '#626b43', 'vinho': '#692d3c', 'roxo': '#683f78',
}


def normalizar_cor(cor):
    if not isinstance(cor, str):
        return None
    cor = re.sub(r'\s+', ' ', cor.strip())
    if not cor:
        return None
    return cor[:50]


def cor_para_hex(cor):
    if not isinstance(cor, str):
        return '#8b8b8b'
    cor = cor.strip()
    if re.fullmatch(r'#[0-9a-fA-F]{6}', cor):
        return cor
    return CORES_HEX.get(cor.casefold(), '#8b8b8b')


def nome_cor(cor):
    if not isinstance(cor, str) or not cor.strip():
        return 'Cor não definida'
    cor = cor.strip()
    if re.fullmatch(r'#[0-9a-fA-F]{6}', cor):
        nome = next((nome for nome, hex_cor in CORES_HEX.items() if hex_cor.casefold() == cor.casefold()), None)
        return nome.title() if nome else f'Personalizada ({cor})'
    return cor


def chave_nome_produto(nome):
    if not isinstance(nome, str):
        return ''
    nome = nome.strip()
    nome = re.sub(r'\s+', ' ', nome)
    return nome.casefold().replace('  ', ' ')


def filtrar_por_categoria(produtos, categoria):
    categorias = categorias_para_filtro(categoria)
    return [produto for produto in produtos if categoria_por_nome(produto.nome) in categorias]


def chave_cor(cor):
    nome = nome_cor(cor)
    if nome.startswith('Personalizada ('):
        return str(cor).strip().casefold()
    return nome.casefold()


def referencia_em_uso(codigo, ignorar_id=None):
    codigo_normalizado = str(codigo or '').strip().casefold()
    if not codigo_normalizado:
        return False
    if db.engine.dialect.name == 'postgresql':
        db.session.execute(
            text('SELECT pg_advisory_xact_lock(hashtext(:codigo))'),
            {'codigo': codigo_normalizado},
        )
    consulta = Produto.query.filter(db.func.lower(db.func.trim(Produto.codigo)) == codigo_normalizado)
    if ignorar_id is not None:
        consulta = consulta.filter(Produto.id != ignorar_id)
    return consulta.first() is not None


def referencia_para_conjunto(eh_conjunto, referencia, codigo, ignorar_id=None):
    if not eh_conjunto:
        return None
    referencia = str(referencia or '').strip()
    if not referencia:
        raise ValueError('Selecione a referência da outra peça do conjunto.')
    if referencia.casefold() == str(codigo or '').strip().casefold():
        raise ValueError('A referência do conjunto precisa ser diferente da peça atual.')
    produto_relacionado = Produto.query.filter(
        db.func.lower(db.func.trim(Produto.codigo)) == referencia.casefold()
    ).first()
    if not produto_relacionado or produto_relacionado.id == ignorar_id:
        raise ValueError('A referência selecionada não corresponde a outro produto cadastrado.')
    return produto_relacionado.codigo


def variantes_com_cor_hex(variantes):
    return [{**variante, 'cor_hex': cor_para_hex(variante.get('cor')), 'cor_nome': nome_cor(variante.get('cor'))} for variante in variantes]


def imagem_disponivel(caminho):
    if not isinstance(caminho, str) or not caminho.strip() or os.path.isabs(caminho):
        return False
    raiz_estatica = os.path.abspath(current_app.static_folder)
    caminho_arquivo = os.path.abspath(os.path.join(raiz_estatica, caminho))
    if os.path.commonpath((raiz_estatica, caminho_arquivo)) != raiz_estatica:
        return False
    return os.path.isfile(caminho_arquivo)


@main_bp.app_context_processor
def fornecer_variantes_imagem():
    def imagem_variacao(caminho, variante):
        base, extensao = os.path.splitext(caminho)
        if extensao.lower() == '.gif':
            return caminho
        return f'{base}.{variante}.webp'

    return {
        'imagem_variacao': imagem_variacao,
        'cor_hex': cor_para_hex,
        'nome_cor': nome_cor,
        'variantes_com_cor_hex': variantes_com_cor_hex,
        'imagem_disponivel': imagem_disponivel,
    }

# ==========================================
# GARI DE ESTOQUE (LIMPADOR AUTOMÁTICO)
# ==========================================
def limpar_carrinhos_abandonados():
    limite = datetime.utcnow() - timedelta(minutes=30)
    expirados = Pedido.query.filter(Pedido.status.in_(['ABERTO', 'PAGAMENTO']), Pedido.data_atualizacao < limite).all()
    
    for p in expirados:
        if p.itens and p.itens != '[]':
            itens = json.loads(p.itens)
            for item in itens:
                prod = Produto.query.get(item['id'])
                if prod:
                    atualizar_estoque_variante(prod, item.get('cor'), item['tamanho'], item['quantidade'])
        
        p.status = 'ABANDONADO'
        
    if expirados:
        db.session.commit()

def salvar_imagens_produto(produto, arquivos):
    arquivos_validos = validar_arquivos_imagem(arquivos)
    if not arquivos_validos:
        return

    ordem = max((imagem.ordem for imagem in produto.imagens), default=-1) + 1
    for arquivo in arquivos_validos:
        caminho = salvar_upload_imagem(arquivo)
        if not produto.imagem_url or produto.imagem_url == 'img/default.jpg':
            produto.imagem_url = caminho
        else:
            db.session.add(ProdutoImagem(produto=produto, imagem_url=caminho, ordem=ordem))
            ordem += 1


def imagem_produto_para_url(imagem):
    if isinstance(imagem, dict):
        return imagem.get('url') or imagem.get('imagem_url')
    return imagem

def salvar_arquivo_imagem(arquivo):
    validar_arquivos_imagem([arquivo])
    return salvar_upload_imagem(arquivo)


def salvar_upload_imagem(arquivo):
    filename = secure_filename(arquivo.filename)
    extensao = os.path.splitext(filename)[1].lower()
    upload_folder = current_app.config['UPLOAD_FOLDER']
    os.makedirs(upload_folder, exist_ok=True)

    while True:
        nome_unico = f'{secrets.token_hex(16)}{extensao}'
        save_path = os.path.join(upload_folder, nome_unico)
        base_path = os.path.splitext(save_path)[0]
        variantes = (f'{base_path}.gallery.webp', f'{base_path}.thumb.webp')
        if any(os.path.lexists(variante) for variante in variantes):
            continue
        try:
            descritor = os.open(save_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666)
        except FileExistsError:
            continue
        os.close(descritor)
        break

    salvo = False
    try:
        salvar_imagem_otimizada(arquivo, save_path, extensao)
        salvo = True
    finally:
        if not salvo:
            for caminho in (save_path, *variantes):
                try:
                    os.unlink(caminho)
                except FileNotFoundError:
                    pass

    return f'uploads/{nome_unico}'


def remover_uploads_imagem(caminhos):
    for caminho in caminhos:
        arquivo = os.path.join(current_app.config['UPLOAD_FOLDER'], os.path.basename(caminho))
        base = os.path.splitext(arquivo)[0]
        for caminho_arquivo in (arquivo, f'{base}.gallery.webp', f'{base}.thumb.webp'):
            try:
                os.unlink(caminho_arquivo)
            except FileNotFoundError:
                pass
            except OSError:
                current_app.logger.exception('Não foi possível remover uma imagem temporária do catálogo.')


def validar_arquivos_imagem(arquivos):
    arquivos_validos = [arquivo for arquivo in arquivos if arquivo and arquivo.filename]
    for arquivo in arquivos_validos:
        filename = secure_filename(arquivo.filename)
        extensao = os.path.splitext(filename)[1].lower()
        if not filename or extensao not in EXTENSOES_IMAGEM:
            raise ValueError('Envie somente imagens JPG, JPEG, PNG, WEBP ou GIF.')
        try:
            arquivo.stream.seek(0)
            with Image.open(arquivo.stream) as imagem:
                imagem.verify()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as erro:
            raise ValueError(f'O arquivo {filename} não contém uma imagem válida.') from erro
        finally:
            arquivo.stream.seek(0)
    return arquivos_validos


def salvar_imagem_otimizada(arquivo, save_path, extensao):
    if extensao == '.gif':
        arquivo.save(save_path)
        return

    with Image.open(arquivo.stream) as imagem:
        imagem = ImageOps.exif_transpose(imagem)
        if extensao in {'.jpg', '.jpeg'}:
            imagem.convert('RGB').save(save_path, 'JPEG', quality=95, optimize=True, progressive=True)
        elif extensao == '.png':
            imagem.save(save_path, 'PNG', optimize=True)
        elif extensao == '.webp':
            imagem.save(save_path, 'WEBP', quality=95, method=6)

    gerar_variantes_imagem(save_path)

def gerar_variantes_imagem(caminho):
    with Image.open(caminho) as origem:
        imagem = ImageOps.exif_transpose(origem)
        modo = 'RGBA' if 'A' in imagem.getbands() or 'transparency' in imagem.info else 'RGB'
        imagem = imagem.convert(modo)

        galeria = imagem.copy()
        galeria.thumbnail((960, 960), Image.Resampling.LANCZOS)
        galeria.save(f'{os.path.splitext(caminho)[0]}.gallery.webp', 'WEBP', quality=82, method=6)

        miniatura = imagem.copy()
        miniatura.thumbnail((180, 220), Image.Resampling.LANCZOS)
        miniatura.save(f'{os.path.splitext(caminho)[0]}.thumb.webp', 'WEBP', quality=72, method=5)

IMAGENS_SITE_PADRAO = {
    'banner_hero': ('Banner inicial - Slide 1', 'img/banner_hero1.jpeg'),
    'banner_promise': ('Imagem institucional - Por trás da peça', 'img/banner_macaquinho.jpeg'),
    'banner_lounge': ('Banner inicial - Slide 2', 'img/banner_lounge.jpeg'),
    'banner_macaquinho': ('Banner inicial - Slide 3', 'img/banner_macaquinho.jpeg'),
    'categoria_conjuntos': ('Categoria - Conjuntos', 'img/cat_conjuntos.jpeg'),
    'categoria_leggings': ('Categoria - Calças', 'img/cat_leggings.jpeg'),
    'categoria_casacos': ('Categoria - Casacos', 'img/cat_casacos.jpeg'),
    'categoria_tops': ('Categoria - Tops', 'img/cat_tops.jpeg'),
    'categoria_saias': ('Categoria - Saias', 'img/cat_leggings.jpeg'),
    'categoria_shorts': ('Categoria - Shorts', 'img/cat_leggings.jpeg'),
    'categoria_macaquinhos': ('Categoria - Macaquinhos', 'img/cat_conjuntos.jpeg'),
    'categoria_vestidos': ('Categoria - Vestidos', 'img/cat_conjuntos.jpeg'),
    'categoria_outros': ('Categoria - Outros', 'img/cat_casacos.jpeg'),
}

IMAGEM_POR_CATEGORIA = {
    'conjuntos': 'categoria_conjuntos',
    'calcas': 'categoria_leggings',
    'saias': 'categoria_saias',
    'shorts': 'categoria_shorts',
    'tops': 'categoria_tops',
    'macaquinhos': 'categoria_macaquinhos',
    'vestidos': 'categoria_vestidos',
    'casacos': 'categoria_casacos',
    'outros': 'categoria_outros',
}


def categorias_disponiveis_para_produtos(produtos):
    categorias_com_produtos = {categoria_por_nome(produto.nome) for produto in produtos}
    return [
        {
            'slug': slug,
            'nome': nome,
            'imagem': IMAGEM_POR_CATEGORIA[slug],
        }
        for slug, nome in CATEGORIAS
        if slug in categorias_com_produtos
    ]


def garantir_imagens_site():
    alterado = False
    for chave, (nome, imagem_url) in IMAGENS_SITE_PADRAO.items():
        imagem = ImagemSite.query.filter_by(chave=chave).first()
        if not imagem:
            db.session.add(ImagemSite(chave=chave, nome=nome, imagem_url=imagem_url))
            alterado = True
        elif imagem.nome != nome:
            imagem.nome = nome
            alterado = True
    if alterado:
        db.session.commit()

def preco_tamanho(produto, tamanho):
    return getattr(produto, f'preco_{tamanho.lower()}', None) or produto.preco


def oferta_do_produto(produto):
    variantes = variantes_do_produto(produto)
    precos_originais = [
        float(tamanho.get('preco') or produto.preco)
        for variante in variantes
        for tamanho in variante.get('tamanhos', [])
    ]
    preco_original = min(precos_originais, default=float(produto.preco))
    preco_promocional = produto.preco_promocional
    desconto = bool(
        produto.em_promocao
        and preco_promocional is not None
        and preco_promocional < preco_original
    )
    if desconto:
        variantes = [
            {
                **variante,
                'tamanhos': [
                    {**tamanho, 'preco': preco_promocional}
                    for tamanho in variante.get('tamanhos', [])
                ],
            }
            for variante in variantes
        ]
    return {
        'produto': produto,
        'variantes': variantes_com_cor_hex(variantes),
        'preco_original': preco_original,
        'preco': preco_promocional if desconto else preco_original,
        'desconto': desconto,
        'desconto_percentual': round((1 - (preco_promocional / preco_original)) * 100) if desconto and preco_original > 0 else 0,
    }


def grade_do_produto(produto):
    return produto.grade_config

def variantes_do_produto(produto):
    return produto.variantes_config


def estoque_total(produto):
    return sum(
        max(0, int(tamanho.get('estoque', 0) or 0))
        for variante in variantes_do_produto(produto)
        for tamanho in variante.get('tamanhos', [])
    )


def inteiro_em_faixa(valor, rotulo, minimo=0, maximo=100000):
    if isinstance(valor, bool):
        raise ValueError(f'{rotulo} deve ser um número inteiro.')
    if isinstance(valor, int):
        resultado = valor
    elif isinstance(valor, str) and re.fullmatch(r'\d+', valor.strip()):
        resultado = int(valor)
    else:
        raise ValueError(f'{rotulo} deve ser um número inteiro.')
    if not minimo <= resultado <= maximo:
        raise ValueError(f'{rotulo} deve estar entre {minimo} e {maximo}.')
    return resultado


def sincronizar_estoque_legado(produto, variantes=None):
    variantes = variantes if variantes is not None else variantes_do_produto(produto)
    for atributo, nomes_tamanho in (
        ('estoque_p', {'p'}),
        ('estoque_m', {'m'}),
        ('estoque_g', {'g'}),
        ('estoque_gg', {'gg', 'gg2'}),
    ):
        setattr(produto, atributo, sum(
            int(item_tamanho.get('estoque', 0) or 0)
            for item_variante in variantes
            for item_tamanho in item_variante.get('tamanhos', [])
            if str(item_tamanho.get('nome', '')).casefold() in nomes_tamanho
        ))


def atualizar_estoque_variante(produto, cor, nome_tamanho, delta):
    variantes = variantes_do_produto(produto)
    for variante in variantes:
        mesma_cor = chave_cor(variante.get('cor')) == chave_cor(cor)
        if mesma_cor:
            for tamanho in variante.get('tamanhos', []):
                if tamanho['nome'].casefold() == str(nome_tamanho).casefold():
                    tamanho['estoque'] = max(0, int(tamanho.get('estoque', 0)) + delta)
                    produto.variantes = json.dumps(variantes, ensure_ascii=False)
                    return tamanho['estoque']
    return None

def atualizar_estoque_grade(produto, nome_tamanho, delta):
    grade = grade_do_produto(produto)
    for tamanho in grade:
        if tamanho['nome'].casefold() == str(nome_tamanho).casefold():
            tamanho['estoque'] = max(0, int(tamanho.get('estoque', 0)) + delta)
            produto.grade = json.dumps(grade, ensure_ascii=False)
            return tamanho['estoque']
    return None

def ler_precos_formulario(form, prefixo=''):
    precos = {}
    for tamanho in ('p', 'm', 'g', 'gg'):
        valor = form.get(f'{prefixo}preco_{tamanho}')
        precos[tamanho] = float(valor) if valor not in (None, '') else None
    return precos


def validar_preco_promocional(valor, em_promocao, menor_preco_original):
    if not em_promocao or valor in (None, ''):
        return None
    preco = float(valor)
    if not math.isfinite(preco) or preco <= 0 or preco >= menor_preco_original:
        raise ValueError('O preço promocional deve ser positivo e menor que o preço original.')
    return preco


# ==========================================
# ROTAS DA LOJA E AUTENTICAÇÃO
# ==========================================
@main_bp.route('/')
def index():
    limpar_carrinhos_abandonados()
    
    nova_visita = Visita(ip=request.remote_addr)
    db.session.add(nova_visita)
    db.session.commit()
    
    email_admin = current_app.config.get('ADMIN_EMAIL')
    senha_admin = current_app.config.get('ADMIN_PASSWORD')
    if Admin.query.count() == 0 and email_admin and senha_admin:
        hashed_admin = generate_password_hash(senha_admin, method='pbkdf2:sha256')
        db.session.add(Admin(email=email_admin, senha=hashed_admin))
        db.session.commit()

    garantir_imagens_site()
    imagens_site = {imagem.chave: imagem.imagem_url for imagem in ImagemSite.query.all()}

    categoria = request.args.get('categoria', '').strip().casefold()
    todos_produtos = Produto.query.filter_by(ativo=True).order_by(Produto.nome.asc()).all()
    produtos = todos_produtos
    if categoria:
        produtos = filtrar_por_categoria(produtos, categoria)
    somente_promocoes = request.args.get('promocao') == '1'
    if somente_promocoes:
        produtos = [
            produto for produto in produtos
            if produto.em_promocao and estoque_total(produto) > 0
        ]

    agrupados = {}
    for produto in produtos:
        chave = chave_nome_produto(produto.nome)
        if not chave:
            agrupados.setdefault(f'__sem_nome_{len(agrupados)}', produto)
            continue
        agrupados.setdefault(chave, produto)

    produtos_ordenados = list(agrupados.values())

    page = request.args.get('page', 1, type=int)
    per_page = 16
    total_paginas = max(1, (len(produtos_ordenados) + per_page - 1) // per_page)
    if page < 1:
        page = 1
    if page > total_paginas:
        page = total_paginas
    inicio = (page - 1) * per_page
    fim = inicio + per_page
    produtos_paginados = produtos_ordenados[inicio:fim]
    produtos_por_referencia = {
        str(produto.codigo or '').strip().casefold(): produto
        for produto in todos_produtos
        if str(produto.codigo or '').strip()
    }
    conjuntos_relacionados = {}
    produtos_destaque = [
        produto for produto in todos_produtos
        if produto.em_promocao and estoque_total(produto) > 0
    ]
    for produto in [*produtos_paginados, *produtos_destaque]:
        if not produto.eh_conjunto or not produto.referencia_conjunto:
            continue
        relacionado = produtos_por_referencia.get(produto.referencia_conjunto.strip().casefold())
        if relacionado and relacionado.id != produto.id:
            conjuntos_relacionados[produto.id] = {
                'id': relacionado.id,
                'codigo': relacionado.codigo,
                'nome': relacionado.nome,
                'imagem': url_for('static', filename=relacionado.imagem_url),
                'variantes': variantes_com_cor_hex(variantes_do_produto(relacionado)),
            }

    promocoes = []
    ofertas_por_id = {}
    for produto in todos_produtos:
        if not produto.em_promocao:
            continue
        oferta = oferta_do_produto(produto)
        ofertas_por_id[produto.id] = oferta
        if estoque_total(produto) > 0:
            promocoes.append(oferta)

    categorias_disponiveis = categorias_disponiveis_para_produtos(todos_produtos)

    return render_template('index.html', 
                           produtos=type('PaginaProdutos', (), {
                               'items': produtos_paginados,
                               'page': page,
                               'has_prev': page > 1,
                               'has_next': page < total_paginas,
                               'prev_num': page - 1,
                               'next_num': page + 1,
                               'iter_pages': lambda *args, **kwargs: range(1, total_paginas + 1),
                           })(),
                           imagens_site=imagens_site,
                           usuario_logado=current_user.is_authenticated,
                           nome_usuario=current_user.nome if current_user.is_authenticated else '',
                           conjuntos_relacionados=conjuntos_relacionados,
                           categoria_atual=categoria,
                           categoria_titulo='Todos em promoção' if somente_promocoes else next((nome for slug, nome in CATEGORIAS if slug == categoria), 'Os essenciais'),
                           categorias_disponiveis=categorias_disponiveis,
                           promocoes=promocoes,
                           ofertas_por_id=ofertas_por_id,
                           somente_promocoes=somente_promocoes)

@main_bp.route('/catalogo')
def catalogo():
    categoria = request.args.get('categoria', '').strip().casefold()
    todos_produtos = Produto.query.filter_by(ativo=True).order_by(Produto.nome.asc()).all()
    produtos = todos_produtos
    if categoria:
        produtos = filtrar_por_categoria(produtos, categoria)
    somente_promocoes = request.args.get('promocao') == '1'
    if somente_promocoes:
        produtos = [
            produto for produto in produtos
            if produto.em_promocao and estoque_total(produto) > 0
        ]

    agrupados = {}
    for produto in produtos:
        chave = chave_nome_produto(produto.nome)
        if not chave:
            agrupados.setdefault(f'__sem_nome_{len(agrupados)}', produto)
            continue
        agrupados.setdefault(chave, produto)

    produtos_ordenados = list(agrupados.values())
    page = max(1, request.args.get('page', 1, type=int))
    per_page = 16
    total_paginas = max(1, (len(produtos_ordenados) + per_page - 1) // per_page)
    page = min(page, total_paginas)
    inicio = (page - 1) * per_page
    produtos_paginados = produtos_ordenados[inicio:inicio + per_page]
    produtos_por_referencia = {
        str(produto.codigo or '').strip().casefold(): produto
        for produto in Produto.query.filter_by(ativo=True).all()
        if str(produto.codigo or '').strip()
    }
    conjuntos_relacionados = {}
    ofertas_por_id = {
        produto.id: oferta_do_produto(produto)
        for produto in produtos_paginados
        if produto.em_promocao
    }
    for produto in produtos_paginados:
        if not produto.eh_conjunto or not produto.referencia_conjunto:
            continue
        relacionado = produtos_por_referencia.get(produto.referencia_conjunto.strip().casefold())
        if relacionado and relacionado.id != produto.id:
            conjuntos_relacionados[produto.id] = {
                'id': relacionado.id,
                'codigo': relacionado.codigo,
                'nome': relacionado.nome,
                'imagem': url_for('static', filename=relacionado.imagem_url),
                'variantes': variantes_com_cor_hex(variantes_do_produto(relacionado)),
            }

    imagens_site = {chave: imagem_url for chave, (_, imagem_url) in IMAGENS_SITE_PADRAO.items()}
    imagens_site.update({imagem.chave: imagem.imagem_url for imagem in ImagemSite.query.all()})
    return render_template(
        'catalogo.html',
        produtos=type('PaginaProdutos', (), {
            'items': produtos_paginados,
            'page': page,
            'has_prev': page > 1,
            'has_next': page < total_paginas,
            'prev_num': page - 1,
            'next_num': page + 1,
            'iter_pages': lambda *args, **kwargs: range(1, total_paginas + 1),
        })(),
        imagens_site=imagens_site,
        usuario_logado=False,
        nome_usuario='',
        conjuntos_relacionados=conjuntos_relacionados,
        categoria_atual=categoria,
        categoria_titulo='Todos em promoção' if somente_promocoes else next((nome for slug, nome in CATEGORIAS if slug == categoria), 'Catálogo'),
        categorias_disponiveis=categorias_disponiveis_para_produtos(todos_produtos),
        ofertas_por_id=ofertas_por_id,
        somente_promocoes=somente_promocoes,
    )

@main_bp.route('/api/cadastro', methods=['POST'])
def api_cadastro():
    dados = request.get_json()
    if Usuario.query.filter_by(email=dados.get('email')).first():
        return jsonify({"sucesso": False, "mensagem": "Este e-mail já está cadastrado."})

    novo_usuario = Usuario(nome=dados.get('nome'), email=dados.get('email'), senha=generate_password_hash(dados.get('senha'), method='pbkdf2:sha256'), whatsapp=dados.get('whatsapp'))
    db.session.add(novo_usuario)
    db.session.commit()
    login_user(novo_usuario)
    return jsonify({"sucesso": True, "mensagem": "Cadastro realizado com sucesso!"})

@main_bp.route('/api/login', methods=['POST'])
def api_login():
    dados = request.get_json()
    usuario = Usuario.query.filter_by(email=dados.get('email')).first()
    if usuario and check_password_hash(usuario.senha, dados.get('senha')):
        login_user(usuario)
        return jsonify({"sucesso": True, "nome": usuario.nome})
    return jsonify({"sucesso": False, "mensagem": "E-mail ou senha incorretos."})

@main_bp.route('/logout')
def logout():
    logout_user()
    return redirect(url_for('main.index'))

# ==========================================
# ROTAS DO PAINEL ADMIN
# ==========================================
@main_bp.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if session.get('admin_logado'): return redirect(url_for('main.admin_dashboard'))
    erro = None
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        admin = Admin.query.filter(db.func.lower(Admin.email) == email).first()
        if admin and check_password_hash(admin.senha, request.form.get('senha')):
            session['admin_logado'] = True
            return redirect(url_for('main.admin_dashboard'))
        erro = "Credenciais administrativas inválidas."
    return render_template('admin_login.html', erro=erro)

@main_bp.route('/admin/logout')
def admin_logout():
    session.pop('admin_logado', None)
    return redirect(url_for('main.admin_login'))

@main_bp.route('/admin')
def admin_dashboard():
    if not session.get('admin_logado'): return redirect(url_for('main.admin_login'))
    return render_template('admin.html')

@main_bp.route('/admin/modelo-csv')
def baixar_modelo_csv():
    if not session.get('admin_logado'):
        return redirect(url_for('main.admin_login'))

    buffer = io.StringIO(newline='')
    escritor = csv.writer(buffer, delimiter=';')
    escritor.writerow([
        'Nome', 'Preço', 'Descrição', 'Código', 'Categoria',
        'Embalagem-Largura', 'Embalagem-Altura', 'Embalagem-Comprimento',
        'Embalagem-Peso', 'Embalagem-Transporte', 'Estoque-Saldo',
        'Variacao1', 'Variavel1', 'Variacao2', 'Variavel2',
        'Variacao3', 'Variavel3', 'Variacao4', 'Variavel4',
    ])
    conteudo = ('\ufeff' + buffer.getvalue()).encode('utf-8')
    return current_app.response_class(
        conteudo,
        mimetype='text/csv; charset=utf-8',
        headers={'Content-Disposition': 'attachment; filename="modelo-importacao-estoque.csv"'},
    )

@main_bp.route('/admin/importar-csv', methods=['POST'])
def importar_csv(resposta_json=None):
    if resposta_json is None:
        resposta_json = request.args.get('formato') == 'json'
    if not session.get('admin_logado'):
        if resposta_json:
            return jsonify({'sucesso': False, 'mensagem': 'Não autorizado.'}), 401
        return redirect(url_for('main.admin_login'))

    arquivo = request.files.get('arquivo')
    if arquivo is None or not arquivo.filename:
        if resposta_json:
            return jsonify({'sucesso': False, 'mensagem': 'Selecione um arquivo CSV para importar.'}), 400
        flash('Selecione um arquivo CSV para importar.', 'error')
        return redirect(url_for('main.admin_dashboard'))

    try:
        conteudo_bytes = arquivo.stream.read()
        try:
            conteudo = conteudo_bytes.decode('utf-8-sig')
        except UnicodeDecodeError:
            conteudo = conteudo_bytes.decode('cp1252')
        try:
            dialeto = csv.Sniffer().sniff(conteudo[:8192], delimiters=';,\t')
        except csv.Error as erro:
            raise ValueError('Não foi possível identificar o separador do CSV.') from erro
        leitor = csv.DictReader(io.StringIO(conteudo), dialect=dialeto)
        if leitor.fieldnames:
            aliases_colunas = {
                'nome': 'Nome',
                'preco': 'Preço',
                'preço': 'Preço',
                'referencia': 'referencia',
                'referência': 'referencia',
                'codigo': 'referencia',
                'código': 'referencia',
                'estoque-saldo': 'Estoque-Saldo',
                **{
                    f'{variacao}{indice}': f'{nome_canonico}{indice}'
                    for indice in range(1, 5)
                    for variacao, nome_canonico in (
                        ('variacao', 'Variacao'),
                        ('variação', 'Variacao'),
                        ('variavel', 'Variavel'),
                        ('variável', 'Variavel'),
                    )
                },
            }
            leitor.fieldnames = [
                aliases_colunas.get((campo or '').strip().casefold(), (campo or '').strip())
                for campo in leitor.fieldnames
            ]
        colunas_obrigatorias = {'Nome', 'Preço', 'referencia', 'Estoque-Saldo'}
        if leitor.fieldnames is None or not colunas_obrigatorias.issubset(leitor.fieldnames):
            raise ValueError('O CSV não contém as colunas esperadas de produtos.')

        produtos = {}
        for numero_linha, linha in enumerate(leitor, start=2):
            nome = (linha.get('Nome') or '').strip()
            if not nome:
                raise ValueError(f'Nome de produto vazio na linha {numero_linha}.')

            referencia = (linha.get('referencia') or '').strip() or None
            chave_nome = chave_nome_produto(nome)
            chave = ('referencia', referencia.casefold(), chave_nome) if referencia else ('nome', chave_nome)
            try:
                texto_preco = (linha.get('Preço') or '').strip()
                texto_estoque = (linha.get('Estoque-Saldo') or '').strip()
                if ',' in texto_preco:
                    texto_preco = (
                        texto_preco.replace('.', '').replace(',', '.')
                        if texto_preco.rfind(',') > texto_preco.rfind('.')
                        else texto_preco.replace(',', '')
                    )
                if ',' in texto_estoque:
                    texto_estoque = (
                        texto_estoque.replace('.', '').replace(',', '.')
                        if texto_estoque.rfind(',') > texto_estoque.rfind('.')
                        else texto_estoque.replace(',', '')
                    )
                preco = float(texto_preco or '0')
                estoque_decimal = float(texto_estoque or '0')
                if not estoque_decimal.is_integer():
                    raise ValueError('A quantidade deve ser um número inteiro.')
                estoque = int(estoque_decimal)
            except ValueError as erro:
                raise ValueError(f'Preço ou estoque inválido na linha {numero_linha}.') from erro
            if not math.isfinite(preco) or preco < 0 or estoque < 0:
                raise ValueError(f'Preço ou estoque negativo na linha {numero_linha}.')
            if len(nome) > 100 or (referencia and len(referencia) > 50):
                raise ValueError(f'Nome ou referência excede o limite permitido na linha {numero_linha}.')

            cor = None
            tamanho = None
            for indice in range(1, 5):
                rotulo = (linha.get(f'Variacao{indice}') or '').strip().casefold()
                valor = (linha.get(f'Variavel{indice}') or '').strip()
                if not rotulo or not valor:
                    continue
                if 'cor' in rotulo:
                    cor = normalizar_cor(valor)
                elif tamanho is None:
                    tamanho = valor
            tamanho = tamanho or 'Único'

            produto = produtos.get(chave)
            if produto is None:
                produto = {
                    'codigo': referencia,
                    'nome': nome,
                    'preco': preco,
                    'preco_p': None,
                    'preco_m': None,
                    'preco_g': None,
                    'preco_gg': None,
                    'grade': None,
                    'cores': None,
                    'variantes': None,
                    'eh_conjunto': False,
                    'referencia_conjunto': None,
                    'etiqueta': 'NOVO',
                    'imagem_url': 'img/default.jpg',
                    'estoque_p': 0,
                    'estoque_m': 0,
                    'estoque_g': 0,
                    'estoque_gg': 0,
                    '_variantes': {},
                    '_cores': [],
                }
                produtos[chave] = produto

            chave_cor = cor.casefold() if cor else ''
            variante = produto['_variantes'].setdefault(chave_cor, {'cor': cor, '_tamanhos': {}})
            tamanho_existente = variante['_tamanhos'].get(tamanho)
            if tamanho_existente and tamanho_existente['preco'] != preco:
                raise ValueError(f'Preços divergentes para o tamanho {tamanho} do produto {nome}.')
            if tamanho_existente:
                tamanho_existente['estoque'] += estoque
            else:
                variante['_tamanhos'][tamanho] = {'estoque': estoque, 'preco': preco}
            if cor and cor not in produto['_cores']:
                produto['_cores'].append(cor)

        if not produtos:
            raise ValueError('O CSV não contém produtos para importar.')

        mapeamentos = []
        referencias_csv = {
            produto['codigo'].casefold()
            for produto in produtos.values()
            if produto['codigo']
        }
        codigos_usados = set()
        for produto in produtos.values():
            variantes = []
            for variante in produto.pop('_variantes').values():
                tamanhos = [
                    {
                        'nome': nome_tamanho,
                        'estoque': dados_tamanho['estoque'],
                        'preco': dados_tamanho['preco'],
                    }
                    for nome_tamanho, dados_tamanho in variante.pop('_tamanhos').items()
                ]
                variantes.append({'cor': variante['cor'], 'tamanhos': tamanhos})
            produto['variantes'] = json.dumps(variantes, ensure_ascii=False)
            produto['grade'] = json.dumps(variantes[0]['tamanhos'], ensure_ascii=False)
            produto['cores'] = json.dumps(produto.pop('_cores'), ensure_ascii=False)
            referencia = produto['codigo']
            if referencia:
                codigo = referencia
                sufixo = 2
                while codigo.casefold() in codigos_usados or (
                    codigo.casefold() != referencia.casefold()
                    and codigo.casefold() in referencias_csv
                ):
                    final = f'-{sufixo}'
                    codigo = f'{referencia[:50 - len(final)]}{final}'
                    sufixo += 1
                produto['codigo'] = codigo
                codigos_usados.add(codigo.casefold())
            for variante in variantes:
                for tamanho in variante['tamanhos']:
                    estoque_legado = f"estoque_{tamanho['nome'].casefold()}"
                    if estoque_legado in {'estoque_p', 'estoque_m', 'estoque_g', 'estoque_gg'}:
                        produto[estoque_legado] += tamanho['estoque']
            mapeamentos.append(produto)

        db.session.bulk_insert_mappings(Produto, mapeamentos)
        db.session.commit()
        if resposta_json:
            return jsonify({
                'sucesso': True,
                'mensagem': f'Importação concluída com sucesso: {len(mapeamentos)} produtos importados.',
                'produtos': len(mapeamentos),
            })
        flash(f'Importação concluída com sucesso: {len(mapeamentos)} produtos importados.', 'success')
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Falha ao importar o arquivo CSV de produtos.')
        if resposta_json:
            return jsonify({
                'sucesso': False,
                'mensagem': 'Não foi possível importar o CSV. Verifique o formato, os dados e se as referências já estão cadastradas.',
            }), 400
        flash('Não foi possível importar o CSV. Verifique o formato, os dados e se as referências já estão cadastradas.', 'error')

    return redirect(url_for('main.admin_dashboard'))

@main_bp.route('/api/admin/admins', methods=['GET', 'POST'])
def api_admin_admins():
    if not session.get('admin_logado'):
        return jsonify({"sucesso": False, "mensagem": "Não autorizado."}), 403

    if request.method == 'GET':
        administradores = Admin.query.order_by(Admin.email.asc()).all()
        return jsonify([{"id": admin.id, "email": admin.email} for admin in administradores])

    dados = request.get_json(silent=True) or {}
    email = str(dados.get('email', '')).strip().lower()
    senha = str(dados.get('senha', ''))
    if not email or '@' not in email:
        return jsonify({"sucesso": False, "mensagem": "Informe um e-mail válido."}), 400
    if len(senha) < 12:
        return jsonify({"sucesso": False, "mensagem": "A senha precisa ter pelo menos 12 caracteres."}), 400
    if db.session.query(Admin.id).filter(db.func.lower(Admin.email) == email).first():
        return jsonify({"sucesso": False, "mensagem": "Já existe um administrador com esse e-mail."}), 409

    novo_admin = Admin(email=email, senha=generate_password_hash(senha, method='pbkdf2:sha256'))
    db.session.add(novo_admin)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({"sucesso": False, "mensagem": "Não foi possível criar o administrador."}), 500
    return jsonify({"sucesso": True, "id": novo_admin.id, "email": novo_admin.email}), 201

@main_bp.route('/api/admin/pedidos')
def api_admin_pedidos():
    if not session.get('admin_logado'): return jsonify([])
    limpar_carrinhos_abandonados()
    
    pedidos = Pedido.query.all()
    resultado = []
    for p in pedidos:
        itens_enriquecidos = []
        if p.itens and p.itens != '[]':
            for item in json.loads(p.itens):
                prod = Produto.query.get(item['id'])
                item['codigo'] = prod.codigo if prod else '-'
                itens_enriquecidos.append(item)

        usuario = p.usuario
        resultado.append({
            "id": p.id,
            "cliente": p.cliente_nome or (usuario.nome if usuario else 'Cliente não identificado'),
            "whatsapp": p.cliente_whatsapp or (usuario.whatsapp if usuario else None),
            "endereco": p.endereco, "frete_tipo": p.frete_tipo,
            "status": p.status, "total": p.valor_total, "itens": itens_enriquecidos, "atualizado": p.data_atualizacao.strftime('%d/%m %H:%M'),
            "origem": p.origem or 'SITE', "forma_pagamento": p.forma_pagamento, "desconto": p.desconto or 0,
        })
    return jsonify(resultado)


@main_bp.route('/api/admin/pdv/venda', methods=['POST'])
def api_admin_pdv_venda():
    if not session.get('admin_logado'):
        return jsonify({"sucesso": False, "mensagem": "Não autorizado."}), 401

    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        return jsonify({"sucesso": False, "mensagem": "Envie os dados da venda em formato válido."}), 400

    nome_cliente = dados.get('cliente_nome') or ''
    whatsapp_informado = dados.get('cliente_whatsapp') or ''
    if not isinstance(nome_cliente, str) or not isinstance(whatsapp_informado, str):
        return jsonify({"sucesso": False, "mensagem": "Os dados do cliente são inválidos."}), 400
    nome_cliente = re.sub(r'\s+', ' ', nome_cliente.strip())
    whatsapp_informado = whatsapp_informado.strip()
    if len(nome_cliente) > 100:
        return jsonify({"sucesso": False, "mensagem": "O nome do cliente deve ter no máximo 100 caracteres."}), 400
    if len(whatsapp_informado) > 20:
        return jsonify({"sucesso": False, "mensagem": "O WhatsApp do cliente deve ter no máximo 20 caracteres."}), 400
    whatsapp = normalizar_whatsapp_convidado(whatsapp_informado) if whatsapp_informado else None
    if whatsapp_informado and not whatsapp:
        return jsonify({"sucesso": False, "mensagem": "Informe um WhatsApp brasileiro válido com DDD."}), 400

    forma_pagamento = dados.get('forma_pagamento')
    if not isinstance(forma_pagamento, str) or forma_pagamento not in FORMAS_PAGAMENTO_PDV:
        return jsonify({"sucesso": False, "mensagem": "Selecione uma forma de pagamento válida."}), 400

    linhas = dados.get('itens')
    if not isinstance(linhas, list) or not linhas or len(linhas) > 100:
        return jsonify({"sucesso": False, "mensagem": "Adicione entre 1 e 100 itens à venda."}), 400

    desconto_dados = dados.get('desconto') or {}
    if not isinstance(desconto_dados, dict):
        return jsonify({"sucesso": False, "mensagem": "Informe um desconto válido."}), 400
    desconto_tipo = desconto_dados.get('tipo', 'valor')
    if not isinstance(desconto_tipo, str) or desconto_tipo not in {'valor', 'percentual'}:
        return jsonify({"sucesso": False, "mensagem": "O tipo de desconto é inválido."}), 400
    try:
        desconto_valor = Decimal(str(desconto_dados.get('valor', 0) or 0))
    except (InvalidOperation, ValueError):
        return jsonify({"sucesso": False, "mensagem": "Informe um desconto numérico válido."}), 400
    if not desconto_valor.is_finite() or desconto_valor < 0:
        return jsonify({"sucesso": False, "mensagem": "O desconto deve ser um valor positivo válido."}), 400
    if desconto_tipo == 'percentual' and desconto_valor > 100:
        return jsonify({"sucesso": False, "mensagem": "O desconto percentual não pode ultrapassar 100%."}), 400

    itens_solicitados = {}
    try:
        for linha in linhas:
            if not isinstance(linha, dict):
                raise ValueError('Há um item inválido no carrinho.')
            produto_id = inteiro_em_faixa(linha.get('produto_id'), 'Produto', 1, 2147483647)
            quantidade = inteiro_em_faixa(linha.get('quantidade'), 'Quantidade', 1, 1000)
            tamanho = linha.get('tamanho')
            cor = linha.get('cor')
            if not isinstance(tamanho, str) or not tamanho.strip() or len(tamanho) > 20:
                raise ValueError('Selecione um tamanho válido para cada item.')
            if cor is not None and (not isinstance(cor, str) or len(cor) > 50):
                raise ValueError('Selecione uma cor válida para cada item.')
            tamanho = tamanho.strip()
            chave = (produto_id, chave_cor(cor), tamanho.casefold())
            if chave in itens_solicitados:
                itens_solicitados[chave]['quantidade'] += quantidade
                if itens_solicitados[chave]['quantidade'] > 1000:
                    raise ValueError('A quantidade por variação não pode ultrapassar 1000 unidades.')
            else:
                itens_solicitados[chave] = {
                    'produto_id': produto_id,
                    'cor': cor,
                    'tamanho': tamanho,
                    'quantidade': quantidade,
                }
    except ValueError as erro:
        return jsonify({"sucesso": False, "mensagem": str(erro)}), 400

    produtos = Produto.query.filter(
        Produto.id.in_({item['produto_id'] for item in itens_solicitados.values()})
    ).order_by(Produto.id).with_for_update().all()
    produtos_por_id = {produto.id: produto for produto in produtos}
    itens_pedido = []
    subtotal_decimal = Decimal('0')

    for solicitado in itens_solicitados.values():
        produto = produtos_por_id.get(solicitado['produto_id'])
        if not produto or not produto.ativo:
            return jsonify({"sucesso": False, "mensagem": "Um produto da venda não está mais disponível."}), 409

        oferta = oferta_do_produto(produto)
        variante = next(
            (item for item in oferta['variantes'] if chave_cor(item.get('cor')) == chave_cor(solicitado['cor'])),
            None,
        )
        tamanho = next(
            (item for item in (variante or {}).get('tamanhos', [])
             if str(item.get('nome', '')).casefold() == solicitado['tamanho'].casefold()),
            None,
        )
        if not tamanho:
            return jsonify({"sucesso": False, "mensagem": "Uma variação ou tamanho não pertence ao produto selecionado."}), 409
        estoque_disponivel = max(0, int(tamanho.get('estoque', 0) or 0))
        if solicitado['quantidade'] > estoque_disponivel:
            return jsonify({
                "sucesso": False,
                "mensagem": f"Estoque insuficiente para {produto.nome}, tamanho {tamanho['nome']}. Restam {estoque_disponivel} unidades.",
            }), 409

        preco_aplicado = tamanho.get('preco')
        if not oferta['desconto'] and not preco_aplicado:
            preco_aplicado = produto.preco
        preco = Decimal(str(preco_aplicado if preco_aplicado is not None else produto.preco))
        if not preco.is_finite() or preco < 0:
            return jsonify({"sucesso": False, "mensagem": f"O preço de {produto.nome} não é válido."}), 409
        preco = preco.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        subtotal_decimal += preco * solicitado['quantidade']
        itens_pedido.append({
            'id': produto.id,
            'nome': produto.nome,
            'tamanho': tamanho['nome'],
            'cor': (variante or {}).get('cor'),
            'corAleatoria': False,
            'preco': float(preco),
            'quantidade': solicitado['quantidade'],
            'imagem': produto.imagem_url,
            'codigo': produto.codigo,
        })

    subtotal_decimal = subtotal_decimal.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    if desconto_tipo == 'percentual':
        desconto_decimal = (subtotal_decimal * desconto_valor / Decimal('100')).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP,
        )
    else:
        desconto_decimal = desconto_valor.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    if desconto_decimal > subtotal_decimal:
        return jsonify({"sucesso": False, "mensagem": "O desconto não pode ser maior que o subtotal da venda."}), 400
    total_decimal = (subtotal_decimal - desconto_decimal).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    try:
        usuario = Usuario.query.filter_by(email=USUARIO_SISTEMA_PDV_EMAIL).first()
        if not usuario:
            usuario = Usuario(
                nome='Venda Balcão',
                email=USUARIO_SISTEMA_PDV_EMAIL,
                senha=generate_password_hash(secrets.token_urlsafe(32), method='pbkdf2:sha256'),
            )
            db.session.add(usuario)
            db.session.flush()

        for solicitado in itens_solicitados.values():
            produto = produtos_por_id[solicitado['produto_id']]
            estoque_atualizado = atualizar_estoque_variante(
                produto,
                solicitado['cor'],
                solicitado['tamanho'],
                -solicitado['quantidade'],
            )
            if estoque_atualizado is None:
                db.session.rollback()
                return jsonify({"sucesso": False, "mensagem": "Não foi possível atualizar o estoque de uma variação."}), 409
        for produto in produtos:
            sincronizar_estoque_legado(produto)

        pedido = Pedido(
            usuario_id=usuario.id,
            cliente_nome=nome_cliente or 'Venda Balcão',
            cliente_whatsapp=whatsapp,
            origem='PDV',
            forma_pagamento=FORMAS_PAGAMENTO_PDV[forma_pagamento],
            desconto=float(desconto_decimal),
            status='CONCLUIDO',
            itens=json.dumps(itens_pedido, ensure_ascii=False),
            valor_total=float(total_decimal),
            frete_tipo='Retirada / venda direta',
        )
        db.session.add(pedido)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"sucesso": False, "mensagem": "Não foi possível registrar a venda. Atualize os dados e tente novamente."}), 409
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Não foi possível finalizar uma venda pelo PDV.')
        return jsonify({"sucesso": False, "mensagem": "Não foi possível finalizar a venda."}), 500

    return jsonify({
        "sucesso": True,
        "pedido_id": pedido.id,
        "cliente": pedido.cliente_nome,
        "forma_pagamento": pedido.forma_pagamento,
        "subtotal": float(subtotal_decimal),
        "desconto": float(desconto_decimal),
        "total": float(total_decimal),
        "itens": itens_pedido,
    }), 201


@main_bp.route('/api/admin/pedidos/atualizar-status', methods=['POST'])
def api_admin_atualizar_status_pedido():
    if not session.get('admin_logado'): return jsonify({"sucesso": False})
    dados = request.get_json()
    pedido = Pedido.query.get(dados.get('id'))
    if pedido:
        pedido.status = dados.get('status')
        pedido.data_atualizacao = datetime.utcnow()
        db.session.commit()
        return jsonify({"sucesso": True})
    return jsonify({"sucesso": False})

@main_bp.route('/api/admin/produtos', methods=['GET'])
def api_admin_produtos():
    if not session.get('admin_logado'): return jsonify([])
    produtos = Produto.query.all()
    return jsonify([{
        "id": p.id, "codigo": p.codigo, "nome": p.nome, "preco": p.preco,
        "em_promocao": p.em_promocao, "preco_promocional": p.preco_promocional,
        "ativo": p.ativo,
        "precos": {tamanho: preco_tamanho(p, tamanho) for tamanho in ('P', 'M', 'G', 'GG')}, "grade": grade_do_produto(p), "cores": p.cores_config, "variantes": variantes_com_cor_hex(variantes_do_produto(p)), "imagem_url": p.imagem_url,
        "eh_conjunto": p.eh_conjunto, "referencia_conjunto": p.referencia_conjunto,
        "imagens": [{"id": imagem.id, "url": imagem.imagem_url} for imagem in p.imagens],
        "p": p.estoque_p, "m": p.estoque_m, "g": p.estoque_g, "gg": p.estoque_gg
    } for p in produtos])


@main_bp.route('/api/admin/produtos/<int:id>/status', methods=['POST'])
def api_admin_atualizar_status_produto(id):
    if not session.get('admin_logado'):
        return jsonify({"sucesso": False, "mensagem": "Não autorizado."}), 401

    dados = request.get_json(silent=True) or {}
    ativo = dados.get('ativo')
    if not isinstance(ativo, bool):
        return jsonify({"sucesso": False, "mensagem": "Informe se o produto ficará ativo ou inativo."}), 400

    produto = db.session.get(Produto, id)
    if not produto:
        return jsonify({"sucesso": False, "mensagem": "Produto não encontrado."}), 404

    try:
        produto.ativo = ativo
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Não foi possível atualizar o status do produto %s.', id)
        return jsonify({"sucesso": False, "mensagem": "Não foi possível atualizar o status do produto."}), 500

    return jsonify({"sucesso": True, "ativo": produto.ativo})


@main_bp.route('/api/admin/produtos/estoque-zero', methods=['POST'])
def api_admin_produtos_estoque_zero():
    if not session.get('admin_logado'):
        return jsonify({"sucesso": False, "mensagem": "Não autorizado."}), 401

    dados = request.get_json(silent=True) or {}
    acao = dados.get('acao')
    if acao not in {'inativar', 'ativar'}:
        return jsonify({"sucesso": False, "mensagem": "Ação de estoque zerado inválida."}), 400

    produtos = Produto.query.all()
    afetados = [
        produto for produto in produtos
        if estoque_total(produto) == 0
        and produto.ativo is (acao == 'inativar')
    ]
    try:
        for produto in afetados:
            produto.ativo = acao == 'ativar'
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Não foi possível atualizar o estado dos produtos com estoque zerado.')
        return jsonify({"sucesso": False, "mensagem": "Não foi possível atualizar os produtos com estoque zerado."}), 500

    verbo = 'inativados' if acao == 'inativar' else 'ativados'
    return jsonify({
        "sucesso": True,
        "afetados": len(afetados),
        "mensagem": f"{len(afetados)} produto(s) {verbo} com sucesso." if afetados else "Nenhum produto precisava ser atualizado.",
    })


@main_bp.route('/api/admin/produtos/desconto-lote', methods=['POST'])
def api_admin_produtos_desconto_lote():
    if not session.get('admin_logado'):
        return jsonify({"sucesso": False, "mensagem": "Não autorizado."}), 401

    dados = request.get_json(silent=True) or {}
    ids = dados.get('ids')
    acao = dados.get('acao')
    if not isinstance(ids, list) or not ids:
        return jsonify({"sucesso": False, "mensagem": "Selecione ao menos um produto."}), 400
    try:
        ids = list(dict.fromkeys(int(produto_id) for produto_id in ids))
    except (TypeError, ValueError):
        return jsonify({"sucesso": False, "mensagem": "A seleção de produtos é inválida."}), 400

    produtos = Produto.query.filter(Produto.id.in_(ids)).all()
    if len(produtos) != len(ids):
        return jsonify({"sucesso": False, "mensagem": "Um ou mais produtos não foram encontrados."}), 404

    if acao == 'remover':
        for produto in produtos:
            produto.em_promocao = False
            produto.preco_promocional = None
    elif acao == 'aplicar':
        tipo = dados.get('tipo')
        try:
            valor = float(dados.get('valor'))
        except (TypeError, ValueError):
            return jsonify({"sucesso": False, "mensagem": "Informe um desconto válido."}), 400
        if not math.isfinite(valor) or valor <= 0 or tipo not in {'percentual', 'valor'}:
            return jsonify({"sucesso": False, "mensagem": "Informe um desconto positivo em percentual ou reais."}), 400
        alteracoes = []
        for produto in produtos:
            preco_original = oferta_do_produto(produto)['preco_original']
            desconto = preco_original * valor / 100 if tipo == 'percentual' else valor
            preco_promocional = round(preco_original - desconto, 2)
            if preco_original <= 0 or preco_promocional <= 0 or preco_promocional >= preco_original:
                return jsonify({
                    "sucesso": False,
                    "mensagem": f"O desconto não pode zerar o preço de {produto.nome}.",
                }), 400
            alteracoes.append((produto, preco_promocional))
        for produto, preco_promocional in alteracoes:
            produto.em_promocao = True
            produto.preco_promocional = preco_promocional
    else:
        return jsonify({"sucesso": False, "mensagem": "Ação de desconto inválida."}), 400

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Não foi possível aplicar a alteração de promoção em lote.')
        return jsonify({"sucesso": False, "mensagem": "Não foi possível salvar as alterações de promoção."}), 500

    return jsonify({
        "sucesso": True,
        "afetados": len(produtos),
        "mensagem": f"Desconto atualizado para {len(produtos)} produto(s).",
    })


@main_bp.route('/api/admin/produtos/promocao', methods=['POST'])
def api_admin_produtos_promocao():
    if not session.get('admin_logado'):
        return jsonify({"sucesso": False, "mensagem": "Não autorizado."}), 401

    dados = request.get_json(silent=True) or {}
    acao = dados.get('acao', 'adicionar')
    referencia = str(dados.get('referencia') or '').strip()
    produto_id = dados.get('id')
    if not referencia and produto_id is None:
        return jsonify({"sucesso": False, "mensagem": "Informe a referência do produto."}), 400
    produto = Produto.query.get(produto_id) if produto_id is not None else Produto.query.filter(
        db.func.lower(db.func.trim(Produto.codigo)) == referencia.casefold()
    ).first()
    if not produto:
        return jsonify({"sucesso": False, "mensagem": "Nenhum produto encontrado com essa referência."}), 404
    if acao == 'remover':
        if not produto.em_promocao:
            return jsonify({"sucesso": False, "mensagem": "Este produto não está em promoção."}), 409
        produto.em_promocao = False
        produto.preco_promocional = None
        mensagem = f"{produto.codigo} removido da promoção."
    elif acao == 'adicionar':
        if produto.em_promocao:
            return jsonify({"sucesso": False, "mensagem": "Este produto já está em promoção."}), 409
        produto.em_promocao = True
        mensagem = f"{produto.codigo} adicionado à promoção."
    else:
        return jsonify({"sucesso": False, "mensagem": "Ação de promoção inválida."}), 400

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Não foi possível atualizar o produto na promoção.')
        return jsonify({"sucesso": False, "mensagem": "Não foi possível atualizar o produto na promoção."}), 500
    return jsonify({"sucesso": True, "mensagem": mensagem})


@main_bp.route('/api/admin/importar-estoque', methods=['POST'])
def api_admin_importar_estoque():
    if not session.get('admin_logado'):
        return jsonify({"sucesso": False, "mensagem": "Não autorizado."}), 401

    arquivo = request.files.get('arquivo') or request.files.get('file') or request.files.get('txt')
    if arquivo is None or not getattr(arquivo, 'filename', None):
        return jsonify({"sucesso": False, "mensagem": "Selecione um arquivo .txt para importar."}), 400

    eh_csv = arquivo.filename.casefold().endswith('.csv')
    if not eh_csv:
        inicio_arquivo = arquivo.stream.read(8192)
        arquivo.stream.seek(0)
        try:
            inicio_texto = inicio_arquivo.decode('utf-8-sig')
        except UnicodeDecodeError:
            inicio_texto = inicio_arquivo.decode('cp1252')
        try:
            dialeto_csv = csv.Sniffer().sniff(inicio_texto, delimiters=';,\t')
            cabecalhos = next(csv.reader(io.StringIO(inicio_texto), dialect=dialeto_csv), [])
        except csv.Error:
            cabecalhos = []
        cabecalhos_normalizados = {(campo or '').strip().casefold() for campo in cabecalhos}
        eh_csv = (
            {'nome', 'estoque-saldo'}.issubset(cabecalhos_normalizados)
            and bool(cabecalhos_normalizados & {'preço', 'preco'})
            and bool(cabecalhos_normalizados & {'código', 'codigo', 'referência', 'referencia'})
        )

    if eh_csv:
        return importar_csv(resposta_json=True)

    try:
        from scripts.importar_estoque import executar_importacao
        resultado = executar_importacao(
            app=current_app._get_current_object(),
            aplicar=True,
            arquivo=arquivo,
            gerar_referencia_ausente=True,
        )
    except Exception as erro:
        current_app.logger.exception('Erro técnico ao importar arquivo de estoque.')
        return jsonify({"sucesso": False, "mensagem": f"Erro ao importar estoque: {erro}"}), 500

    if not resultado.get('sucesso'):
        return jsonify({
            "sucesso": False,
            "mensagem": resultado.get('mensagem', 'Não foi possível importar o estoque.'),
            "problemas": resultado.get('problemas', []),
        }), 400

    return jsonify({
        "sucesso": True,
        "mensagem": resultado.get('mensagem', 'Importação concluída.'),
        "produtos": resultado.get('produtos', 0),
        "importada": resultado.get('importada', True),
    })


@main_bp.route('/api/admin/importar-catalogo-pdf', methods=['POST'])
def api_admin_importar_catalogo_pdf():
    if not session.get('admin_logado'):
        return jsonify({"sucesso": False, "mensagem": "Não autorizado."}), 401

    arquivo = request.files.get('arquivo')
    if arquivo is None or not arquivo.filename:
        return jsonify({"sucesso": False, "mensagem": "Selecione o PDF do catálogo."}), 400
    if not arquivo.filename.casefold().endswith('.pdf'):
        return jsonify({"sucesso": False, "mensagem": "Envie um arquivo PDF do catálogo."}), 400

    try:
        itens = ler_catalogo_pdf(arquivo.stream.read())
    except ValueError as erro:
        return jsonify({"sucesso": False, "mensagem": str(erro)}), 400

    referencias = [item['referencia'] for item in itens]
    existentes = {
        produto.codigo.strip()
        for produto in Produto.query.filter(db.func.trim(Produto.codigo).in_(referencias)).all()
        if produto.codigo
    }
    novos = [item for item in itens if item['referencia'] not in existentes]
    if not novos:
        return jsonify({
            "sucesso": True,
            "mensagem": f'Nenhum produto novo. {len(itens)} referência(s) já cadastrada(s) foram mantidas sem alterações.',
            "produtos": 0,
            "ignorados": len(itens),
        })

    imagens_salvas = []
    try:
        for item in novos:
            upload = FileStorage(
                stream=io.BytesIO(item['imagem']),
                filename=f"{item['referencia']}.{item['extensao']}",
            )
            imagem_url = salvar_arquivo_imagem(upload)
            imagens_salvas.append(imagem_url)
            db.session.add(Produto(
                codigo=item['referencia'],
                nome=item['nome'],
                preco=0,
                etiqueta='NOVO',
                imagem_url=imagem_url,
                grade='[]',
                cores='[]',
                variantes='[]',
                estoque_p=0,
                estoque_m=0,
                estoque_g=0,
                estoque_gg=0,
            ))
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        remover_uploads_imagem(imagens_salvas)
        return jsonify({
            "sucesso": False,
            "mensagem": "Uma ou mais referências já foram cadastradas durante a importação. Atualize o catálogo e tente novamente.",
        }), 409
    except ValueError as erro:
        db.session.rollback()
        remover_uploads_imagem(imagens_salvas)
        return jsonify({"sucesso": False, "mensagem": str(erro)}), 400
    except Exception:
        db.session.rollback()
        remover_uploads_imagem(imagens_salvas)
        current_app.logger.exception('Erro técnico ao importar catálogo PDF.')
        return jsonify({"sucesso": False, "mensagem": "Não foi possível importar o catálogo PDF."}), 500

    ignorados = len(itens) - len(novos)
    return jsonify({
        "sucesso": True,
        "mensagem": (
            f'Catálogo importado: {len(novos)} produto(s) adicionado(s), '
            f'{ignorados} já existente(s) ignorado(s). Preço e estoque iniciados em zero.'
        ),
        "produtos": len(novos),
        "ignorados": ignorados,
    })


@main_bp.route('/api/admin/imagens-site')
def api_admin_imagens_site():
    if not session.get('admin_logado'):
        return jsonify([])
    garantir_imagens_site()
    return jsonify([{'chave': imagem.chave, 'nome': imagem.nome, 'imagem_url': imagem.imagem_url} for imagem in ImagemSite.query.order_by(ImagemSite.id).all()])

@main_bp.route('/api/admin/imagens-site/<chave>', methods=['POST'])
def api_admin_atualizar_imagem_site(chave):
    if not session.get('admin_logado'):
        return jsonify({'sucesso': False, 'mensagem': 'Não autorizado.'}), 401
    imagem = ImagemSite.query.filter_by(chave=chave).first()
    arquivo = request.files.get('imagem')
    if not imagem or not arquivo or not arquivo.filename:
        return jsonify({'sucesso': False, 'mensagem': 'Selecione uma imagem.'})
    try:
        imagem.imagem_url = salvar_arquivo_imagem(arquivo)
        db.session.commit()
        return jsonify({'sucesso': True, 'imagem_url': imagem.imagem_url})
    except (ValueError, OSError) as erro:
        db.session.rollback()
        return jsonify({'sucesso': False, 'mensagem': str(erro)})

@main_bp.route('/api/admin/produtos/atualizar', methods=['POST'])
def api_admin_atualizar_estoque():
    if not session.get('admin_logado'): return jsonify({"sucesso": False})
    dados = request.get_json()
    prod = Produto.query.get(dados.get('id'))
    if prod:
        prod.estoque_p = int(dados.get('p') or 0); prod.estoque_m = int(dados.get('m') or 0); prod.estoque_g = int(dados.get('g') or 0); prod.estoque_gg = int(dados.get('gg') or 0)
        db.session.commit()
        return jsonify({"sucesso": True})
    return jsonify({"sucesso": False})


@main_bp.route('/api/admin/estoque/contagem', methods=['POST'])
def api_admin_contagem_rapida():
    if not session.get('admin_logado'):
        return jsonify({"sucesso": False, "mensagem": "Não autorizado."}), 401

    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        return jsonify({"sucesso": False, "mensagem": "Envie os dados da contagem em formato válido."}), 400
    try:
        produto_id = inteiro_em_faixa(dados.get('produto_id'), 'Produto', 1, 2147483647)
        quantidade = inteiro_em_faixa(dados.get('quantidade'), 'Quantidade')
        estoque_esperado = dados.get('estoque_esperado')
        if estoque_esperado is not None:
            estoque_esperado = inteiro_em_faixa(estoque_esperado, 'Estoque atual')
    except ValueError as erro:
        return jsonify({"sucesso": False, "mensagem": str(erro)}), 400

    modo = dados.get('modo')
    tamanho_valor = dados.get('tamanho')
    cor = dados.get('cor')
    criar_variacao = dados.get('criar_variacao', False)
    if not isinstance(criar_variacao, bool):
        return jsonify({"sucesso": False, "mensagem": "A opção de criar variação é inválida."}), 400
    if not isinstance(modo, str) or modo not in {'substituir', 'somar'}:
        return jsonify({"sucesso": False, "mensagem": "Escolha substituir ou somar ao estoque."}), 400
    if not isinstance(tamanho_valor, str) or not tamanho_valor.strip() or len(tamanho_valor) > 20:
        return jsonify({"sucesso": False, "mensagem": "Selecione um tamanho válido."}), 400
    if cor is not None and (not isinstance(cor, str) or len(cor) > 50):
        return jsonify({"sucesso": False, "mensagem": "Selecione uma variação válida."}), 400
    tamanho_nome = tamanho_valor.strip()
    if criar_variacao and estoque_esperado is not None:
        return jsonify({"sucesso": False, "mensagem": "Uma nova variação não deve informar estoque anterior."}), 400

    produto = Produto.query.filter_by(id=produto_id).with_for_update().first()
    if not produto:
        return jsonify({"sucesso": False, "mensagem": "Produto não encontrado."}), 404

    variantes = variantes_do_produto(produto)
    variante = next(
        (item for item in variantes if chave_cor(item.get('cor')) == chave_cor(cor)),
        None,
    )
    tamanho = next(
        (item for item in (variante or {}).get('tamanhos', [])
         if str(item.get('nome', '')).casefold() == tamanho_nome.casefold()),
        None,
    )
    if criar_variacao:
        if tamanho:
            return jsonify({"sucesso": False, "mensagem": "Essa combinação de cor e tamanho já existe."}), 409
        if not variante:
            variante = {'cor': normalizar_cor(cor), 'tamanhos': []}
            variantes.append(variante)
        tamanho = {
            'nome': tamanho_nome,
            'estoque': 0,
            'preco': preco_tamanho(produto, tamanho_nome),
        }
        variante['tamanhos'].append(tamanho)

    if not tamanho:
        return jsonify({"sucesso": False, "mensagem": "A variação ou o tamanho não pertence a este produto."}), 409

    estoque_anterior = int(tamanho.get('estoque', 0) or 0)
    if estoque_esperado is not None and estoque_anterior != estoque_esperado:
        return jsonify({
            "sucesso": False,
            "mensagem": "O estoque mudou desde a última atualização. Atualize os dados antes de continuar.",
            "estoque_atual": estoque_anterior,
        }), 409

    novo_estoque = quantidade if modo == 'substituir' else estoque_anterior + quantidade
    if novo_estoque > 100000:
        return jsonify({"sucesso": False, "mensagem": "O estoque resultante não pode ultrapassar 100000 unidades."}), 400

    tamanho['estoque'] = novo_estoque
    produto.variantes = json.dumps(variantes, ensure_ascii=False)
    produto.cores = json.dumps([item.get('cor') for item in variantes], ensure_ascii=False)
    produto.grade = json.dumps(variantes[0]['tamanhos'] if variantes else [], ensure_ascii=False)
    sincronizar_estoque_legado(produto, variantes)

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Não foi possível registrar a contagem rápida de estoque.')
        return jsonify({"sucesso": False, "mensagem": "Não foi possível salvar a contagem."}), 500

    return jsonify({
        "sucesso": True,
        "estoque_anterior": estoque_anterior,
        "estoque_atual": novo_estoque,
        "produto_id": produto.id,
        "variacao_criada": criar_variacao,
    })


@main_bp.route('/api/admin/estoque/contagem/produto', methods=['POST'])
def api_admin_cadastrar_produto_contagem():
    if not session.get('admin_logado'):
        return jsonify({"sucesso": False, "mensagem": "Não autorizado."}), 401

    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        return jsonify({"sucesso": False, "mensagem": "Envie os dados do produto em formato válido."}), 400

    codigo = dados.get('codigo')
    nome = dados.get('nome')
    if not isinstance(codigo, str) or not codigo.strip() or len(codigo.strip()) > 50:
        return jsonify({"sucesso": False, "mensagem": "Informe uma referência com até 50 caracteres."}), 400
    if not isinstance(nome, str) or not nome.strip() or len(nome.strip()) > 100:
        return jsonify({"sucesso": False, "mensagem": "Informe um nome com até 100 caracteres."}), 400

    try:
        preco = Decimal(str(dados.get('preco', '')))
    except (InvalidOperation, ValueError):
        return jsonify({"sucesso": False, "mensagem": "Informe um preço numérico válido."}), 400
    if not preco.is_finite() or preco <= 0 or preco > Decimal('10000000'):
        return jsonify({"sucesso": False, "mensagem": "O preço deve ser maior que zero e menor que R$ 10.000.000."}), 400

    ativo = dados.get('ativo')
    if not isinstance(ativo, bool):
        return jsonify({"sucesso": False, "mensagem": "Selecione se o produto ficará ativo ou inativo."}), 400

    variantes_informadas = dados.get('variantes')
    if not isinstance(variantes_informadas, list) or not variantes_informadas:
        return jsonify({"sucesso": False, "mensagem": "Adicione ao menos uma combinação de cor, tamanho e quantidade."}), 400

    variantes_por_cor = {}
    combinacoes = set()
    total_combinacoes = 0
    try:
        for variante_informada in variantes_informadas:
            if not isinstance(variante_informada, dict):
                raise ValueError('Há uma variação inválida.')
            cor_informada = variante_informada.get('cor')
            if cor_informada is not None and (
                not isinstance(cor_informada, str) or len(cor_informada) > 50
            ):
                raise ValueError('Informe uma cor válida com até 50 caracteres.')
            cor = normalizar_cor(cor_informada)
            chave = chave_cor(cor)
            if chave not in variantes_por_cor:
                variantes_por_cor[chave] = {'cor': cor, 'tamanhos': []}

            tamanhos_informados = variante_informada.get('tamanhos')
            if not isinstance(tamanhos_informados, list) or not tamanhos_informados:
                raise ValueError('Cada cor precisa ter ao menos um tamanho.')
            for tamanho_informado in tamanhos_informados:
                if not isinstance(tamanho_informado, dict):
                    raise ValueError('Há um tamanho inválido.')
                tamanho_nome = tamanho_informado.get('nome')
                if not isinstance(tamanho_nome, str) or not tamanho_nome.strip() or len(tamanho_nome.strip()) > 20:
                    raise ValueError('Informe um tamanho com até 20 caracteres.')
                quantidade = inteiro_em_faixa(tamanho_informado.get('quantidade'), 'Quantidade')
                chave_combinacao = (chave, tamanho_nome.strip().casefold())
                if chave_combinacao in combinacoes:
                    raise ValueError('A mesma combinação de cor e tamanho foi informada mais de uma vez.')
                combinacoes.add(chave_combinacao)
                total_combinacoes += 1
                if total_combinacoes > 100:
                    raise ValueError('O cadastro rápido aceita até 100 combinações por produto.')
                variantes_por_cor[chave]['tamanhos'].append({
                    'nome': tamanho_nome.strip(),
                    'estoque': quantidade,
                    'preco': float(preco),
                })
    except ValueError as erro:
        return jsonify({"sucesso": False, "mensagem": str(erro)}), 400

    try:
        if referencia_em_uso(codigo):
            return jsonify({"sucesso": False, "mensagem": f"A referência {codigo.strip()} já está cadastrada."}), 409

        variantes = list(variantes_por_cor.values())
        novo_produto = Produto(
            codigo=codigo.strip(),
            nome=re.sub(r'\s+', ' ', nome.strip()),
            preco=float(preco),
            grade=json.dumps(variantes[0]['tamanhos'], ensure_ascii=False),
            cores=json.dumps([variante['cor'] for variante in variantes], ensure_ascii=False),
            variantes=json.dumps(variantes, ensure_ascii=False),
            etiqueta='NOVO',
            imagem_url='img/default.jpg',
            ativo=ativo,
        )
        sincronizar_estoque_legado(novo_produto, variantes)
        db.session.add(novo_produto)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"sucesso": False, "mensagem": "Esta referência já foi cadastrada. Atualize o estoque."}), 409
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Não foi possível cadastrar um produto pela contagem rápida.')
        return jsonify({"sucesso": False, "mensagem": "Não foi possível cadastrar o produto."}), 500

    return jsonify({
        "sucesso": True,
        "produto_id": novo_produto.id,
        "codigo": novo_produto.codigo,
        "nome": novo_produto.nome,
        "variantes": variantes,
    }), 201


@main_bp.route('/api/admin/produtos/cadastrar', methods=['POST'])
def api_admin_cadastrar_produto():
    if not session.get('admin_logado'): return jsonify({"sucesso": False})
    try:
        codigo = request.form.get('codigo', '').strip()
        nome = request.form.get('nome', '').strip()
        if referencia_em_uso(codigo):
            return jsonify({"sucesso": False, "mensagem": f"A referência {codigo} já está cadastrada."}), 409
        arquivos = [arquivo for arquivo in request.files.getlist('imagens') if arquivo and arquivo.filename]
        precos = ler_precos_formulario(request.form)
        try:
            grade_personalizada = json.loads(request.form.get('grade', '[]'))
        except json.JSONDecodeError:
            grade_personalizada = []
        try:
            cores_personalizadas = json.loads(request.form.get('cores', '[]'))
        except json.JSONDecodeError:
            cores_personalizadas = []
        try:
            variantes_personalizadas = json.loads(request.form.get('variantes', '[]'))
        except json.JSONDecodeError:
            variantes_personalizadas = []
        preco_unico = request.form.get('preco')
        quantidades = [int(request.form.get(tamanho) or 0) for tamanho in ('p', 'm', 'g', 'gg')]
        if not codigo or not nome or not arquivos or not variantes_personalizadas:
            return jsonify({"sucesso": False, "mensagem": "Código, nome e pelo menos uma foto são obrigatórios."})
        eh_conjunto = str(request.form.get('eh_conjunto', '')).casefold() in {'1', 'true', 'on', 'yes'}
        referencia_conjunto = referencia_para_conjunto(
            eh_conjunto, request.form.get('referencia_conjunto'), codigo
        )
        precos_grade = [float(tamanho.get('preco')) for variante in variantes_personalizadas for tamanho in variante.get('tamanhos', []) if tamanho.get('preco') not in (None, '')]
        if not preco_unico and len(precos_grade) != len(grade_personalizada):
            return jsonify({"sucesso": False, "mensagem": "Informe um preço único ou o preço de cada tamanho."})
        preco_base = float(preco_unico or precos_grade[0])
        if preco_unico:
            precos = {'p': None, 'm': None, 'g': None, 'gg': None}
        variantes_normalizadas = []
        for variante in variantes_personalizadas:
            cor = normalizar_cor(variante.get('cor'))
            tamanhos = completar_tamanhos(
                [{'nome': str(t.get('nome', '')).strip(), 'estoque': max(0, int(t.get('estoque', 0))), 'preco': float(t.get('preco') or preco_base)} for t in variante.get('tamanhos', []) if str(t.get('nome', '')).strip()],
                preco_base,
            )
            if tamanhos:
                variantes_normalizadas.append({'cor': cor, 'tamanhos': tamanhos})
        if not variantes_normalizadas:
            return jsonify({"sucesso": False, "mensagem": "Adicione pelo menos um tamanho válido."})
        cores_normalizadas = [cor for cor in (normalizar_cor(item) for item in cores_personalizadas) if cor]
        grade_normalizada = variantes_normalizadas[0]['tamanhos']
        novo_produto = Produto(codigo=codigo, nome=nome, preco=preco_base, preco_p=precos['p'], preco_m=precos['m'], preco_g=precos['g'], preco_gg=precos['gg'], grade=json.dumps(grade_normalizada, ensure_ascii=False), cores=json.dumps(cores_normalizadas), variantes=json.dumps(variantes_normalizadas, ensure_ascii=False), eh_conjunto=eh_conjunto, referencia_conjunto=referencia_conjunto, etiqueta='NOVO', imagem_url='img/default.jpg', estoque_p=quantidades[0], estoque_m=quantidades[1], estoque_g=quantidades[2], estoque_gg=quantidades[3])
        novo_produto.em_promocao = str(request.form.get('em_promocao', '')).casefold() in {'1', 'true', 'on', 'yes'}
        novo_produto.preco_promocional = validar_preco_promocional(
            request.form.get('preco_promocional'),
            novo_produto.em_promocao,
            min(
                (float(tamanho.get('preco') or preco_base) for variante in variantes_normalizadas for tamanho in variante['tamanhos']),
                default=preco_base,
            ),
        )
        db.session.add(novo_produto)
        salvar_imagens_produto(novo_produto, arquivos)
        db.session.commit()
        return jsonify({"sucesso": True})
    except ValueError as erro:
        db.session.rollback()
        return jsonify({"sucesso": False, "mensagem": str(erro)}), 400
    except IntegrityError:
        db.session.rollback()
        return jsonify({"sucesso": False, "mensagem": "Esta referência já foi cadastrada. Atualize a lista de estoque."}), 409
    except Exception as e:
        db.session.rollback()
        return jsonify({"sucesso": False, "mensagem": str(e)})

@main_bp.route('/api/admin/produtos/editar/<int:id>', methods=['POST'])
def api_admin_editar_produto(id):
    if not session.get('admin_logado'): return jsonify({"sucesso": False})
    try:
        prod = Produto.query.get(id)
        if not prod: return jsonify({"sucesso": False, "mensagem": "Produto não encontrado."})

        codigo_novo = request.form.get('codigo', prod.codigo).strip()
        if referencia_em_uso(codigo_novo, ignorar_id=prod.id):
            return jsonify({"sucesso": False, "mensagem": f"A referência {codigo_novo} já está cadastrada em outro produto."}), 409
        codigo_antigo = prod.codigo
        eh_conjunto = str(request.form.get('eh_conjunto', 'true' if prod.eh_conjunto else '')).casefold() in {'1', 'true', 'on', 'yes'}
        referencia_conjunto = referencia_para_conjunto(
            eh_conjunto,
            request.form.get('referencia_conjunto', prod.referencia_conjunto),
            codigo_novo,
            ignorar_id=prod.id,
        )
        prod.codigo = codigo_novo
        prod.eh_conjunto = eh_conjunto
        prod.referencia_conjunto = referencia_conjunto
        if codigo_antigo and codigo_antigo.casefold() != codigo_novo.casefold():
            Produto.query.filter(
                db.func.lower(db.func.trim(Produto.referencia_conjunto)) == codigo_antigo.strip().casefold()
            ).update({Produto.referencia_conjunto: codigo_novo}, synchronize_session=False)
        prod.nome = request.form.get('nome', prod.nome)
        if request.form.get('preco'):
            prod.preco = float(request.form.get('preco'))
        precos = ler_precos_formulario(request.form)
        for tamanho, valor in precos.items():
            setattr(prod, f'preco_{tamanho}', valor)
        if request.form.get('grade'):
            prod.grade = request.form.get('grade')
        if request.form.get('cores') is not None:
            cores_editadas = [cor for cor in (normalizar_cor(item) for item in json.loads(request.form.get('cores', '[]'))) if cor]
            prod.cores = json.dumps(cores_editadas, ensure_ascii=False)
        if request.form.get('variantes'):
            variantes_editadas = json.loads(request.form.get('variantes'))
            variantes_editadas = [
                {
                    'cor': normalizar_cor(variante.get('cor')),
                    'tamanhos': completar_tamanhos(variante.get('tamanhos'), prod.preco),
                }
                for variante in variantes_editadas
            ]
            prod.variantes = json.dumps(variantes_editadas, ensure_ascii=False)
            prod.grade = json.dumps(variantes_editadas[0].get('tamanhos', []) if variantes_editadas else [], ensure_ascii=False)
        if 'em_promocao' in request.form or 'preco_promocional' in request.form:
            prod.em_promocao = str(request.form.get('em_promocao', '')).casefold() in {'1', 'true', 'on', 'yes'}
            precos_produto = [
                float(tamanho.get('preco') or prod.preco)
                for variante in variantes_do_produto(prod)
                for tamanho in variante.get('tamanhos', [])
            ]
            prod.preco_promocional = validar_preco_promocional(
                request.form.get('preco_promocional'),
                prod.em_promocao,
                min(precos_produto, default=float(prod.preco)),
            )

        capa = request.files.get('capa')
        if capa and capa.filename:
            prod.imagem_url = salvar_arquivo_imagem(capa)
            
        salvar_imagens_produto(prod, request.files.getlist('imagens'))

        prod.estoque_p = int(request.form.get('p', prod.estoque_p))
        prod.estoque_m = int(request.form.get('m', prod.estoque_m))
        prod.estoque_g = int(request.form.get('g', prod.estoque_g))
        prod.estoque_gg = int(request.form.get('gg', prod.estoque_gg))

        db.session.commit()
        return jsonify({"sucesso": True})
    except ValueError as erro:
        db.session.rollback()
        return jsonify({"sucesso": False, "mensagem": str(erro)}), 400
    except IntegrityError:
        db.session.rollback()
        return jsonify({"sucesso": False, "mensagem": "Esta referência já está cadastrada em outro produto."}), 409
    except Exception as e:
        db.session.rollback()
        return jsonify({"sucesso": False, "mensagem": str(e)})

@main_bp.route('/api/admin/produtos/<int:produto_id>/imagens/<int:imagem_id>/excluir', methods=['POST'])
def api_admin_excluir_imagem_produto(produto_id, imagem_id):
    if not session.get('admin_logado'):
        return jsonify({"sucesso": False, "mensagem": "Não autorizado."}), 401
    produto = Produto.query.get(produto_id)
    if not produto:
        return jsonify({"sucesso": False, "mensagem": "Produto não encontrado."}), 404
    imagem = ProdutoImagem.query.filter_by(id=imagem_id, produto_id=produto_id).first()
    if not imagem:
        return jsonify({"sucesso": False, "mensagem": "Imagem não encontrada."}), 404

    if produto.imagem_url == imagem.imagem_url:
        restantes = [item for item in produto.imagens if item.id != imagem_id]
        produto.imagem_url = restantes[0].imagem_url if restantes else 'img/default.jpg'

    db.session.delete(imagem)
    db.session.commit()
    return jsonify({"sucesso": True, "imagem_url": produto.imagem_url})


@main_bp.route('/api/admin/produtos/excluir/<int:id>', methods=['POST'])
def api_admin_excluir_produto(id):
    if not session.get('admin_logado'): return jsonify({"sucesso": False})
    try:
        prod = Produto.query.get(id)
        if prod:
            if prod.codigo:
                Produto.query.filter(
                    db.func.lower(db.func.trim(Produto.referencia_conjunto)) == prod.codigo.strip().casefold()
                ).update({Produto.referencia_conjunto: None}, synchronize_session=False)
            db.session.delete(prod)
            db.session.commit()
        return jsonify({"sucesso": True})
    except Exception as e:
        db.session.rollback()
        return jsonify({"sucesso": False, "mensagem": str(e)})

@main_bp.route('/api/admin/dashboard')
def api_admin_dashboard():
    if not session.get('admin_logado'): return jsonify({})
    limpar_carrinhos_abandonados()
    
    pedidos = Pedido.query.all()
    fat = 0; qtd_vendas = 0; pecas = 0; abandonos = 0; abertos = 0; fretes = {}; valor_perdido = 0
    produtos_vendidos = {}
    clientes_compras = {}

    for p in pedidos:
        if p.status in ['PAGO', 'SEPARACAO', 'CONCLUIDO']:
            fat += p.valor_total
            qtd_vendas += 1
            nome_cliente = p.cliente_nome or (p.usuario.nome if p.usuario else 'Cliente não identificado')
            clientes_compras[nome_cliente] = clientes_compras.get(nome_cliente, 0) + 1
            if p.itens and p.itens != '[]':
                for item in json.loads(p.itens):
                    pecas += item['quantidade']
                    nome_base = item['nome']
                    produtos_vendidos[nome_base] = produtos_vendidos.get(nome_base, 0) + item['quantidade']
            tipo_f = p.frete_tipo or 'Não Selecionado'
            fretes[tipo_f] = fretes.get(tipo_f, 0) + 1
        elif p.status == 'ABANDONADO': 
            abandonos += 1
            valor_perdido += p.valor_total
        elif p.status in ['ABERTO', 'PAGAMENTO']: 
            abertos += 1
            
    total_iniciados = abandonos + abertos + qtd_vendas
    taxa_abandono = (abandonos / total_iniciados * 100) if total_iniciados > 0 else 0
    ticket_medio = (fat / qtd_vendas) if qtd_vendas > 0 else 0
    top_produtos = sorted(produtos_vendidos.items(), key=lambda x: x[1], reverse=True)[:5]
    top_clientes = sorted(clientes_compras.items(), key=lambda x: x[1], reverse=True)[:5]
    
    prod_risco = Produto.query.filter(or_(Produto.estoque_p <= 5, Produto.estoque_m <= 5, Produto.estoque_g <= 5, Produto.estoque_gg <= 5)).all()
    risco_ruptura = [{"nome": pr.nome, "estoque": f"P:{pr.estoque_p} M:{pr.estoque_m} G:{pr.estoque_g} GG:{pr.estoque_gg}"} for pr in prod_risco]

    return jsonify({
        "kpis": {"faturamento": fat, "ticket_medio": ticket_medio, "pecas_vendidas": pecas, "taxa_abandono": taxa_abandono, "valor_perdido": valor_perdido},
        "graficos": {"produtos_labels": [x[0][:15]+"..." for x in top_produtos], "produtos_data": [x[1] for x in top_produtos], "clientes_labels": [x[0][:18]+"..." for x in top_clientes], "clientes_data": [x[1] for x in top_clientes], "fretes_labels": list(fretes.keys()), "fretes_data": list(fretes.values())},
        "risco_ruptura": risco_ruptura
    })

@main_bp.route('/api/admin/relatorios')
def api_admin_relatorios():
    if not session.get('admin_logado'): return jsonify({})
    hoje = datetime.utcnow().date()
    datas_labels = [(hoje - timedelta(days=i)).strftime('%d/%m') for i in range(6, -1, -1)]
    
    acessos_data = [0] * 7
    visitas = Visita.query.filter(Visita.data_visita >= datetime.utcnow() - timedelta(days=7)).all()
    for v in visitas:
        dia_str = v.data_visita.strftime('%d/%m')
        if dia_str in datas_labels: acessos_data[datas_labels.index(dia_str)] += 1
            
    vendas_data = [0] * 7
    pedidos = Pedido.query.filter(Pedido.status.in_(['PAGO', 'SEPARACAO', 'CONCLUIDO']), Pedido.data_atualizacao >= datetime.utcnow() - timedelta(days=7)).all()
    for p in pedidos:
        dia_str = p.data_atualizacao.strftime('%d/%m')
        if dia_str in datas_labels: vendas_data[datas_labels.index(dia_str)] += 1

    return jsonify({"labels": datas_labels, "acessos": acessos_data, "vendas": vendas_data})

@main_bp.route('/api/admin/marketing')
def api_admin_marketing():
    if not session.get('admin_logado'): return jsonify({})
    hoje = datetime.utcnow()
    limite_30d = hoje - timedelta(days=30)
    
    visitas = Visita.query.filter(Visita.data_visita >= limite_30d).count()
    pedidos_iniciados = Pedido.query.filter(Pedido.data_atualizacao >= limite_30d).count()
    pedidos_pagos = Pedido.query.filter(Pedido.status.in_(['PAGO', 'SEPARACAO', 'CONCLUIDO']), Pedido.data_atualizacao >= limite_30d).count()
    taxa_conversao = (pedidos_pagos / visitas * 100) if visitas > 0 else 0
    
    abandonados_db = Pedido.query.filter(Pedido.status == 'ABANDONADO', Pedido.data_atualizacao >= limite_30d).all()
    prod_abandonados = {}
    for p in abandonados_db:
        if p.itens and p.itens != '[]':
            for item in json.loads(p.itens):
                nome = item['nome']
                prod_abandonados[nome] = prod_abandonados.get(nome, 0) + item['quantidade']
    
    top_abandonados = sorted(prod_abandonados.items(), key=lambda x: x[1], reverse=True)[:5]
    usuarios_marketing = Usuario.query.filter(
        ~Usuario.email.like('guest+%@checkout.invalid')
    ).order_by(Usuario.nome.asc()).all()
    return jsonify({
        "funil": {"visitas": visitas, "iniciados": pedidos_iniciados, "pagos": pedidos_pagos},
        "conversao": taxa_conversao,
        "top_abandonados": [{"nome": x[0], "qtd": x[1]} for x in top_abandonados],
        "usuarios": [{"id": u.id, "nome": u.nome, "whatsapp": u.whatsapp or "Não informado", "email": u.email} for u in usuarios_marketing]
    })

@main_bp.route('/api/admin/usuarios')
def api_admin_usuarios():
    if not session.get('admin_logado'): return jsonify([])
    usuarios = Usuario.query.filter(
        ~Usuario.email.like('guest+%@checkout.invalid')
    ).order_by(Usuario.nome.asc()).all()
    return jsonify([{
        "id": u.id,
        "nome": u.nome,
        "email": u.email,
        "whatsapp": u.whatsapp or "Não informado",
        "especial": u.cliente_especial,
        "pedidos": sum(1 for pedido in u.pedidos if pedido.status in ['PAGO', 'SEPARACAO', 'CONCLUIDO'])
    } for u in usuarios])

@main_bp.route('/api/admin/usuarios/<int:usuario_id>/especial', methods=['POST'])
def api_admin_marcar_usuario_especial(usuario_id):
    if not session.get('admin_logado'):
        return jsonify({"sucesso": False, "mensagem": "Não autorizado"}), 403
    usuario = Usuario.query.get(usuario_id)
    if not usuario:
        return jsonify({"sucesso": False, "mensagem": "Usuário não encontrado"}), 404
    dados = request.get_json(silent=True) or {}
    usuario.cliente_especial = bool(dados.get('especial'))
    db.session.commit()
    return jsonify({"sucesso": True, "especial": usuario.cliente_especial})

@main_bp.route('/api/admin/gerar-etiqueta/<int:pedido_id>')
def api_gerar_etiqueta(pedido_id):
    if not session.get('admin_logado'): return jsonify({"sucesso": False, "mensagem": "Não autorizado"})
    pedido = Pedido.query.get(pedido_id)
    if not pedido: return jsonify({"sucesso": False, "mensagem": "Pedido não encontrado"})
    if pedido.status not in ['PAGO', 'SEPARACAO', 'CONCLUIDO']: return jsonify({"sucesso": False, "mensagem": "Etiqueta disponível apenas para pedidos confirmados."})
    url_pdf_gerado = f"https://sua-api-de-frete.com/etiquetas/print_pedido_{pedido.id}.pdf"
    return jsonify({"sucesso": True, "url_etiqueta": url_pdf_gerado})

# ==========================================
# CHECKOUT E VALIDAÇÃO DE ESTOQUE
# ==========================================
@main_bp.route('/api/carrinho/sync', methods=['POST'])
@login_required
def sync_carrinho():
    limpar_carrinhos_abandonados()
    dados = request.get_json()
    novo_carrinho = dados.get('carrinho', [])
    valor_frete = float(dados.get('frete', 0))
    frete_tipo = dados.get('frete_tipo', 'Não selecionado')
    endereco_envio = dados.get('endereco', '')

    pedido = Pedido.query.filter_by(usuario_id=current_user.id).filter(Pedido.status.in_(['ABERTO', 'PAGAMENTO'])).first()

    if pedido and pedido.itens != '[]':
        itens_antigos = json.loads(pedido.itens)
        for item in itens_antigos:
            prod = Produto.query.get(item['id'])
            if prod:
                atualizar_estoque_variante(prod, item.get('cor'), item['tamanho'], item['quantidade'])
    
    if novo_carrinho:
        for item in novo_carrinho:
            prod = Produto.query.get(item['id'])
            if not prod:
                db.session.rollback()
                return jsonify({
                    "sucesso": False,
                    "mensagem": f"O produto '{item['nome']}' foi removido do catálogo.",
                    "item_indisponivel": {
                        "cart_id": item.get('cartId'),
                        "id": item['id'],
                        "tamanho": item['tamanho'],
                        "cor": item.get('cor'),
                        "quantidade": int(item['quantidade']),
                    },
                })
            
            variante_configurada = next((variante for variante in variantes_do_produto(prod) if chave_cor(variante.get('cor')) == chave_cor(item.get('cor'))), None)
            tamanho_configurado = next((tamanho for tamanho in (variante_configurada or {}).get('tamanhos', []) if tamanho['nome'].casefold() == str(item['tamanho']).casefold()), None)
            estoque_disp = int(tamanho_configurado.get('estoque', 0)) if tamanho_configurado else 0
            
            if int(item['quantidade']) > estoque_disp:
                db.session.rollback()
                return jsonify({
                    "sucesso": False, 
                    "mensagem": f"O item '{item['nome']}' (Tam: {item['tamanho'].upper()}) esgotou ou não possui a quantidade desejada. Restam {estoque_disp} unidades no momento.",
                    "item_indisponivel": {
                        "cart_id": item.get('cartId'),
                        "id": item['id'],
                        "tamanho": item['tamanho'],
                        "cor": item.get('cor'),
                        "quantidade": int(item['quantidade']),
                    },
                })

    if not novo_carrinho and pedido:
        pedido.itens = '[]'
        pedido.valor_total = 0
        db.session.commit()
        return jsonify({"sucesso": True})

    if not pedido and novo_carrinho:
        pedido = Pedido(usuario_id=current_user.id, status='ABERTO')
        db.session.add(pedido)

    if novo_carrinho:
        carrinho_ajustado = []
        for item in novo_carrinho:
            prod = Produto.query.get(item['id'])
            estoque_disp = atualizar_estoque_variante(prod, item.get('cor'), item['tamanho'], -int(item['quantidade']))
            carrinho_ajustado.append(item)
                    
        pedido.itens = json.dumps(carrinho_ajustado)
        pedido.valor_total = sum(float(i['preco']) * int(i['quantidade']) for i in carrinho_ajustado) + valor_frete
        pedido.frete_tipo = frete_tipo
        if endereco_envio: pedido.endereco = endereco_envio
        pedido.status = 'ABERTO'
        pedido.data_atualizacao = datetime.utcnow()
        db.session.commit()

    return jsonify({"sucesso": True})

def normalizar_whatsapp_convidado(valor):
    numeros = re.sub(r'\D', '', str(valor or ''))
    if numeros.startswith('55') and len(numeros) in (12, 13):
        numeros = numeros[2:]
    return numeros if len(numeros) in (10, 11) else None


@main_bp.route('/api/pedidos/convidado', methods=['POST'])
def criar_pedido_convidado():
    dados = request.get_json(silent=True) or {}
    nome = re.sub(r'\s+', ' ', str(dados.get('nome') or '').strip())
    whatsapp = normalizar_whatsapp_convidado(dados.get('whatsapp'))
    carrinho = dados.get('carrinho')

    if not nome or len(nome) > 100:
        return jsonify({"sucesso": False, "mensagem": "Informe um nome válido."}), 400
    if not whatsapp:
        return jsonify({"sucesso": False, "mensagem": "Informe um WhatsApp brasileiro válido com DDD."}), 400
    if not isinstance(carrinho, list) or not carrinho:
        return jsonify({"sucesso": False, "mensagem": "O carrinho está vazio."}), 400
    if len(carrinho) > 200:
        return jsonify({"sucesso": False, "mensagem": "O pedido contém itens demais."}), 400

    itens_pedido = []
    quantidades_reservadas = {}
    for item in carrinho:
        if not isinstance(item, dict):
            return jsonify({"sucesso": False, "mensagem": "Há um item inválido no carrinho."}), 400
        try:
            produto_id = int(item.get('id'))
            quantidade = int(item.get('quantidade'))
        except (TypeError, ValueError):
            return jsonify({"sucesso": False, "mensagem": "Produto ou quantidade inválida no carrinho."}), 400

        tamanho_nome = str(item.get('tamanho') or '').strip()
        if quantidade < 1 or quantidade > 1000 or not tamanho_nome or len(tamanho_nome) > 20:
            return jsonify({"sucesso": False, "mensagem": "Informe tamanhos e quantidades válidos."}), 400

        produto = Produto.query.get(produto_id)
        if not produto or not produto.ativo:
            return jsonify({"sucesso": False, "mensagem": "Um produto do pedido não está mais disponível."}), 409

        cor_solicitada = item.get('cor')
        variante = next(
            (opcao for opcao in variantes_do_produto(produto)
             if chave_cor(opcao.get('cor')) == chave_cor(cor_solicitada)),
            None,
        )
        tamanho = next(
            (opcao for opcao in (variante or {}).get('tamanhos', [])
             if str(opcao.get('nome', '')).casefold() == tamanho_nome.casefold()),
            None,
        )
        if not tamanho:
            return jsonify({"sucesso": False, "mensagem": f"O tamanho {tamanho_nome} não está disponível para {produto.nome}."}), 409

        chave_estoque = (produto.id, chave_cor(variante.get('cor')), tamanho_nome.casefold())
        estoque_disponivel = max(0, int(tamanho.get('estoque', 0) or 0) - quantidades_reservadas.get(chave_estoque, 0))
        if quantidade > estoque_disponivel:
            return jsonify({
                "sucesso": False,
                "mensagem": f"Estoque insuficiente para {produto.nome}, tamanho {tamanho_nome}. Restam {estoque_disponivel} unidades.",
            }), 409
        quantidades_reservadas[chave_estoque] = quantidades_reservadas.get(chave_estoque, 0) + quantidade

        oferta = oferta_do_produto(produto)
        preco = oferta['preco'] if oferta['desconto'] else float(tamanho.get('preco') or produto.preco)
        itens_pedido.append({
            'id': produto.id,
            'nome': produto.nome,
            'tamanho': str(tamanho['nome']),
            'cor': variante.get('cor'),
            'corAleatoria': bool(item.get('corAleatoria')),
            'preco': round(float(preco), 2),
            'quantidade': quantidade,
            'imagem': produto.imagem_url,
        })

    subtotal = round(sum(item['preco'] * item['quantidade'] for item in itens_pedido), 2)
    if subtotal < VALOR_MINIMO_PEDIDO:
        falta = VALOR_MINIMO_PEDIDO - subtotal
        return jsonify({
            "sucesso": False,
            "mensagem": f"O pedido mínimo é de R$ {VALOR_MINIMO_PEDIDO:.2f}. Adicione mais R$ {falta:.2f} em produtos para finalizar.",
        }), 400

    chave_cliente = hashlib.sha256(whatsapp.encode('utf-8')).hexdigest()
    email_convidado = f'guest+{chave_cliente}@checkout.invalid'
    usuario = Usuario.query.filter_by(email=email_convidado).first()
    if not usuario:
        usuario = Usuario(
            nome=nome,
            email=email_convidado,
            senha=generate_password_hash(secrets.token_urlsafe(32), method='pbkdf2:sha256'),
            whatsapp=whatsapp,
        )
        db.session.add(usuario)
        db.session.flush()

    for produto_id, cor_chave, tamanho_chave in quantidades_reservadas:
        produto = Produto.query.get(produto_id)
        quantidade = quantidades_reservadas[(produto_id, cor_chave, tamanho_chave)]
        variante = next(
            (opcao for opcao in variantes_do_produto(produto) if chave_cor(opcao.get('cor')) == cor_chave),
            None,
        )
        tamanho = next(
            (opcao for opcao in (variante or {}).get('tamanhos', [])
             if str(opcao.get('nome', '')).casefold() == tamanho_chave),
            None,
        )
        atualizar_estoque_variante(produto, (variante or {}).get('cor'), tamanho['nome'], -quantidade)

    pedido = Pedido(
        usuario_id=usuario.id,
        cliente_nome=nome,
        cliente_whatsapp=whatsapp,
        status='ABERTO',
        itens=json.dumps(itens_pedido, ensure_ascii=False),
        valor_total=subtotal,
        frete_tipo='A combinar',
    )
    db.session.add(pedido)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"sucesso": False, "mensagem": "Não foi possível registrar o pedido. Tente novamente."}), 409

    linhas = [f"{item['quantidade']}x {item['nome']} - Tam. {item['tamanho']} - R$ {item['preco'] * item['quantidade']:.2f}" for item in itens_pedido]
    mensagem = '\n'.join([
        f"Olá! Sou {nome} ({whatsapp}) e gostaria de confirmar o pedido #{pedido.id}:",
        *linhas,
        f"Total dos produtos: R$ {subtotal:.2f}",
        "Frete: a combinar",
    ])
    numero_loja = re.sub(r'\D', '', current_app.config.get('WHATSAPP_LOJA') or '5581994597999')
    url_whatsapp = f"https://wa.me/{numero_loja}?text={requests.utils.quote(mensagem)}"
    return jsonify({"sucesso": True, "pedido_id": pedido.id, "url_whatsapp": url_whatsapp}), 201

@main_bp.route('/calcular-frete', methods=['POST'])
def calcular_frete():
    if not current_user.is_authenticated: return jsonify({"sucesso": False, "mensagem": "Faça login para calcular o frete."})
    data = request.get_json()
    cep_destino = data.get('cep', '').replace('-', '')
    carrinho = data.get('carrinho', [])
    if len(cep_destino) != 8: return jsonify({"sucesso": False, "mensagem": "CEP inválido"})
    
    res = requests.get(f"https://viacep.com.br/ws/{cep_destino}/json/")
    opcoes_frete = []
    if res.status_code == 200 and "erro" not in res.json():
        endereco_via_cep = f"{res.json().get('logradouro')}, {res.json().get('bairro')} - {res.json().get('localidade')}/{res.json().get('uf')} - CEP: {cep_destino}"
        pedido = Pedido.query.filter_by(usuario_id=current_user.id).filter(Pedido.status.in_(['ABERTO', 'PAGAMENTO'])).first()
        if pedido:
            pedido.endereco = endereco_via_cep
            db.session.commit()
            
        bp = 15.0 if res.json().get('uf') in ['PE', 'PB', 'AL', 'RN'] else 28.0
        opcoes_frete = [{"id": 1, "nome": "PAC", "transportadora": "Correios", "valor": bp, "prazo": "6 a 8 dias úteis"}, {"id": 2, "nome": "Sedex", "transportadora": "Correios", "valor": bp + 22.50, "prazo": "2 a 3 dias úteis"}, {"id": 3, "nome": ".Package", "transportadora": "Jadlog", "valor": bp - 2.10, "prazo": "5 a 7 dias úteis"}]
    opcoes_frete.append({"id": "excursao", "nome": "Envio por Excursão", "transportadora": "Excursão", "valor": 0.00, "prazo": "A combinar"})
    return jsonify({"sucesso": True, "opcoes": opcoes_frete})

@main_bp.route('/checkout-infinitepay', methods=['POST'])
@login_required
def checkout_pagamento():
    limpar_carrinhos_abandonados()
    pedido = Pedido.query.filter_by(usuario_id=current_user.id).filter(Pedido.status.in_(['ABERTO', 'PAGAMENTO'])).first()
    
    if not pedido or pedido.itens == '[]': 
        return jsonify({"sucesso": False, "mensagem": "Sua reserva expirou (30 minutos) e os itens voltaram ao estoque. Verifique sua sacola, pois algum produto pode ter esgotado."})

    itens_reservados = json.loads(pedido.itens)
    subtotal = sum(float(i['preco']) * int(i['quantidade']) for i in itens_reservados)
    if subtotal < VALOR_MINIMO_PEDIDO:
        falta = VALOR_MINIMO_PEDIDO - subtotal
        return jsonify({
            "sucesso": False,
            "mensagem": f"O pedido mínimo é de R$ {VALOR_MINIMO_PEDIDO:.2f}. Adicione mais R$ {falta:.2f} em produtos para finalizar.",
        })

    dados = request.get_json(silent=True) or {}
    frete = float(dados.get('frete', 0) or 0)

    if current_user.cliente_especial:
        total = subtotal + frete
        resumo = [f"Olá! Sou {current_user.nome} e gostaria de finalizar este pedido:", ""]
        resumo.extend(f"{int(item['quantidade'])}x {item['nome']} - Tam. {item['tamanho']} - R$ {float(item['preco']) * int(item['quantidade']):.2f}" for item in itens_reservados)
        resumo.extend(["", f"Subtotal: R$ {subtotal:.2f}", f"Frete: R$ {frete:.2f}", f"Total: R$ {total:.2f}", f"Pedido de referência: #{pedido.id}"])
        pedido.status = 'PAGAMENTO'
        pedido.valor_total = total
        pedido.data_atualizacao = datetime.utcnow()
        db.session.commit()
        numero_loja = current_app.config.get('WHATSAPP_LOJA', '5581994597999')
        return jsonify({"sucesso": True, "url_whatsapp": f"https://wa.me/{numero_loja}?text={requests.utils.quote(chr(10).join(resumo))}"})

    access_token = os.environ.get('MERCADO_PAGO_ACCESS_TOKEN') or current_app.config.get('MERCADO_PAGO_ACCESS_TOKEN')
    if not access_token:
        return jsonify({"sucesso": False, "mensagem": "Mercado Pago não configurado: defina a variável MERCADO_PAGO_ACCESS_TOKEN antes de finalizar a venda."})

    pedido.status = 'PAGAMENTO'
    pedido.data_atualizacao = datetime.utcnow()
    db.session.commit()

    items_mp = [{"title": f"{i['nome']} (Tam:{i['tamanho']})", "quantity": int(i['quantidade']), "currency_id": "BRL", "unit_price": float(i['preco'])} for i in itens_reservados]
    if frete > 0: items_mp.append({"title": "Frete", "quantity": 1, "currency_id": "BRL", "unit_price": frete})

    payload_mp = {
        "items": items_mp,
        "external_reference": str(pedido.id),
        "payer": {"name": current_user.nome, "email": current_user.email},
        "back_urls": {"success": request.url_root, "failure": request.url_root, "pending": request.url_root},
        "notification_url": f"{request.url_root.rstrip('/')}/api/mercadopago/webhook",
        "auto_return": "approved"
    }

    try:
        r = requests.post(
            "https://api.mercadopago.com/checkout/preferences",
            json=payload_mp,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=20,
        )
        if r.status_code in (200, 201):
            init_point = r.json().get("init_point")
            if not init_point:
                return jsonify({"sucesso": False, "mensagem": "Mercado Pago respondeu sem URL de checkout. Verifique a configuração do token e das permissões do vendedor."})
            return jsonify({"sucesso": True, "url_pagamento": init_point})
        corpo = r.json() if r.content else {}
        mensagem = corpo.get('message') or corpo.get('error') or f"Erro do Mercado Pago ({r.status_code})"
        return jsonify({"sucesso": False, "mensagem": f"Erro MP: {mensagem}"})
    except requests.RequestException as e:
        return jsonify({"sucesso": False, "mensagem": f"Erro de conexão com o Mercado Pago: {str(e)}"})
    except Exception as e:
        return jsonify({"sucesso": False, "mensagem": str(e)})

@main_bp.route('/api/mercadopago/webhook', methods=['POST', 'GET'])
def webhook_mercadopago():
    dados = request.get_json(silent=True) or {}
    payment_id = request.args.get('data.id') or request.args.get('id') or dados.get('data', {}).get('id')

    if payment_id:
        headers = {"Authorization": "Bearer APP_USR-4605924732795730-082514-374272a2de1d3b789462ba88224527e0-125327286"}
        res = requests.get(f"https://api.mercadopago.com/v1/payments/{payment_id}", headers=headers)
        if res.status_code == 200:
            payment_info = res.json()
            status_mp = payment_info.get("status")
            pedido_id = payment_info.get("external_reference")

            if status_mp == "approved" and pedido_id:
                pedido = Pedido.query.get(int(pedido_id))
                if pedido and pedido.status in ['ABERTO', 'PAGAMENTO']:
                    pedido.status = 'PAGO'
                    pedido.data_atualizacao = datetime.utcnow()
                    db.session.commit()

    return jsonify({"status": "received"}), 200