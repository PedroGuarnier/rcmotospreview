// Confere os cabeçalhos de segurança de um servidor no ar (site e sistema).
//
//   node scripts/conferir-cabecalhos.mjs https://rcmotos.com.br https://sistema.rcmotos.com.br
//   node scripts/conferir-cabecalhos.mjs http://localhost:3000
//
// Em https, exige também o HSTS (posto pelo Caddy). Sai com erro se faltar algum cabeçalho ou se
// alguma resposta mostrar X-Powered-By. Os cabeçalhos são definidos em next.config.ts.

const OBRIGATORIOS = {
  "x-content-type-options": /^nosniff$/i,
  "referrer-policy": /^strict-origin-when-cross-origin$/i,
  "permissions-policy": /camera=\(\)/,
  "content-security-policy": /frame-ancestors 'none'/,
  "x-frame-options": /^deny$/i,
};
// Páginas, API, prévia de link, manifesto do app instalável, robots e um arquivo da raiz.
const CAMINHOS = ["/", "/login", "/api/auth/eu", "/og/inicio", "/sistema.webmanifest", "/robots.txt", "/logo.png"];

const bases = process.argv.slice(2);
if (bases.length === 0) {
  console.error("Uso: node scripts/conferir-cabecalhos.mjs <endereço> [outro endereço...]");
  process.exit(2);
}

let problemas = 0;
for (const base of bases) {
  for (const caminho of CAMINHOS) {
    const url = new URL(caminho, base);
    let resposta;
    try {
      resposta = await fetch(url, { redirect: "manual" });
    } catch (erro) {
      console.log(`ERRO  ${url}: ${erro.message}`);
      problemas++;
      continue;
    }
    const faltando = Object.entries(OBRIGATORIOS)
      .filter(([nome, padrao]) => !padrao.test(resposta.headers.get(nome) ?? ""))
      .map(([nome]) => nome);
    if (url.protocol === "https:" && !/max-age=\d+/.test(resposta.headers.get("strict-transport-security") ?? "")) {
      faltando.push("strict-transport-security");
    }
    if (resposta.headers.has("x-powered-by")) faltando.push("(sobrando: x-powered-by)");
    problemas += faltando.length ? 1 : 0;
    console.log(`${faltando.length ? "FALTA" : "ok   "} ${resposta.status} ${url}${faltando.length ? `: ${faltando.join(", ")}` : ""}`);
  }
}
process.exit(problemas ? 1 : 0);
