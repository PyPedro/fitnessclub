# Deploy no Render

## Antes de publicar

1. Crie um banco PostgreSQL no Render, de preferência na mesma região do serviço web, e copie a Internal Database URL.
2. Crie ou atualize o serviço usando o Blueprint deste repositório (`render.yaml`). O plano `starter` e o disco persistente de 1 GB têm custo no Render.
3. Configure as variáveis de ambiente:
   - `DATABASE_URL`: Internal Database URL do PostgreSQL.
   - `SITE_ID=fitnessclub`: identificador exclusivo deste site.
   - `ADMIN_EMAIL` e `ADMIN_PASSWORD`: credenciais fortes para o painel inicial.
   - `MERCADO_PAGO_ACCESS_TOKEN`: token de produção do Mercado Pago.
4. Confirme `SECRET_KEY` (gerada pelo Render), `UPLOAD_DIR=/var/data/uploads` e `WHATSAPP_LOJA` nas variáveis do serviço.
5. Faça o deploy e abra a loja. Na primeira requisição, o sistema cria as tabelas e o administrador inicial usando as credenciais configuradas.

O administrador só é criado automaticamente se ainda não existir nenhum registro e as duas variáveis `ADMIN_EMAIL` e `ADMIN_PASSWORD` estiverem definidas. Defina-as antes do primeiro acesso; alterar as variáveis depois não troca a senha de uma conta já criada.

## Importar estoque inicial

Depois de publicar o código, abra o Shell do serviço Web no Render e execute primeiro a validação:

```powershell
python -m scripts.importar_estoque
```

O comando confere as 38 referências com o catálogo existente e não grava dados. Referências existentes são atualizadas; produtos ausentes são planejados para criação. Referências ambíguas interrompem a carga. Produtos novos serão publicados na vitrine com preço `R$ 0,00`, sem imagem própria, e com um placeholder até que os dados sejam completados. Após conferir a lista de correspondências/criações, execute uma única vez:

```powershell
python -m scripts.importar_estoque --apply
```

A carga atualiza cores, tamanhos e quantidades, preserva imagens e preços de produtos existentes, cria os ausentes com preço zero e sem imagem, e registra sua execução para impedir reaplicação acidental.

## Persistência e pagamentos

O PostgreSQL guarda produtos, clientes e pedidos. `SITE_ID` seleciona um schema PostgreSQL exclusivo, isolando usuários, pedidos, produtos e demais tabelas sem exigir uma `DATABASE_URL` diferente. Este serviço cria e usa o schema `fitnessclub`; o schema `public` e seus dados permanecem intactos. Se o site anterior também passar a usar este código, configure nele `SITE_ID=public`. Defina um identificador diferente em cada serviço que compartilhe a mesma database URL. O schema novo começa sem os registros do schema `public`.

As imagens enviadas pelo painel são gravadas no disco montado em `/var/data`, portanto esse disco precisa permanecer anexado ao serviço. O disco não é compartilhado com outros serviços Render; os arquivos estáticos incluídos no repositório continuam sendo servidos normalmente.

O checkout só inicia quando `MERCADO_PAGO_ACCESS_TOKEN` contém o token correspondente ao ambiente de produção. `WHATSAPP_LOJA` deve conter o número da loja com código do país, apenas dígitos.

Não use o SQLite local como banco de produção: o sistema de arquivos do serviço web é efêmero e não é compartilhado entre instâncias.