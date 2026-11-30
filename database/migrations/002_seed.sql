-- ZEUS RADAR INTELIGENTE — migração 002: dados de referência (não são métricas).
INSERT INTO plans (id, code, name, price_cents, currency, billing_interval, trial_days, country, active, created_at)
VALUES ('plan_pro_br', 'AD_RADAR_PRO', 'ZEUS RADAR PRO', 6990, 'BRL', 'month', 7, 'BR', 1, '2026-11-29T00:00:00Z')
ON CONFLICT (id) DO NOTHING;

INSERT INTO data_sources (code, name, kind, status, quality_weight, realtime, notes) VALUES
('meta_ad_library', 'Biblioteca de Anúncios da Meta (API oficial)', 'market', 'pending_credentials', 0.9, 0,
 'API Graph /ads_archive. Cobertura completa de anúncios comerciais apenas para anúncios veiculados na UE (DSA); fora da UE a API retorna apenas anúncios sobre temas sociais, eleições ou política. Requer token de acesso aprovado pela Meta.'),
('external_provider', 'Provedor externo autorizado', 'market', 'disabled', 0.75, 0,
 'Arquitetura pronta para provedor contratado. Nenhum provedor contratado ou validado até o momento.'),
('meta_marketing', 'Meta Ads Marketing API (contas próprias)', 'performance', 'pending_credentials', 0.95, 0,
 'Requer App da Meta com ads_read e OAuth do usuário. Dados com atraso típico de algumas horas.'),
('google_ads', 'Google Ads', 'performance', 'disabled', 0.95, 0, 'Etapa posterior. Não implementado.'),
('ga4', 'Google Analytics 4', 'performance', 'disabled', 0.8, 0, 'Etapa posterior. Não implementado.'),
('tracker', 'Rastreamento ZEUS RADAR (UTMs e cliques)', 'attribution', 'connected', 0.85, 1, 'Endpoint próprio de cliques e eventos.'),
('csv_import', 'Importação de arquivos CSV', 'import', 'connected', 0.7, 0, 'Qualidade depende do arquivo enviado pelo usuário.'),
('hotmart', 'Hotmart (webhook)', 'checkout', 'pending_credentials', 0.95, 1, 'Normalizador implementado; não testado com conta real.'),
('kiwify', 'Kiwify (webhook)', 'checkout', 'pending_credentials', 0.95, 1, 'Normalizador implementado; não testado com conta real.'),
('eduzz', 'Eduzz (webhook)', 'checkout', 'pending_credentials', 0.95, 1, 'Normalizador implementado; não testado com conta real.'),
('monetizze', 'Monetizze (webhook)', 'checkout', 'pending_credentials', 0.95, 1, 'Normalizador implementado; não testado com conta real.'),
('stripe_checkout', 'Stripe (vendas do usuário)', 'checkout', 'pending_credentials', 0.95, 1, 'Verificação de assinatura Stripe implementada e testada com eventos assinados localmente.'),
('shopify', 'Shopify (webhook)', 'checkout', 'pending_credentials', 0.95, 1, 'Verificação HMAC implementada; não testado com loja real.'),
('woocommerce', 'WooCommerce (webhook)', 'checkout', 'pending_credentials', 0.95, 1, 'Verificação HMAC implementada; não testado com loja real.'),
('demo', 'DADOS FICTÍCIOS DE DEMONSTRAÇÃO', 'demo', 'connected', 0.0, 0, 'Gerados localmente para demonstrar a interface. Não representam o mercado.')
ON CONFLICT (code) DO NOTHING;

INSERT INTO countries (code, name_pt, region) VALUES
('BR','Brasil','América do Sul'),('US','Estados Unidos','América do Norte'),('PT','Portugal','Europa'),
('ES','Espanha','Europa'),('MX','México','América do Norte'),('AR','Argentina','América do Sul'),
('CO','Colômbia','América do Sul'),('CL','Chile','América do Sul'),('FR','França','Europa'),
('DE','Alemanha','Europa'),('IT','Itália','Europa'),('GB','Reino Unido','Europa'),('CA','Canadá','América do Norte'),
('IE','Irlanda','Europa'),('NL','Países Baixos','Europa'),('PL','Polônia','Europa'),('BE','Bélgica','Europa'),
('AT','Áustria','Europa'),('SE','Suécia','Europa'),('AU','Austrália','Oceania')
ON CONFLICT (code) DO NOTHING;

INSERT INTO niches (id, slug, name, keywords) VALUES
('n_beleza','beleza','Beleza e cuidados pessoais','beleza,skincare,pele,cabelo,maquiagem,sérum,serum,creme,beauty,hair,makeup,belleza,cabello'),
('n_saude','saude','Saúde e bem-estar','saúde,saude,suplemento,vitamina,dor,articulação,sono,health,supplement,salud,bienestar'),
('n_emagrecimento','emagrecimento','Emagrecimento e fitness','emagrecer,emagrecimento,dieta,treino,academia,peso,fitness,weight loss,diet,adelgazar'),
('n_financas','financas','Finanças e investimentos','investir,investimento,renda,dinheiro,finanças,financas,trader,bolsa,money,invest,finanzas'),
('n_educacao','educacao','Educação e cursos','curso,aula,aprenda,mentoria,certificado,inglês,ingles,course,learn,curso online'),
('n_marketing','marketing-digital','Marketing digital e negócios','tráfego,trafego,vendas,marketing,afiliado,negócio,negocio,lançamento,ecommerce,business'),
('n_relacionamento','relacionamento','Relacionamento e desenvolvimento pessoal','relacionamento,conquista,autoestima,ansiedade,produtividade,relationship,confidence'),
('n_casa','casa','Casa e decoração','casa,cozinha,decoração,decoracao,limpeza,organização,home,kitchen,hogar'),
('n_pets','pets','Pets','cachorro,gato,pet,ração,racao,dog,cat,perro'),
('n_moda','moda','Moda e acessórios','roupa,moda,vestido,tênis,tenis,bolsa feminina,relógio,fashion,dress,ropa'),
('n_tecnologia','tecnologia','Tecnologia e gadgets','fone,celular,gadget,smartwatch,carregador,tech,phone,app,software,ia,inteligência artificial'),
('n_infantil','infantil','Infantil e maternidade','bebê,bebe,criança,crianca,maternidade,brinquedo,baby,kids,niños')
ON CONFLICT (id) DO NOTHING;
