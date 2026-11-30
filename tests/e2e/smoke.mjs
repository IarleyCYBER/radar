// Teste E2E da interface (Chromium headless). Uso: BASE=http://127.0.0.1:8765 node tests/e2e/smoke.mjs
import { createRequire } from "module";
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const BASE = process.env.BASE || "http://127.0.0.1:8765";
const SHOTS = process.env.SHOTS || "/tmp/shots";
const email = `e2e${Date.now()}@teste.com`;
const errors = [];
const results = [];
let fails = 0;
const step = async (name, fn) => { try { await fn(); results.push(["OK", name]); } catch (e) { results.push(["FALHA", name, String(e).slice(0, 300)]); try { for (const pg of browser.contexts().flatMap((c) => c.pages())) await pg.screenshot({ path: `${SHOTS}/falha-${++fails}.png` }); } catch {} } };
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(15000);
page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
page.on("console", (m) => m.type() === "error" && !/status of (401|402|404|422)/.test(m.text()) && errors.push("console: " + m.text()));

await step("tela de login carrega", async () => { await page.goto(BASE + "/"); await page.getByRole("heading", { name: "Entrar" }).waitFor(); });
await step("cadastro com aceite de termos", async () => {
  await page.goto(BASE + "/#/cadastro");
  await page.getByLabel("Seu nome").fill("Usuária E2E");
  await page.getByLabel("E-mail", { exact: true }).fill(email);
  await page.getByLabel("Senha", { exact: true }).fill("senhaForte9");
  await page.getByRole("button", { name: /Criar conta/ }).click();
  await page.getByText("É preciso aceitar").waitFor();
  await page.locator("input[type=checkbox]").nth(0).check();
  await page.locator("input[type=checkbox]").nth(1).check();
  await page.getByRole("button", { name: /Criar conta/ }).click();
  await page.getByText("Passo 1 de 5").waitFor();
});
await step("onboarding (5 etapas) e entrar na demonstração", async () => {
  for (let i = 0; i < 4; i++) await page.getByRole("button", { name: "Próximo" }).click();
  await page.screenshot({ path: `${SHOTS}/01-onboarding.png` });
  await page.getByRole("button", { name: "Ver demonstração" }).last().click();
  await page.getByRole("button", { name: "Sair da demonstração" }).waitFor({ timeout: 30000 });
  await page.getByText("oferta-ficticia", { exact: false }).first().waitFor({ timeout: 30000 });
  await page.getByText("Tendências em crescimento").waitFor({ timeout: 30000 });
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${SHOTS}/02-inicio-demo.png`, fullPage: true });
});
await step("explicação do Trend Score abre", async () => {
  await page.getByRole("button", { name: /^Trend \d+.*ver como foi calculado/ }).first().click();
  await page.getByText("como foi calculado").waitFor();
  await page.getByText("Crescimento de anúncios observados").first().waitFor();
  await page.screenshot({ path: `${SHOTS}/03-trend-score.png` });
  await page.keyboard.press("Escape");
});
await step("radar com filtros", async () => {
  await page.getByRole("link", { name: "O que está em alta" }).first().click();
  await page.getByLabel("Agrupar por").selectOption("niche");
  await page.getByRole("columnheader", { name: "Nicho" }).waitFor();
  await page.screenshot({ path: `${SHOTS}/04-radar-nichos.png`, fullPage: true });
  await page.getByLabel("Agrupar por").selectOption("offer");
  await page.getByText("evidências →").first().click();
  await page.getByText("Evolução observada").waitFor();
  await page.screenshot({ path: `${SHOTS}/05-detalhe-oferta.png`, fullPage: true });
});
await step("pesquisa em linguagem natural", async () => {
  await page.getByLabel("Pesquisa em linguagem natural").fill("Quais ofertas de beleza estão em alta no Brasil esta semana?");
  await page.keyboard.press("Enter");
  await page.getByText("Como entendi sua pergunta").waitFor();
  await page.getByText(/Nicho identificado/).waitFor();
  await page.screenshot({ path: `${SHOTS}/06-busca.png`, fullPage: true });
});
await step("anúncios e criativos + padrões + semelhantes", async () => {
  await page.getByRole("link", { name: "Anúncios e criativos" }).first().click();
  await page.getByText(/anúncios · página 1/).waitFor();
  await page.screenshot({ path: `${SHOTS}/07-criativos.png` });
  await page.getByRole("tab", { name: "Padrões" }).click();
  await page.getByRole("heading", { name: "Promessas" }).waitFor();
  await page.getByRole("tab", { name: "Anúncios semelhantes" }).click();
  await page.getByText(/similaridade média/).first().waitFor();
});
await step("minhas campanhas (modo avançado) + conciliação + custos", async () => {
  await page.getByRole("button", { name: "Avançado" }).click();
  await page.getByRole("link", { name: "Minhas campanhas" }).first().click();
  await page.getByText("Investimento × receita atribuída por dia").waitFor();
  await page.screenshot({ path: `${SHOTS}/08-campanhas.png`, fullPage: true });
  await page.getByLabel("Detalhar por").selectOption("ad");
  await page.getByRole("heading", { name: "Resultado por anúncio" }).waitFor();
  await page.getByRole("tab", { name: "Conciliação" }).click();
  await page.getByText("Checkout × plataforma por campanha").waitFor();
  await page.getByRole("tab", { name: "Custos" }).click();
  await page.getByText("Custos cadastrados").waitFor();
  await page.getByRole("tab", { name: "Conexões" }).click();
  await page.getByText("Integração pendente de credenciais do servidor").waitFor();
  await page.screenshot({ path: `${SHOTS}/09-conexoes.png`, fullPage: true });
});
await step("oportunidades com justificativa e salvar", async () => {
  await page.getByRole("link", { name: "Oportunidades" }).first().click();
  await page.getByText("Justificativa").first().waitFor({ timeout: 20000 });
  await page.getByRole("button", { name: "Salvar" }).first().click();
  await page.getByText("Oportunidade salva.").waitFor();
  await page.screenshot({ path: `${SHOTS}/10-oportunidades.png` });
});
await step("relatório PDF e CSV", async () => {
  await page.getByRole("link", { name: "Relatórios" }).first().click();
  const [d1] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "PDF" }).first().click()]);
  if (!(await d1.suggestedFilename()).endsWith("-DEMO.pdf")) throw new Error("nome do PDF sem marcação DEMO: " + (await d1.suggestedFilename()));
  const [d2] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "CSV" }).nth(6).click()]);
  if (!(await d2.suggestedFilename()).endsWith(".csv")) throw new Error("CSV não gerado");
});
await step("alertas com dados de origem", async () => {
  await page.getByRole("link", { name: "Alertas" }).click();
  await page.getByText("Regras de alerta").waitFor();
  await page.screenshot({ path: `${SHOTS}/11-alertas.png` });
});
await step("assinatura: teste ativo, contratar via sandbox, cancelar", async () => {
  await page.getByRole("link", { name: "Minha assinatura" }).first().click();
  await page.getByText("Dias restantes do teste").waitFor();
  await page.getByRole("button", { name: /Contratar agora/ }).click();
  await page.getByText("AMBIENTE DE TESTES — NENHUM PAGAMENTO REAL").waitFor();
  await page.getByRole("button", { name: "Autorizar assinatura de teste" }).click();
  await page.getByText(/Você autorizou a cobrança/).waitFor();
  await page.getByText("visa final 4242").waitFor();
  await page.screenshot({ path: `${SHOTS}/12-assinatura.png`, fullPage: true });
  await page.getByRole("button", { name: "Cancelar assinatura" }).click();
  await page.getByRole("button", { name: "Confirmar cancelamento" }).click();
  await page.getByText(/Cancelamento agendado/).waitFor();
});
await step("sair da demonstração mostra estado vazio real (sem dados inventados)", async () => {
  await page.getByRole("button", { name: "Sair da demonstração" }).click();
  await page.getByRole("link", { name: "Início" }).first().click();
  await page.getByText("Ainda não há anúncios coletados").waitFor({ timeout: 20000 });
  await page.getByText("Nenhuma campanha ou venda conectada").waitFor();
  await page.screenshot({ path: `${SHOTS}/13-inicio-real-vazio.png`, fullPage: true });
});
await step("logout e login", async () => {
  await page.getByRole("button", { name: "Sair" }).first().click();
  await page.getByLabel("E-mail", { exact: true }).fill(email);
  await page.getByLabel("Senha", { exact: true }).fill("errada123");
  await page.getByRole("button", { name: "Entrar" }).click();
  await page.getByText("E-mail ou senha incorretos.").waitFor();
  await page.getByLabel("Senha", { exact: true }).fill("senhaForte9");
  await page.getByRole("button", { name: "Entrar" }).click();
  await page.getByText(/Olá, Usuária/).waitFor();
});
await step("responsivo (celular)", async () => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Abrir menu" }).waitFor();
  await page.screenshot({ path: `${SHOTS}/14-mobile.png` });
  await page.setViewportSize({ width: 1440, height: 900 });
});
await step("admin: acesso negado para usuário comum", async () => {
  await page.goto(BASE + "/#/admin");
  await page.getByText("Área restrita a administradores.").waitFor();
});
await step("admin: painel do proprietário", async () => {
  const ctx2 = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const p2 = await ctx2.newPage();
  p2.setDefaultTimeout(15000);
  p2.on("pageerror", (e) => errors.push("admin pageerror: " + e.message));
  await p2.goto(BASE + "/#/cadastro");
  await p2.getByLabel("Seu nome").fill("Dono");
  await p2.getByLabel("E-mail", { exact: true }).fill(`admin@adradar.test`);
  await p2.getByLabel("Senha", { exact: true }).fill("senhaForte9");
  await p2.locator("input[type=checkbox]").nth(0).check();
  await p2.locator("input[type=checkbox]").nth(1).check();
  await p2.getByRole("button", { name: /Criar conta/ }).click();
  const exists = await Promise.race([p2.getByText("Este e-mail já tem cadastro.").waitFor({ timeout: 8000 }).then(() => true), p2.getByText("Passo 1 de 5").waitFor({ timeout: 8000 }).then(() => false)]).catch(() => false);
  if (exists) {
    await p2.goto(BASE + "/#/entrar");
    await p2.getByLabel("E-mail", { exact: true }).fill("admin@adradar.test");
    await p2.getByLabel("Senha", { exact: true }).fill("senhaForte9");
    await p2.getByRole("button", { name: "Entrar" }).click();
  }
  const skip = p2.getByRole("button", { name: "Pular tutorial" });
  if (await skip.waitFor({ timeout: 5000 }).then(() => true).catch(() => false)) await skip.click();
  await p2.getByRole("link", { name: "Administração" }).click();
  await p2.getByText("Receita recorrente mensal (MRR)").waitFor();
  await p2.screenshot({ path: `${SHOTS}/15-admin.png`, fullPage: true });
  for (const t of ["Usuários", "Pagamentos", "Sistema"]) { await p2.getByRole("tab", { name: t }).click(); await p2.waitForTimeout(400); }
  await p2.getByText("Fontes de dados").waitFor();
});
await step("cliente comum não acessa a central privada (URL direta)", async () => {
  await page.goto(BASE + "/#/central");
  await page.getByText("Página não encontrada.").waitFor();
  const r = await page.evaluate(async () => (await fetch("/api/owner/zeus/state", { headers: { Authorization: "Bearer " + localStorage.getItem("adradar.token") } })).status);
  if (r !== 404) throw new Error("API privada respondeu " + r + " para cliente");
});
await step("proprietário: escritório virtual com agentes reais", async () => {
  const ctx3 = await browser.newContext({ viewport: { width: 1600, height: 1000 } });
  const p3 = await ctx3.newPage();
  p3.setDefaultTimeout(20000);
  p3.on("pageerror", (e) => errors.push("owner pageerror: " + e.message));
  await p3.goto(BASE + "/#/cadastro");
  await p3.getByLabel("Seu nome").fill("Proprietário");
  await p3.getByLabel("E-mail", { exact: true }).fill("dono@zeus.test");
  await p3.getByLabel("Senha", { exact: true }).fill("senhaForte9");
  await p3.locator("input[type=checkbox]").nth(0).check();
  await p3.locator("input[type=checkbox]").nth(1).check();
  await p3.getByRole("button", { name: /Criar conta/ }).click();
  await p3.getByRole("button", { name: "Pular tutorial" }).click();
  await p3.getByRole("link", { name: /Central do proprietário/ }).click();
  await p3.getByText("ZEUS AI COMMAND CENTER").waitFor();
  const n = await p3.locator("[data-agent]").count();
  if (n !== 18) throw new Error("estações: " + n);
  await p3.locator('[data-agent="offer_hunter"]').click();
  await p3.getByRole("button", { name: "Executar agora" }).click();
  await p3.getByText("Comando executado no servidor.").waitFor();
  await p3.getByText(/Concluiu:/).first().waitFor({ timeout: 30000 });
  await p3.getByRole("button", { name: "Pausar" }).click();
  await p3.getByText(/Pausado/).first().waitFor();
  await p3.getByRole("button", { name: "Retomar" }).click();
  await p3.keyboard.press("Escape");
  await p3.getByLabel("Fechar").click().catch(() => {});
  await p3.waitForTimeout(6000);
  await p3.screenshot({ path: `${SHOTS}/16-command-center.png`, fullPage: true });
  await p3.getByText(/→/).first().waitFor({ timeout: 30000 }); // entrega real entre agentes (ZEUS MASTER distribui)
  await p3.getByRole("tab", { name: "Incidentes e correções" }).click();
  await p3.getByText("Enviar patch (nível 2)").waitFor();
  await p3.getByRole("tab", { name: "Logs" }).click();
  await p3.getByText("Acessos à área privada").waitFor();
  await p3.getByText("owner_area.denied").first().waitFor(); // a tentativa do cliente ficou auditada
});

await browser.close();
for (const r of results) console.log(r.join(" | "));
console.log("Erros de JS no navegador:", errors.length ? errors : "nenhum");
process.exit(results.some((r) => r[0] !== "OK") || errors.length ? 1 : 0);
