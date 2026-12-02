import re

import pymupdf


REFERENCIA_PATTERN = re.compile(r'^REF(?:ER[ÊE]NCIA)?\.?\s*:?\s*(\d{1,50})$', re.IGNORECASE)
EXTENSOES_IMAGEM_SUPORTADAS = {'jpg', 'jpeg', 'png', 'webp', 'gif'}
MAX_PAGINAS_CATALOGO = 100


def ler_catalogo_pdf(conteudo):
    if not conteudo:
        raise ValueError('O arquivo PDF está vazio.')

    try:
        documento = pymupdf.open(stream=conteudo, filetype='pdf')
    except (pymupdf.EmptyFileError, pymupdf.FileDataError) as erro:
        raise ValueError('O arquivo enviado não é um PDF válido.') from erro

    with documento:
        if documento.is_encrypted:
            raise ValueError('O catálogo PDF está protegido por senha.')
        if documento.page_count == 0:
            raise ValueError('O PDF não contém páginas.')
        if documento.page_count > MAX_PAGINAS_CATALOGO:
            raise ValueError(f'O catálogo pode conter no máximo {MAX_PAGINAS_CATALOGO} páginas.')

        produtos = []
        referencias = set()
        for numero_pagina, pagina in enumerate(documento, start=1):
            linhas = [linha.strip() for linha in pagina.get_text('text').splitlines() if linha.strip()]
            correspondencias = [
                (indice, REFERENCIA_PATTERN.fullmatch(linha))
                for indice, linha in enumerate(linhas)
            ]
            correspondencias = [(indice, match) for indice, match in correspondencias if match]
            if len(correspondencias) != 1:
                raise ValueError(
                    f'Página {numero_pagina}: esperava exatamente uma linha com a referência, por exemplo "REF. 015".'
                )

            indice_referencia, match = correspondencias[0]
            referencia = match.group(1)
            if referencia in referencias:
                raise ValueError(f'Página {numero_pagina}: a referência {referencia} aparece mais de uma vez.')
            referencias.add(referencia)

            nome = next(
                (linha for linha in linhas[indice_referencia + 1:] if not REFERENCIA_PATTERN.fullmatch(linha)),
                '',
            )
            if not nome:
                raise ValueError(f'Página {numero_pagina}: não encontrei o nome do produto após a referência.')
            if len(nome) > 100:
                raise ValueError(f'Página {numero_pagina}: o nome do produto excede 100 caracteres.')

            imagens = {}
            for imagem_info in pagina.get_images(full=True):
                xref = imagem_info[0]
                if xref in imagens:
                    continue
                try:
                    imagem = documento.extract_image(xref)
                except (RuntimeError, ValueError) as erro:
                    raise ValueError(f'Página {numero_pagina}: não foi possível extrair a foto do produto.') from erro
                if imagem['ext'].lower() in EXTENSOES_IMAGEM_SUPORTADAS:
                    imagens[xref] = imagem

            if not imagens:
                raise ValueError(f'Página {numero_pagina}: não encontrei uma foto compatível do produto.')

            imagem = max(imagens.values(), key=lambda item: item['width'] * item['height'])
            produtos.append({
                'referencia': referencia,
                'nome': nome,
                'imagem': imagem['image'],
                'extensao': imagem['ext'].lower(),
            })

    return produtos
