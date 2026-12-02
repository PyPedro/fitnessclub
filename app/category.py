import re
import unicodedata


CATEGORIAS = (
    ('conjuntos', 'Conjuntos'),
    ('calcas', 'Calças'),
    ('saias', 'Saias'),
    ('shorts', 'Shorts'),
    ('tops', 'Tops'),
    ('macaquinhos', 'Macaquinhos'),
    ('vestidos', 'Vestidos'),
    ('casacos', 'Casacos'),
    ('outros', 'Outros'),
)

CATEGORIA_ALIASES = {
    'camisas-blusas': {'tops'},
    'leggings': {'calcas'},
    'vestidos-conjuntos': {'conjuntos', 'macaquinhos', 'vestidos'},
}


def _normalizar(texto):
    texto = unicodedata.normalize('NFKD', str(texto or ''))
    texto = ''.join(caractere for caractere in texto if not unicodedata.combining(caractere))
    return re.sub(r'\s+', ' ', texto).strip().casefold()


def _contem_termo(texto, termo):
    padrao = r'(?<!\w)' + re.escape(termo) + r'(?:s)?(?!\w)'
    return re.search(padrao, texto) is not None


def categoria_por_nome(nome):
    texto = _normalizar(nome)
    if not texto:
        return 'outros'

    regras = (
        ('macaquinhos', ('macaquinho',)),
        ('conjuntos', ('conjunto', 'macacao', 'set')),
        ('vestidos', ('vestido',)),
        ('calcas', ('calca', 'legging', 'pantacourt', 'cargo')),
        ('saias', ('saia', 'longuete')),
        ('shorts', ('short', 'bermuda')),
        ('tops', ('camisa', 'camiseta', 't-shirt', 'blusa', 'cropped', 'regata', 'top', 'body')),
        ('casacos', ('casaco', 'jaqueta', 'moletom', 'corta vento')),
    )
    for categoria, termos in regras:
        if any(_contem_termo(texto, termo) for termo in termos):
            return categoria

    if _contem_termo(texto, 'jeans'):
        return 'calcas'
    if _contem_termo(texto, 'midi'):
        return 'saias'
    return 'outros'


def categorias_para_filtro(slug):
    return CATEGORIA_ALIASES.get(slug, {slug})
