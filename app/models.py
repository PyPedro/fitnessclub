from app import db
from flask_login import UserMixin
from datetime import datetime
from sqlalchemy import Boolean
import json


TAMANHOS_PADRAO = ('P', 'M', 'G', 'GG', 'XG', 'XGG')


def completar_tamanhos(tamanhos, preco_padrao):
    tamanhos_completos = [
        tamanho for tamanho in (tamanhos or [])
        if isinstance(tamanho, dict) and str(tamanho.get('nome', '')).strip()
    ]
    tamanhos_existentes = {str(tamanho['nome']).strip().casefold() for tamanho in tamanhos_completos}
    tamanhos_completos.extend(
        {'nome': nome, 'estoque': 0, 'preco': preco_padrao}
        for nome in TAMANHOS_PADRAO
        if nome.casefold() not in tamanhos_existentes
    )
    return tamanhos_completos


class Produto(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    codigo = db.Column(db.String(50), nullable=True)
    nome = db.Column(db.String(100), nullable=False)
    preco = db.Column(db.Float, nullable=False)
    preco_p = db.Column(db.Float, nullable=True)
    preco_m = db.Column(db.Float, nullable=True)
    preco_g = db.Column(db.Float, nullable=True)
    preco_gg = db.Column(db.Float, nullable=True)
    grade = db.Column(db.Text, nullable=True)
    cores = db.Column(db.Text, nullable=True)
    variantes = db.Column(db.Text, nullable=True)
    eh_conjunto = db.Column(Boolean, default=False, nullable=False)
    referencia_conjunto = db.Column(db.String(50), nullable=True)
    etiqueta = db.Column(db.String(50), nullable=False)
    imagem_url = db.Column(db.String(200), nullable=False)
    em_promocao = db.Column(Boolean, default=False, nullable=False)
    preco_promocional = db.Column(db.Float, nullable=True)
    ativo = db.Column(Boolean, default=True, nullable=False)
    
    estoque_p = db.Column(db.Integer, default=0, nullable=False)
    estoque_m = db.Column(db.Integer, default=0, nullable=False)
    estoque_g = db.Column(db.Integer, default=0, nullable=False)
    estoque_gg = db.Column(db.Integer, default=0, nullable=False)
    imagens = db.relationship('ProdutoImagem', backref='produto', cascade='all, delete-orphan', order_by='ProdutoImagem.ordem', lazy=True)

    @property
    def grade_config(self):
        if self.grade:
            try:
                return completar_tamanhos(json.loads(self.grade), self.preco)
            except (TypeError, json.JSONDecodeError):
                pass
        return completar_tamanhos([
            {
                'nome': tamanho,
                'estoque': getattr(self, f'estoque_{tamanho.lower()}', 0),
                'preco': getattr(self, f'preco_{tamanho.lower()}', None) or self.preco,
            }
            for tamanho in TAMANHOS_PADRAO
        ], self.preco)

    @property
    def cores_config(self):
        if not self.cores:
            return []
        try:
            return json.loads(self.cores)
        except (TypeError, json.JSONDecodeError):
            return []

    @property
    def variantes_config(self):
        if self.variantes:
            try:
                variantes = json.loads(self.variantes)
                if variantes:
                    return [
                        {
                            **variante,
                            'tamanhos': completar_tamanhos(variante.get('tamanhos'), self.preco),
                        }
                        for variante in variantes
                        if isinstance(variante, dict)
                    ]
            except (TypeError, json.JSONDecodeError):
                pass
        return [{'cor': None, 'tamanhos': self.grade_config}]

class ProdutoImagem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    produto_id = db.Column(db.Integer, db.ForeignKey('produto.id'), nullable=False, index=True)
    imagem_url = db.Column(db.String(200), nullable=False)
    ordem = db.Column(db.Integer, nullable=False, default=0)

class ImagemSite(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    chave = db.Column(db.String(80), unique=True, nullable=False)
    nome = db.Column(db.String(120), nullable=False)
    imagem_url = db.Column(db.String(200), nullable=False)

class ImportacaoEstoque(db.Model):
    chave = db.Column(db.String(100), primary_key=True)
    executada_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

class Usuario(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    senha = db.Column(db.String(200), nullable=False)
    whatsapp = db.Column(db.String(20), nullable=True)
    cliente_especial = db.Column(Boolean, default=False, nullable=False)

class Admin(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    senha = db.Column(db.String(200), nullable=False)

class Pedido(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuario.id'), nullable=False)
    cliente_nome = db.Column(db.String(100), nullable=True)
    cliente_whatsapp = db.Column(db.String(20), nullable=True)
    origem = db.Column(db.String(20), nullable=False, default='SITE', server_default='SITE')
    forma_pagamento = db.Column(db.String(50), nullable=True)
    desconto = db.Column(db.Float, nullable=False, default=0.0, server_default='0')
    status = db.Column(db.String(50), default='ABERTO') 
    itens = db.Column(db.Text, default='[]')
    valor_total = db.Column(db.Float, default=0.0)
    frete_tipo = db.Column(db.String(100), default='Não selecionado')
    endereco = db.Column(db.String(255), nullable=True)
    data_atualizacao = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    usuario = db.relationship('Usuario', backref=db.backref('pedidos', lazy=True))

class Visita(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    data_visita = db.Column(db.DateTime, default=datetime.utcnow)
    ip = db.Column(db.String(50), nullable=True)