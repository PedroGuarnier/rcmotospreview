/**
 * Word (.docx) do documento já preenchido, gerado no navegador, sem biblioteca: o .docx é um zip
 * de XMLs, e aqui o zip é "store" (sem compressão; só o CRC32), que é pouco código. Entram os
 * parágrafos, o negrito, os títulos centralizados, a tabulação, a faixa de MODELO PROVISÓRIO e o
 * "[preencher: …]" marcado em amarelo, em página A4. Serve para a loja ajustar algo pontual no
 * Word; o documento oficial continua saindo do modelo (Configurações → Modelos de documentos).
 */

import { inicioDoFecho, type Paragrafo, type Trecho } from "./modeloTexto";

// ---------- zip (store) ----------

const TABELA_CRC = (() => {
  const tabela = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    tabela[n] = c >>> 0;
  }
  return tabela;
})();

export function crc32(dados: Uint8Array): number {
  let crc = 0xffffffff;
  for (let i = 0; i < dados.length; i++) crc = TABELA_CRC[(crc ^ dados[i]) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

/** Zip sem compressão (método 0), nomes em UTF-8. */
export function zipStore(arquivos: { nome: string; dados: Uint8Array }[], quando = new Date()): Uint8Array {
  const utf8 = new TextEncoder();
  const hora = (quando.getHours() << 11) | (quando.getMinutes() << 5) | Math.floor(quando.getSeconds() / 2);
  const dia = ((Math.max(quando.getFullYear(), 1980) - 1980) << 9) | ((quando.getMonth() + 1) << 5) | quando.getDate();
  const locais: Uint8Array[] = [];
  const centrais: Uint8Array[] = [];
  let deslocamento = 0;

  for (const { nome, dados } of arquivos) {
    const n = utf8.encode(nome);
    const crc = crc32(dados);
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true);
    local.setUint16(4, 20, true); // versão necessária
    local.setUint16(6, 0x0800, true); // nome em UTF-8
    local.setUint16(8, 0, true); // store
    local.setUint16(10, hora, true);
    local.setUint16(12, dia, true);
    local.setUint32(14, crc, true);
    local.setUint32(18, dados.length, true);
    local.setUint32(22, dados.length, true);
    local.setUint16(26, n.length, true);
    local.setUint16(28, 0, true);
    locais.push(new Uint8Array(local.buffer), n, dados);

    const central = new DataView(new ArrayBuffer(46));
    central.setUint32(0, 0x02014b50, true);
    central.setUint16(4, 20, true);
    central.setUint16(6, 20, true);
    central.setUint16(8, 0x0800, true);
    central.setUint16(10, 0, true);
    central.setUint16(12, hora, true);
    central.setUint16(14, dia, true);
    central.setUint32(16, crc, true);
    central.setUint32(20, dados.length, true);
    central.setUint32(24, dados.length, true);
    central.setUint16(28, n.length, true);
    // 30: extra, 32: comentário, 34: disco, 36: atributos internos, 38: externos = 0
    central.setUint32(42, deslocamento, true);
    centrais.push(new Uint8Array(central.buffer), n);

    deslocamento += 30 + n.length + dados.length;
  }

  const tamanhoCentral = centrais.reduce((s, p) => s + p.length, 0);
  const fim = new DataView(new ArrayBuffer(22));
  fim.setUint32(0, 0x06054b50, true);
  fim.setUint16(8, arquivos.length, true);
  fim.setUint16(10, arquivos.length, true);
  fim.setUint32(12, tamanhoCentral, true);
  fim.setUint32(16, deslocamento, true);

  const partes = [...locais, ...centrais, new Uint8Array(fim.buffer)];
  const saida = new Uint8Array(partes.reduce((s, p) => s + p.length, 0));
  let pos = 0;
  for (const p of partes) {
    saida.set(p, pos);
    pos += p.length;
  }
  return saida;
}

// ---------- WordprocessingML ----------

/** Escapa para XML e tira os caracteres de controle que o XML não aceita (fica o \t). */
function xml(texto: string): string {
  return texto
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F￾￿]/g, "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/** Propriedades do trecho, na ordem que o esquema do Word exige (b, bCs, color, sz, szCs, highlight). */
function propriedades({ negrito = false, cor = "", tamanho = 0, realce = false }): string {
  return [
    negrito ? "<w:b/><w:bCs/>" : "",
    cor ? `<w:color w:val="${cor}"/>` : "",
    tamanho ? `<w:sz w:val="${tamanho}"/><w:szCs w:val="${tamanho}"/>` : "",
    realce ? '<w:highlight w:val="yellow"/>' : "",
  ].join("");
}

function run(texto: string, props: string): string {
  const rPr = props ? `<w:rPr>${props}</w:rPr>` : "";
  // a tabulação e a quebra de linha do Word são elementos próprios (<w:tab/>, <w:br/>), não
  // caracteres dentro do <w:t> (um valor de várias linhas, como as observações, sairia numa
  // linha só)
  return texto
    .replace(/\r\n?/g, "\n")
    .split("\n")
    .map((linha, l) =>
      linha
        .split("\t")
        .map(
          (pedaco, i) =>
            `<w:r>${rPr}${l > 0 && i === 0 ? "<w:br/>" : ""}${i > 0 ? "<w:tab/>" : ""}${
              pedaco ? `<w:t xml:space="preserve">${xml(pedaco)}</w:t>` : ""
            }</w:r>`,
        )
        .join(""),
    )
    .join("");
}

function runTrecho(t: Trecho, titulo: boolean): string {
  return run(t.texto, propriedades({ negrito: titulo || t.negrito, tamanho: titulo ? 28 : 0, realce: t.tipo === "preencher" }));
}

/** `junto`: fica na mesma página do parágrafo seguinte (fecho e assinaturas). */
function paragrafoXml(p: Paragrafo, junto = false): string {
  const manter = junto ? "<w:keepNext/><w:keepLines/>" : "";
  switch (p.tipo) {
    case "vazio":
      return junto ? `<w:p><w:pPr>${manter}</w:pPr></w:p>` : "<w:p/>";
    case "traco":
      return `<w:p>${manter ? `<w:pPr>${manter}</w:pPr>` : ""}${run(p.texto, "")}</w:p>`;
    case "provisorio": {
      const borda = (lado: string) => `<w:${lado} w:val="single" w:sz="12" w:space="4" w:color="C0271F"/>`;
      const pPr = `<w:pPr><w:pBdr>${["top", "left", "bottom", "right"].map(borda).join("")}</w:pBdr><w:spacing w:before="60" w:after="60"/><w:jc w:val="center"/></w:pPr>`;
      return `<w:p>${pPr}${run(p.texto.toUpperCase(), propriedades({ negrito: true, cor: "C0271F" }))}</w:p>`;
    }
    case "titulo":
      return `<w:p><w:pPr><w:keepNext/><w:spacing w:before="120" w:after="120"/><w:jc w:val="center"/></w:pPr>${p.trechos
        .map((t) => runTrecho(t, true))
        .join("")}</w:p>`;
    case "normal":
      return `<w:p>${manter ? `<w:pPr>${manter}</w:pPr>` : ""}${p.trechos.map((t) => runTrecho(t, false)).join("")}</w:p>`;
  }
}

const NS =
  'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"';

function documentoXml(paragrafos: Paragrafo[], compacto: boolean): string {
  // 1 mm = 56,7 twips. Mesmas margens da impressão: 18 mm; contrato (compacto) 12 × 14 mm.
  const fecho = inicioDoFecho(paragrafos);
  const vertical = compacto ? 680 : 1021;
  const lateral = compacto ? 794 : 1021;
  return (
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
    `<w:document ${NS}><w:body>${paragrafos.map((p, i) => paragrafoXml(p, fecho >= 0 && i >= fecho && i < paragrafos.length - 1)).join("")}` +
    `<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="${vertical}" w:right="${lateral}" w:bottom="${vertical}" w:left="${lateral}" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>` +
    `</w:body></w:document>`
  );
}

function estilosXml(compacto: boolean): string {
  const tamanho = compacto ? 21 : 23; // meio-ponto: 10,5 pt / 11,5 pt
  const linha = compacto ? 252 : 300; // 240 = simples
  return (
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
    `<w:styles ${NS}><w:docDefaults><w:rPrDefault><w:rPr>` +
    `<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:eastAsia="Arial" w:cs="Arial"/>` +
    `<w:sz w:val="${tamanho}"/><w:szCs w:val="${tamanho}"/><w:lang w:val="pt-BR" w:eastAsia="pt-BR" w:bidi="ar-SA"/>` +
    `</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="${linha}" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>` +
    `<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>` +
    `</w:styles>`
  );
}

function propriedadesXml(titulo: string, quando: Date): string {
  const iso = quando.toISOString().replace(/\.\d{3}Z$/, "Z");
  return (
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
    `<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">` +
    `<dc:title>${xml(titulo)}</dc:title><dc:creator>Sistema RC Motos</dc:creator><dc:language>pt-BR</dc:language>` +
    `<dcterms:created xsi:type="dcterms:W3CDTF">${iso}</dcterms:created><dcterms:modified xsi:type="dcterms:W3CDTF">${iso}</dcterms:modified>` +
    `</cp:coreProperties>`
  );
}

const TIPOS =
  `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
  `<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">` +
  `<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>` +
  `<Default Extension="xml" ContentType="application/xml"/>` +
  `<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>` +
  `<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>` +
  `<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>` +
  `</Types>`;

const RELACOES =
  `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
  `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">` +
  `<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>` +
  `<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>` +
  `</Relationships>`;

const RELACOES_DOCUMENTO =
  `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
  `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">` +
  `<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>` +
  `</Relationships>`;

/** O .docx (bytes) do documento já montado (montarDocumento). */
export function gerarDocx(
  paragrafos: Paragrafo[],
  { titulo, compacto = false, quando = new Date() }: { titulo: string; compacto?: boolean; quando?: Date },
): Uint8Array {
  const utf8 = new TextEncoder();
  return zipStore(
    [
      { nome: "[Content_Types].xml", dados: utf8.encode(TIPOS) },
      { nome: "_rels/.rels", dados: utf8.encode(RELACOES) },
      { nome: "docProps/core.xml", dados: utf8.encode(propriedadesXml(titulo, quando)) },
      { nome: "word/_rels/document.xml.rels", dados: utf8.encode(RELACOES_DOCUMENTO) },
      { nome: "word/styles.xml", dados: utf8.encode(estilosXml(compacto)) },
      { nome: "word/document.xml", dados: utf8.encode(documentoXml(paragrafos, compacto)) },
    ],
    quando,
  );
}

export const TIPO_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";

/** "Termo de devolução — venda nº 12" → "Termo de devolucao - venda 12.docx": sem acento nem
 * caractere que o Windows recusa (com acento, alguns navegadores trocam o nome por "download").
 * O "nº" sai inteiro (sem acento viraria um "n" solto). */
export function nomeDoArquivo(titulo: string): string {
  const limpo = titulo
    .replace(/\s*\bn[º°.]\s*(?=\d)/gi, " ")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[º°ª]/g, "")
    .replace(/[—–]/g, "-")
    .replace(/[\\/:*?"<>|]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  return `${limpo || "documento"}.docx`;
}

/** Baixa o arquivo no navegador. */
export function baixarDocx(bytes: Uint8Array, titulo: string): void {
  const url = URL.createObjectURL(new Blob([bytes as BlobPart], { type: TIPO_DOCX }));
  const a = document.createElement("a");
  a.href = url;
  a.download = nomeDoArquivo(titulo);
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
