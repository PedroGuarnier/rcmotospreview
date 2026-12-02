/**
 * Leitura do texto de um modelo de documento (contrato, recibo, termos, notificação), a mesma
 * para a tela/impressão (DocumentoImpresso) e para o Word (.docx, lib/docx.ts):
 *
 * - uma linha = um parágrafo; linha vazia = espaço;
 * - linha só de maiúsculas (com ou sem **) = título centralizado (menos abaixo da linha de
 *   assinatura, mesmo com linha vazia no meio: "VENDEDORA" ali é quem assina);
 * - `**trecho**` = negrito (pode ser parte da linha); `**` sem par sai como está;
 * - `{campo}` = valor da venda; campo conhecido sem valor = "[preencher: …]";
 * - linha que começa com "MODELO PROVISÓRIO" = faixa de rascunho;
 * - linha só de traço ("______") = assinatura; `\t` (importado do Word) = tabulação.
 */

export type Trecho =
  | { tipo: "texto"; texto: string; negrito: boolean }
  /** campo com valor */
  | { tipo: "valor"; texto: string; negrito: boolean; campo: string }
  /** campo conhecido sem valor: sai "[preencher: descrição]" */
  | { tipo: "preencher"; texto: string; negrito: boolean; campo: string };

export type Paragrafo =
  | { tipo: "vazio" }
  | { tipo: "traco"; texto: string }
  | { tipo: "provisorio"; texto: string }
  | { tipo: "titulo" | "normal"; trechos: Trecho[] };

const VARIAVEL = /\{(\w+)\}/g;
const SO_TRACO = /^\s*_{5,}\s*$/;
/** Só maiúsculas, espaço e pontuação de título ("TERMO DE DEVOLUÇÃO / DISTRATO"); sem número.
 * A MESMA regra da importação do Word na API (app/importar_docx.py, `e_titulo`): o negrito de
 * um parágrafo só sai dos ** quando a linha é título aqui. Mudou aqui, mude lá. */
const TITULO = /^[A-ZÀ-Ý()/–—\- ]{4,80}$/;

/** "CNPJ da loja (LOJA_CNPJ)" → "CNPJ da loja" */
export function semFonte(descricao: string): string {
  return descricao.replace(/\s*\([^)]*\)\s*$/, "");
}

/** Variáveis usadas no modelo que estão sem valor (descrições, para o aviso de "faltam dados"). */
export function faltando(
  modelo: string,
  valores: Record<string, string | null>,
  variaveis: Record<string, string>,
): string[] {
  const usadas = [...new Set([...modelo.matchAll(VARIAVEL)].map((m) => m[1]))];
  return usadas.filter((v) => v in variaveis && !valores[v]).map((v) => semFonte(variaveis[v]));
}

/** Pedaços da linha com o negrito: `**a** b` → [a (negrito), " b"]. Um `**` sem par fica no texto. */
export function pedacosNegrito(linha: string): { texto: string; negrito: boolean }[] {
  const marcas: number[] = [];
  for (let i = linha.indexOf("**"); i !== -1; i = linha.indexOf("**", i + 2)) marcas.push(i);
  if (marcas.length % 2 === 1) marcas.pop(); // o último ** sem par sai como texto
  const pedacos: { texto: string; negrito: boolean }[] = [];
  let inicio = 0;
  marcas.forEach((marca, i) => {
    const texto = linha.slice(inicio, marca);
    if (texto) pedacos.push({ texto, negrito: i % 2 === 1 });
    inicio = marca + 2;
  });
  const resto = linha.slice(inicio);
  if (resto) pedacos.push({ texto: resto, negrito: false });
  return pedacos;
}

/** Tira as marcas de negrito (para comparar, contar e detectar título). */
export function semMarcas(linha: string): string {
  return pedacosNegrito(linha)
    .map((p) => p.texto)
    .join("");
}

function trechos(
  linha: string,
  valores: Record<string, string | null>,
  variaveis: Record<string, string>,
): Trecho[] {
  const saida: Trecho[] = [];
  for (const { texto, negrito } of pedacosNegrito(linha)) {
    let ultimo = 0;
    for (const m of texto.matchAll(VARIAVEL)) {
      const antes = texto.slice(ultimo, m.index);
      if (antes) saida.push({ tipo: "texto", texto: antes, negrito });
      const campo = m[1];
      const valor = valores[campo];
      if (valor) saida.push({ tipo: "valor", texto: valor, negrito, campo });
      else if (campo in variaveis)
        saida.push({ tipo: "preencher", texto: `[preencher: ${semFonte(variaveis[campo])}]`, negrito, campo });
      else saida.push({ tipo: "texto", texto: m[0], negrito });
      ultimo = (m.index ?? 0) + m[0].length;
    }
    const resto = texto.slice(ultimo);
    if (resto) saida.push({ tipo: "texto", texto: resto, negrito });
  }
  return saida;
}

/** O modelo preenchido, parágrafo por parágrafo. */
export function montarDocumento(
  modelo: string,
  valores: Record<string, string | null>,
  variaveis: Record<string, string>,
): Paragrafo[] {
  // o último parágrafo com texto (a linha vazia entre "______" e "VENDEDORA" não conta)
  let anterior: Paragrafo["tipo"] = "vazio";
  return modelo
    .replace(/\r\n?/g, "\n")
    .split("\n")
    .map((linha): Paragrafo => {
      const p = paragrafo(linha, anterior, valores, variaveis);
      if (p.tipo !== "vazio") anterior = p.tipo;
      return p;
    });
}

/** Onde começa o fecho do documento (local e data, assinaturas, testemunhas): o último
 * parágrafo com texto antes da primeira linha de assinatura. A impressão e o Word não deixam
 * a quebra de página separar o fecho (nem a assinatura do nome embaixo dela). -1: sem
 * assinatura. */
export function inicioDoFecho(paragrafos: Paragrafo[]): number {
  const traco = paragrafos.findIndex((p) => p.tipo === "traco");
  if (traco < 0) return -1;
  for (let i = traco - 1; i >= 0; i--) {
    const p = paragrafos[i];
    if (p.tipo === "vazio") continue;
    // o local e a data ("Teresina/PI, 02/12/2026."): linha curta; uma cláusula longa fica fora
    if (p.tipo === "normal" && p.trechos.reduce((n, t) => n + t.texto.length, 0) <= 160) return i;
    return traco;
  }
  return traco;
}

function paragrafo(
  linha: string,
  anterior: Paragrafo["tipo"],
  valores: Record<string, string | null>,
  variaveis: Record<string, string>,
): Paragrafo {
  if (!linha.trim()) return { tipo: "vazio" };
  if (SO_TRACO.test(linha)) return { tipo: "traco", texto: linha.trim() };
  const limpa = semMarcas(linha).trim();
  if (limpa.startsWith("MODELO PROVISÓRIO")) return { tipo: "provisorio", texto: limpa };
  // Título: a linha inteira só de maiúsculas, antes de trocar os campos (o valor pode vir em
  // maiúsculas). Logo abaixo da linha de assinatura ("VENDEDORA"), é o nome de quem assina.
  const titulo = anterior !== "traco" && TITULO.test(limpa) && /[A-ZÀ-Ý]{2}/.test(limpa);
  return { tipo: titulo ? "titulo" : "normal", trechos: trechos(linha, valores, variaveis) };
}
