/**
 * A arte das ilustrações-figurinha, como DADOS (uma árvore pequena de elementos SVG).
 * É a fonte única de verdade: `index.tsx` transforma a árvore em elementos React e em texto SVG,
 * então o site e a imagem de compartilhamento (next/og) mostram exatamente o mesmo desenho.
 *
 * Regras do desenho (estilo figurinha do site):
 * - perfil lateral, frente para a direita; contorno navy grosso e uniforme, cantos redondos;
 * - cores chapadas: a pintura do veículo nas partes pintadas, pneus e mecânica em navy/cinza,
 *   detalhes (farol, aro, cubo) em branco/amarelo; sem degradê, sem sombra, sem filtro;
 * - borda branca de recorte (die-cut) em volta, com um fio de tinta por fora;
 * - um viewBox só para todas as silhuetas, com o chão na mesma altura: alinham em grade.
 *
 * SVG simples de propósito (o satori do next/og não entende CSS, <style> nem filtros).
 * Sem import de runtime: este arquivo roda também direto no Node (folha de conferência).
 */

export type Silhueta =
  | "moto-street"
  | "moto-cub"
  | "moto-scooter"
  | "moto-trail"
  | "moto-esportiva"
  | "moto-custom"
  | "carro-hatch"
  | "carro-sedan"
  | "carro-suv"
  | "carro-picape";

export const SILHUETAS: readonly Silhueta[] = [
  "moto-street",
  "moto-cub",
  "moto-scooter",
  "moto-trail",
  "moto-esportiva",
  "moto-custom",
  "carro-hatch",
  "carro-sedan",
  "carro-suv",
  "carro-picape",
];

export const LARGURA = 400;
export const ALTURA = 260;

// ---------------------------------------------------------------------------------------------
// Paleta
// ---------------------------------------------------------------------------------------------

export const NAVY = "#0A0940";
export const AMARELO = "#ECD02F";
const BRANCO = "#FFFFFF";
const CORAL = "#FF6B4A";
/** motor, cubo de roda */
const MECANICA = "#A7AAC2";
/** garfo, escapamento, cromados */
const CROMO = "#DDDFEA";
/** balança, plásticos pretos, para-choque */
const ESCURO = "#34336A";
/** banco */
const BANCO = "#24235A";
/** vidro dos carros */
const VIDRO = "#CFE0FF";

/** espessura do contorno */
const S = 8;
/** largura da borda branca de recorte (para cada lado) */
const B = 9;
/** fio de tinta por fora da borda branca */
const F = 2.5;

// ---------------------------------------------------------------------------------------------
// Cor da pintura
// ---------------------------------------------------------------------------------------------

export type Pintura = { pintura: string; detalhe: string; nome: string | null };

/** sem cor conhecida: amarelo RC */
const PADRAO: Pintura = { pintura: AMARELO, detalhe: NAVY, nome: null };

/** radical da palavra (sem acento, minúscula) → pintura. A ordem importa só para "azul". */
const CORES: { radicais: string[]; pintura: string; detalhe: string; nome: string }[] = [
  { radicais: ["vermelh", "red", "rubi"], pintura: "#E5332A", detalhe: BRANCO, nome: "Vermelho" },
  { radicais: ["pret", "black", "ebano"], pintura: "#36357A", detalhe: BRANCO, nome: "Preto" },
  { radicais: ["branc", "white", "perol"], pintura: BRANCO, detalhe: "#1610C4", nome: "Branco" },
  { radicais: ["prat", "silver"], pintura: "#C8CBD8", detalhe: NAVY, nome: "Prata" },
  { radicais: ["grafit", "chumb"], pintura: "#5E6079", detalhe: BRANCO, nome: "Grafite" },
  { radicais: ["cinz", "gray", "grey"], pintura: "#8F92A9", detalhe: BRANCO, nome: "Cinza" },
  { radicais: ["marinh"], pintura: "#1F2470", detalhe: BRANCO, nome: "Azul-marinho" },
  { radicais: ["azul", "blue"], pintura: "#1610C4", detalhe: BRANCO, nome: "Azul" },
  { radicais: ["amarel", "yellow"], pintura: AMARELO, detalhe: NAVY, nome: "Amarelo" },
  { radicais: ["verd", "green"], pintura: "#1E9C5A", detalhe: BRANCO, nome: "Verde" },
  { radicais: ["vinh", "bordo", "bordeaux", "marsala"], pintura: "#7E1D3B", detalhe: BRANCO, nome: "Vinho" },
  { radicais: ["laranj", "orange", "cobre"], pintura: "#F47C20", detalhe: NAVY, nome: "Laranja" },
  { radicais: ["marrom", "brown", "cafe"], pintura: "#7A4B2C", detalhe: BRANCO, nome: "Marrom" },
  { radicais: ["bege", "areia", "champa", "creme"], pintura: "#DFCCA5", detalhe: NAVY, nome: "Bege" },
  { radicais: ["dourad", "ouro", "gold"], pintura: "#CDA53C", detalhe: NAVY, nome: "Dourado" },
  { radicais: ["rosa", "pink"], pintura: "#F08DB4", detalhe: NAVY, nome: "Rosa" },
  { radicais: ["rox", "violet", "lilas", "purp"], pintura: "#6A3DB8", detalhe: BRANCO, nome: "Roxo" },
];

const AZUL_CLARO: Pintura = { pintura: "#5AA2FF", detalhe: NAVY, nome: "Azul-claro" };

/** minúsculas, sem acento, só letras/números separados por espaço; letra e número viram palavras */
export function normalizar(texto: string): string {
  return texto
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/([a-z])(\d)/g, "$1 $2")
    .replace(/(\d)([a-z])/g, "$1 $2")
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

export function corDaPintura(cor: string | null | undefined): Pintura {
  if (!cor) return PADRAO;
  const palavras = normalizar(cor).split(" ").filter(Boolean);
  // a primeira palavra que é cor manda ("Prata Bari", "Preto Fosco", "Vermelho Racing")
  for (const palavra of palavras) {
    const achada = CORES.find((c) => c.radicais.some((r) => palavra.startsWith(r)));
    if (!achada) continue;
    if (achada.nome === "Azul" && palavras.some((p) => p.startsWith("clar") || p.startsWith("celest")))
      return AZUL_CLARO;
    if (achada.nome === "Azul" && palavras.some((p) => p.startsWith("marinh"))) {
      const marinho = CORES.find((c) => c.nome === "Azul-marinho")!;
      return { pintura: marinho.pintura, detalhe: marinho.detalhe, nome: marinho.nome };
    }
    return { pintura: achada.pintura, detalhe: achada.detalhe, nome: achada.nome };
  }
  if (palavras.some((p) => p.startsWith("celest"))) return AZUL_CLARO;
  return PADRAO;
}

// ---------------------------------------------------------------------------------------------
// Silhueta pelo modelo
// ---------------------------------------------------------------------------------------------

/** cada regra é uma sequência de palavras (já normalizadas) que precisa aparecer em ordem, colada */
const REGRAS_MOTO: [Silhueta, string[]][] = [
  // motoneta (cub): rodas de moto, passagem baixa entre banco e guidão, motor deitado embaixo
  ["moto-cub", ["biz", "pop", "crypton", "dream", "c 100", "phoenix", "motoneta", "cub", "web", "jonny"]],
  [
    "moto-scooter",
    [
      "pcx", "nmax", "n max", "xmax", "x max", "lead", "elite", "neo", "burgman", "adv", "sh",
      "citycom", "fluo", "jet", "cityclass", "scooter", "vespa", "lambretta", "zig", "address", "fly",
      "downtown", "cruisym", "joymax",
    ],
  ],
  [
    "moto-custom",
    [
      "harley", "indian", "shadow", "boulevard", "iron", "midnight", "drag star", "dragstar", "intruder",
      "mirage", "virago", "rebel", "vulcan", "bobber", "softail", "sportster", "fat boy", "fatboy",
      "fat bob", "breakout", "custom", "chopper", "meteor", "street glide", "road king", "heritage",
      "nightster", "scout", "chief", "eliminator", "marauder", "laser", "super glide", "dyna",
    ],
  ],
  [
    "moto-esportiva",
    [
      "ninja", "cbr", "yzf", "r 1", "r 3", "r 6", "r 7", "r 15", "r 125", "gsx r", "gsxr", "zx",
      "panigale", "rr", "rsv", "rc", "daytona", "hayabusa", "supersport", "comet gt", "rs 660", "rs 4",
    ],
  ],
  [
    "moto-trail",
    [
      "bros", "xre", "xr", "lander", "crosser", "tenere", "crf", "sahara", "xt", "xtz", "dt", "tornado",
      "nx", "nxr", "falcon", "klx", "kx", "ttr", "wr", "dr", "drz", "himalayan", "v strom", "vstrom",
      "versys", "gs", "africa", "tiger", "trail", "cross", "enduro", "x", "adventure", "sertao",
      "transalp", "xl", "exc", "scrambler", "explorer", "dakar", "multistrada", "pan america", "yz",
    ],
  ],
];

const REGRAS_CARRO: [Silhueta, string[]][] = [
  [
    "carro-picape",
    [
      "strada", "saveiro", "toro", "hilux", "s 10", "ranger", "montana", "oroch", "frontier", "amarok",
      "l 200", "triton", "maverick", "ram", "rampage", "courier", "pampa", "picape", "pick up", "pickup",
      "f 250", "f 1000", "d 20", "titano", "tacoma", "silverado", "f 150",
    ],
  ],
  [
    "carro-suv",
    [
      "compass", "renegade", "commander", "hr v", "hrv", "wr v", "wrv", "cr v", "crv", "zr v", "creta",
      "kicks", "t cross", "tcross", "tracker", "duster", "ecosport", "eco sport", "pulse", "fastback",
      "nivus", "taos", "tiguan", "sw 4", "pajero", "outlander", "asx", "eclipse cross", "sportage",
      "tucson", "ix 35", "santa fe", "rav 4", "corolla cross", "territory", "equinox", "trailblazer",
      "captur", "kardian", "aircross", "2008", "3008", "tiggo", "haval", "h 6", "song", "yuan",
      "sorento", "bronco", "suv", "jeep", "q 3", "q 5", "x 1", "x 3", "evoque", "discovery", "freemont",
      "journey", "range rover", "c 4 cactus", "kona", "seltos", "stonic", "jimny", "vitara", "sx 4",
    ],
  ],
  [
    "carro-sedan",
    [
      "corolla", "civic", "cruze", "virtus", "voyage", "cronos", "prisma", "onix plus", "hb 20 s",
      "logan", "versa", "city", "sentra", "jetta", "siena", "grand siena", "cobalt", "fluence", "sedan",
      "seda", "camry", "accord", "fusion", "linea", "classic", "vectra", "astra sedan", "etios sedan",
      "yaris sedan", "fiesta sedan", "focus sedan", "polo sedan", "ka sedan", "corsa sedan", "passat",
      "c 180", "a 4", "a 3 sedan", "320", "cerato", "elantra", "azera", "altima", "mondeo", "galant",
      "lancer", "symbol", "dolphin", "seal", "march sedan", "bora",
    ],
  ],
];

/** exceções que vencem as regras acima (ex.: "City Hatchback" é hatch, "XR" da CB 1000 é street) */
const HATCH_MESMO = ["hatch", "hatchback"];

function contem(palavras: string[], sequencia: string): boolean {
  const alvo = sequencia.split(" ");
  for (let i = 0; i + alvo.length <= palavras.length; i++) {
    if (alvo.every((p, j) => palavras[i + j] === p)) return true;
  }
  return false;
}

export function silhuetaDoVeiculo(v: { tipo: "moto" | "carro"; marca: string; modelo: string }): Silhueta {
  const palavras = normalizar(`${v.marca} ${v.modelo}`).split(" ").filter(Boolean);
  if (v.tipo === "carro") {
    const modelo = normalizar(v.modelo).split(" ");
    for (const [silhueta, chaves] of REGRAS_CARRO) {
      if (silhueta === "carro-sedan" && HATCH_MESMO.some((h) => modelo.includes(h))) continue;
      // "Corolla Cross" é SUV e vem antes do "Corolla" sedã
      if (chaves.some((chave) => contem(palavras, chave))) return silhueta;
    }
    return "carro-hatch";
  }
  for (const [silhueta, chaves] of REGRAS_MOTO) {
    if (chaves.some((chave) => contem(palavras, chave))) return silhueta;
  }
  return "moto-street";
}

// ---------------------------------------------------------------------------------------------
// Árvore SVG
// ---------------------------------------------------------------------------------------------

export type Atributos = Record<string, string | number>;
/**
 * Um elemento do desenho. `so` restringe a camada: "arte" (não entra na borda de recorte, ex.:
 * linhas internas) ou "recorte" (só ajuda a fechar a borda, ex.: o miolo entre as rodas).
 */
export type No = { t: "path" | "circle" | "ellipse" | "rect" | "polyline" | "line"; a: Atributos; so?: "arte" | "recorte" };
export type Elemento = { t: string; a: Atributos; filhos?: Elemento[] };

type Ponto = readonly [number, number];

const r1 = (n: number) => Math.round(n * 10) / 10;
const pts = (lista: readonly Ponto[]) => lista.map(([x, y]) => `${r1(x)},${r1(y)}`).join(" ");

/** forma preenchida com contorno */
const forma = (d: string, fill: string): No => ({ t: "path", a: { d, fill } });
const circulo = (cx: number, cy: number, r: number, fill: string): No => ({ t: "circle", a: { cx, cy, r, fill } });
/** linha de detalhe por dentro da figura (mais fina que o contorno; não entra no recorte) */
const traco = (lista: readonly Ponto[], cor = NAVY, largura = 5): No => ({
  t: "polyline",
  a: { points: pts(lista), fill: "none", stroke: cor, "stroke-width": largura },
  so: "arte",
});
/** tubo (garfo, escape, guidão): contorno navy por fora e a cor por dentro, pontas redondas */
function tubo(lista: readonly Ponto[], largura: number, cor: string): No[] {
  const base = { points: pts(lista), fill: "none" };
  return [
    { t: "polyline", a: { ...base, stroke: NAVY, "stroke-width": largura + S } },
    { t: "polyline", a: { ...base, stroke: cor, "stroke-width": largura }, so: "arte" },
  ];
}
/** só para fechar a borda de recorte */
const casca = (lista: readonly Ponto[]): No => ({ t: "path", a: { d: `M${pts(lista)}Z` }, so: "recorte" });

/** ponto no círculo; ângulo em graus, 0 = frente (direita), 90 = para cima */
const noCirculo = (cx: number, cy: number, r: number, graus: number): Ponto => [
  cx + r * Math.cos((graus * Math.PI) / 180),
  cy - r * Math.sin((graus * Math.PI) / 180),
];

/** para-lama: faixa curva em volta da roda, de `de` a `ate` graus (anti-horário) */
function paralama(cx: number, cy: number, dentro: number, fora: number, de: number, ate: number, cor: string): No {
  const [ax, ay] = noCirculo(cx, cy, fora, de);
  const [bx, by] = noCirculo(cx, cy, fora, ate);
  const [c1, c2] = noCirculo(cx, cy, dentro, ate);
  const [d1, d2] = noCirculo(cx, cy, dentro, de);
  const grande = ate - de > 180 ? 1 : 0;
  return forma(
    `M${r1(ax)},${r1(ay)}A${fora},${fora} 0 ${grande} 0 ${r1(bx)},${r1(by)}L${r1(c1)},${r1(c2)}A${dentro},${dentro} 0 ${grande} 1 ${r1(d1)},${r1(d2)}Z`,
    cor,
  );
}

/**
 * Roda: pneu navy, aro (sem contorno: encosta no pneu) e cubo amarelo.
 * `estilo`: número de braços da roda de liga, ou "raiada" (raios finos, de trail e custom).
 */
function roda(cx: number, cy: number, r: number, estilo: number | "raiada", aro = BRANCO, proporcaoAro = 0.7): No[] {
  const ra = r * proporcaoAro;
  const nos: No[] = [circulo(cx, cy, r, NAVY), { t: "circle", a: { cx, cy, r: r1(ra), fill: aro, stroke: "none" }, so: "arte" }];
  if (estilo === "raiada") {
    for (let i = 0; i < 12; i++) {
      const g = i * 30;
      nos.push(traco([noCirculo(cx, cy, r * 0.16, g + 18), noCirculo(cx, cy, ra, g)], NAVY, 2.5));
    }
  } else {
    for (let i = 0; i < estilo; i++) {
      const g = 90 + (360 / estilo) * i;
      nos.push(traco([noCirculo(cx, cy, r * 0.2, g), noCirculo(cx, cy, ra - 3, g)], NAVY, 7));
    }
  }
  nos.push({ t: "circle", a: { cx, cy, r: r1(r * 0.17), fill: AMARELO, "stroke-width": 5 }, so: "arte" });
  return nos;
}

/**
 * Roda de liga das motos de rua (CG, Factor, Pop): pneu navy grosso, friso claro, miolo escuro com
 * braços claros e cubo cinza — o acabamento dos desenhos feitos à mão da vitrine.
 */
function rodaLiga(cx: number, cy: number, r: number, bracos: number): No[] {
  const nos: No[] = [
    circulo(cx, cy, r, NAVY),
    { t: "circle", a: { cx, cy, r: r1(r * 0.74), fill: CROMO, stroke: "none" }, so: "arte" },
    { t: "circle", a: { cx, cy, r: r1(r * 0.64), fill: ESCURO, "stroke-width": 3 }, so: "arte" },
  ];
  for (let i = 0; i < bracos; i++) {
    const g = 90 + (360 / bracos) * i;
    nos.push(traco([noCirculo(cx, cy, r * 0.18, g), noCirculo(cx, cy, r * 0.6, g + 14)], MECANICA, 5));
  }
  nos.push({ t: "circle", a: { cx, cy, r: r1(r * 0.2), fill: MECANICA, "stroke-width": 4 }, so: "arte" });
  return nos;
}

// ---------------------------------------------------------------------------------------------
// Motos (chão em y = 236; frente para a direita)
// ---------------------------------------------------------------------------------------------

type Desenho = (p: Pintura) => No[];

/**
 * CG 160, Fan, Titan, Factor, Fazer: a moto de rua de hoje. Rodas grandes de liga, tanque anguloso
 * com aba lateral, motor escuro com tampa clara, rabeta fina e pontuda com alça, escape longo com
 * protetor, farol de carenagem pequena.
 */
const motoStreet: Desenho = ({ pintura, detalhe }) => {
  const tras: Ponto = [96, 186];
  const frente: Ponto = [308, 186];
  return [
    casca([tras, [60, 92], [190, 100], [262, 64], [304, 86], frente, [262, 214], [140, 214]]),
    ...rodaLiga(...tras, 50, 5),
    // balança e amortecedor
    ...tubo([tras, [192, 182]], 10, ESCURO),
    ...tubo([[122, 172], [144, 112]], 8, MECANICA),
    traco([[126, 156], [138, 160]], NAVY, 3),
    traco([[130, 144], [142, 148]], NAVY, 3),
    traco([[134, 132], [146, 136]], NAVY, 3),
    // motor: cárter escuro, cilindro claro inclinado para a frente, com aletas
    forma("M178,176Q178,158 196,156L250,156Q262,170 252,192Q244,208 224,208L198,208Q178,208 178,192Z", ESCURO),
    forma("M206,160L222,126L262,132L252,164Z", MECANICA),
    traco([[218, 136], [256, 141]], NAVY, 4),
    traco([[214, 145], [253, 150]], NAVY, 4),
    traco([[210, 154], [250, 159]], NAVY, 4),
    forma("M188,174Q188,166 198,166L220,166Q230,166 230,176L230,190Q230,198 220,198L198,198Q188,198 188,190Z", MECANICA),
    // escape: curva por baixo do motor e silencioso longo subindo para trás
    ...tubo([[254, 170], [258, 196], [240, 214], [204, 214]], 7, CROMO),
    ...tubo([[210, 208], [118, 182]], 17, CROMO),
    forma("M172,184L212,194L208,210L168,200Z", ESCURO),
    forma("M108,172L124,176L120,192L104,188Z", ESCURO),
    // rabeta fina subindo para trás, tampa lateral
    forma("M204,116L120,106L70,84Q56,80 54,90L60,102Q104,120 136,150L184,152L204,130Z", pintura),
    traco([[112, 118], [168, 142]], detalhe, 5),
    forma("M54,90L46,86Q40,94 46,102L60,102Z", CORAL),
    ...tubo([[150, 102], [98, 88]], 4, ESCURO),
    // banco em dois níveis, garupa mais alta
    forma("M210,112Q182,104 152,100L126,92Q96,82 88,90L92,98L124,102L206,122Z", BANCO),
    // tanque anguloso, mais baixo na traseira
    forma("M196,118Q194,98 214,90L254,78Q274,76 280,92L276,110L242,126L210,128Z", pintura),
    // aba lateral do tanque, na frente do motor, com o grafismo
    forma("M232,110L282,98L276,128Q266,150 244,152L224,148Z", pintura),
    forma("M242,140L274,114L268,130Q260,142 246,146Z", detalhe),
    // roda da frente, garfo (bengala clara embaixo, escura em cima), para-lama
    ...rodaLiga(...frente, 50, 5),
    ...tubo([frente, [278, 106]], 10, CROMO),
    ...tubo([[280, 110], [272, 84]], 11, ESCURO),
    paralama(...frente, 52, 66, 28, 112, pintura),
    // guidão e retrovisor
    ...tubo([[272, 80], [266, 66], [244, 62]], 6, ESCURO),
    ...tubo([[264, 68], [270, 46]], 3, ESCURO),
    { t: "ellipse", a: { cx: 272, cy: 41, rx: 10, ry: 6, fill: ESCURO } },
    // farol com carenagem pequena e pisca
    forma("M278,82L300,88Q310,102 304,118L288,120Q276,104 278,82Z", ESCURO),
    forma("M290,96L305,101L302,116L292,114Z", BRANCO),
    circulo(286, 130, 5, AMARELO),
  ];
};

/**
 * Pop, Biz, Crypton, Dream: motoneta. Rodas de moto (menores que a da CG), passagem baixa entre o
 * banco e o escudo, motor deitado embaixo, carenagem do guidão com farol.
 */
const motoCub: Desenho = ({ pintura, detalhe }) => {
  const tras: Ponto = [104, 194];
  const frente: Ponto = [302, 194];
  return [
    casca([tras, [66, 108], [212, 112], [258, 60], [304, 66], frente, [260, 224], [140, 224]]),
    ...rodaLiga(...tras, 42, 5),
    // balança e amortecedor
    ...tubo([tras, [186, 196]], 9, ESCURO),
    ...tubo([[124, 184], [140, 130]], 7, MECANICA),
    traco([[128, 168], [138, 171]], NAVY, 3),
    traco([[131, 156], [141, 159]], NAVY, 3),
    // motor deitado: carcaça clara e cilindro para a frente
    forma("M164,200Q164,180 186,178L222,178L256,186L254,206L232,214L186,214Q164,214 164,200Z", MECANICA),
    traco([[232, 186], [234, 206]], NAVY, 4),
    traco([[242, 188], [244, 206]], NAVY, 4),
    { t: "circle", a: { cx: 190, cy: 198, r: 10, fill: CROMO, "stroke-width": 4 }, so: "arte" },
    // escape por baixo, silencioso cromado
    ...tubo([[250, 208], [234, 222], [196, 222]], 6, CROMO),
    ...tubo([[204, 218], [124, 204]], 14, CROMO),
    forma("M114,196L128,199L125,212L111,209Z", ESCURO),
    // carenagem de trás: sob o banco, descendo até o motor
    forma("M212,120L98,110Q72,106 66,118L70,130Q104,134 138,150Q160,162 172,180L214,180Q206,150 212,132Z", pintura),
    traco([[104, 126], [186, 150]], detalhe, 5),
    forma("M66,118L58,117Q53,125 59,131L70,130Z", CORAL),
    ...tubo([[140, 106], [94, 100]], 4, ESCURO),
    // banco longo
    forma("M216,118Q166,100 108,102Q86,103 88,112L94,118L212,128Z", BANCO),
    // espinha: carenagem que desce da coluna de direção até o motor (a passagem baixa fica livre)
    forma("M252,84L284,80Q292,96 282,114L250,168Q238,188 214,188L200,184Q226,154 240,112Z", pintura),
    forma("M232,170L272,112L262,140Q252,162 240,172Z", detalhe),
    // assoalho / pedaleira
    forma("M196,186L232,188L228,198L194,198Z", ESCURO),
    // roda da frente, garfo, para-lama
    ...rodaLiga(...frente, 42, 5),
    ...tubo([frente, [272, 96]], 9, CROMO),
    paralama(...frente, 44, 57, 26, 128, pintura),
    // guidão com carenagem e farol, manopla e retrovisor
    ...tubo([[262, 64], [242, 60]], 5, ESCURO),
    ...tubo([[266, 60], [270, 40]], 3, ESCURO),
    { t: "ellipse", a: { cx: 272, cy: 35, rx: 9, ry: 5, fill: ESCURO } },
    forma("M256,76Q254,64 266,62L292,64Q304,68 302,78L296,88L260,88Z", pintura),
    forma("M290,70L304,74Q306,82 298,86L290,84Z", BRANCO),
  ];
};

/** PCX, NMax, Lead, Burgman: rodas pequenas, assoalho, escudo frontal, traseira fechada */
const motoScooter: Desenho = ({ pintura, detalhe }) => {
  const tras: Ponto = [118, 204];
  const frente: Ponto = [294, 204];
  return [
    casca([tras, [120, 140], [260, 110], frente, [250, 222], [150, 222]]),
    ...roda(...tras, 32, 5),
    // braço do motor até a roda
    forma("M122,198L180,180Q196,178 198,192L192,204L130,212Q116,208 122,198Z", MECANICA),
    // traseira fechada, a borda de baixo sobe por cima da roda
    forma("M70,128Q72,112 94,110L206,114Q222,118 220,140Q216,168 194,184L178,186Q170,158 144,150Q110,146 84,146Q68,142 70,128Z", pintura),
    traco([[96, 130], [196, 136]], detalhe, 5),
    forma("M68,130L60,129Q56,137 62,143L74,146Z", CORAL),
    // assoalho
    forma("M180,184L250,182Q258,184 256,194L184,198Z", ESCURO),
    // banco em dois níveis
    forma("M90,112Q90,96 110,96L146,98Q160,88 180,90L208,94Q222,96 218,108L214,116L92,114Z", BANCO),
    traco([[154, 100], [204, 100]], "#4A4987", 4),
    // escudo frontal (protetor de pernas)
    forma("M238,190Q246,150 252,112L258,84L288,82Q306,104 306,138Q304,160 290,168L270,172Q256,180 252,190Z", pintura),
    traco([[266, 104], [282, 156]], detalhe, 5),
    // roda da frente e para-lama
    ...roda(...frente, 32, 5),
    paralama(...frente, 36, 49, 25, 145, pintura),
    // guidão com carenagem e farol
    forma("M240,80Q238,62 256,60L294,60Q310,62 308,76L302,88L244,90Z", pintura),
    ...tubo([[246, 66], [226, 62]], 5, ESCURO),
    forma("M290,64L308,66Q314,73 306,82L290,82Z", BRANCO),
  ];
};

/** Bros, XRE, Lander: alta, rodas raiadas, para-lama alto, banco reto e longo, escape alto */
const motoTrail: Desenho = ({ pintura, detalhe }) => {
  const tras: Ponto = [104, 190];
  const frente: Ponto = [304, 190];
  return [
    casca([tras, [140, 140], [260, 130], frente, [250, 200], [150, 200]]),
    ...roda(...tras, 46, "raiada"),
    ...tubo([tras, [190, 168]], 8, ESCURO),
    ...tubo([[136, 166], [152, 110]], 7, AMARELO),
    ...tubo([[262, 98], [252, 148]], 7, ESCURO),
    // motor alto, com protetor de cárter
    forma("M182,150Q182,136 196,136L218,136L232,108L258,114L250,146Q250,176 228,176L196,176Q182,176 182,162Z", MECANICA),
    traco([[226, 120], [254, 126]]),
    forma("M188,180L248,180L240,192L196,192Z", ESCURO),
    // escape alto
    ...tubo([[254, 140], [258, 168], [234, 186], [186, 170], [148, 140]], 6, CROMO),
    ...tubo([[154, 138], [98, 112]], 13, CROMO),
    // rabeta longa e placa lateral
    forma("M206,104L88,92Q70,92 64,100L70,110Q110,114 142,140L190,140Z", pintura),
    traco([[126, 120], [172, 124]], detalhe, 5),
    forma("M64,100L56,98Q51,105 58,110L70,110Z", CORAL),
    // banco reto, alto e longo
    forma("M214,98L96,86Q82,86 82,94L88,100L210,108Z", BANCO),
    // tanque + aba lateral
    forma("M196,106Q196,88 214,84L250,82Q264,84 266,98L274,136Q252,144 230,136L204,120Z", pintura),
    traco([[214, 102], [262, 112]], detalhe, 6),
    // roda da frente, garfo longo
    ...roda(...frente, 46, "raiada"),
    ...tubo([frente, [266, 84]], 9, CROMO),
    // para-lama alto, longe do pneu
    forma("M258,128Q286,116 324,122L330,134Q300,136 264,140Z", pintura),
    // guidão largo e alto
    ...tubo([[264, 80], [258, 62], [234, 58]], 5, ESCURO),
    // carenagem do farol
    forma("M268,70L294,76Q304,92 300,112L280,116Q266,96 268,70Z", pintura),
    forma("M284,86L296,88L296,104L284,104Z", BRANCO),
  ];
};

/** Ninja, R3, CBR: carenagem inteira, bico com farol, bolha, rabeta alta */
const motoEsportiva: Desenho = ({ pintura, detalhe }) => {
  const tras: Ponto = [108, 194];
  const frente: Ponto = [300, 194];
  return [
    casca([tras, [150, 140], [270, 120], frente, [240, 214], [150, 214]]),
    ...roda(...tras, 42, 3),
    paralama(...tras, 46, 58, 95, 160, ESCURO),
    ...tubo([tras, [198, 176]], 10, ESCURO),
    // escape curto sob a rabeta
    ...tubo([[192, 194], [140, 172]], 16, CROMO),
    forma("M130,162L146,168L140,184L124,178Z", ESCURO),
    // rabeta alta e pontuda
    forma("M206,120L132,104L70,80Q62,78 64,88L86,112Q120,136 152,150L204,150Z", pintura),
    traco([[96, 106], [170, 132]], detalhe, 5),
    forma("M64,88L56,86Q53,93 59,97L78,100Z", CORAL),
    // banco do piloto e garupa
    forma("M206,112L162,104L144,97L110,89Q100,88 102,95L146,106L202,119Z", BANCO),
    // tanque
    forma("M200,114Q204,90 232,84L268,84Q286,86 290,100L210,118Z", pintura),
    // carenagem: bico pontudo, borda da frente deitada acompanhando a roda
    forma("M192,134Q196,110 224,106L292,98L346,122Q352,130 342,134L312,138Q294,142 290,158L276,188Q268,204 248,204L216,206Q200,206 200,192L204,160Z", pintura),
    forma("M212,190L272,190Q266,204 248,204L216,206Q206,204 208,196Z", ESCURO),
    forma("M232,158L282,142L264,172Z", ESCURO),
    traco([[230, 160], [262, 136], [318, 128]], detalhe, 6),
    // bolha e farol
    forma("M284,102L300,78Q312,74 316,84L338,120Z", VIDRO),
    forma("M310,121L348,122L340,135L314,135Z", BRANCO),
    // roda da frente, garfo, para-lama
    ...roda(...frente, 42, 3),
    ...tubo([frente, [286, 150]], 9, CROMO),
    paralama(...frente, 46, 58, 45, 128, pintura),
    // semiguidão baixo
    ...tubo([[282, 104], [258, 100]], 5, ESCURO),
  ];
};

/** Shadow, Boulevard, Harley: baixa e longa, garfo deitado, motor V2, escapes duplos */
const motoCustom: Desenho = ({ pintura, detalhe }) => {
  const tras: Ponto = [98, 196];
  const frente: Ponto = [316, 196];
  return [
    casca([tras, [140, 160], [270, 150], frente, [260, 220], [140, 220]]),
    ...roda(...tras, 40, "raiada", BRANCO, 0.66),
    paralama(...tras, 44, 60, 12, 172, pintura),
    ...tubo([tras, [178, 188]], 8, ESCURO),
    ...tubo([[262, 106], [246, 168]], 7, ESCURO),
    // motor V2
    forma("M170,178Q170,162 186,162L232,162Q248,162 248,178L246,198L174,198Z", MECANICA),
    forma("M178,164L164,128L188,120L204,160Z", MECANICA),
    forma("M214,160L232,120L256,128L240,164Z", MECANICA),
    traco([[168, 138], [192, 130]]),
    traco([[172, 148], [196, 140]]),
    traco([[232, 132], [252, 138]]),
    traco([[228, 142], [248, 148]]),
    // escapes duplos, longos e baixos
    ...tubo([[236, 204], [72, 214]], 9, CROMO),
    ...tubo([[222, 190], [86, 198]], 9, CROMO),
    // banco baixo com encosto do garupa
    forma("M176,136Q140,142 118,126Q106,118 96,124L104,144L178,152Z", BANCO),
    // tanque gota
    forma("M170,134Q172,110 210,106L250,108Q268,112 262,126L250,136Q214,144 178,144Z", pintura),
    traco([[196, 122], [244, 118]], detalhe, 6),
    // roda da frente, garfo bem deitado, para-lama
    ...roda(...frente, 40, "raiada", BRANCO, 0.66),
    paralama(...frente, 44, 58, 25, 150, pintura),
    ...tubo([frente, [262, 100]], 8, CROMO),
    // guidão alto puxado para trás
    ...tubo([[262, 96], [252, 70], [224, 72]], 5, CROMO),
    // farol redondo cromado
    circulo(282, 112, 17, CROMO),
    { t: "circle", a: { cx: 286, cy: 112, r: 9, fill: BRANCO, "stroke-width": 5 }, so: "arte" },
  ];
};

// ---------------------------------------------------------------------------------------------
// Carros (chão em y = 236; frente para a direita)
// ---------------------------------------------------------------------------------------------

/** roda de carro: pneu navy, aro claro com cinco braços, cubo amarelo */
const rodaCarro = (cx: number, cy: number, r: number) => roda(cx, cy, r, 5, CROMO, 0.66);

/**
 * Carroceria: `cima` é o perfil de cima (comandos SVG a partir do canto de trás, em `traseira`,
 * até descer na frente, em `dianteira`); embaixo, a soleira em `base` com os arcos das rodas.
 */
function carroceria(cima: string, traseira: number, dianteira: number, base: number, rodas: Ponto[], raio: number, cor: string): No {
  const arco = (cx: number) => `L${r1(cx + raio)},${base}A${raio},${raio} 0 0 0 ${r1(cx - raio)},${base}`;
  const d = `M${traseira},${base - 22}${cima}L${dianteira},${base - 16}Q${dianteira},${base} ${dianteira - 14},${base}${arco(rodas[1][0])}${arco(rodas[0][0])}L${traseira + 12},${base}Q${traseira},${base} ${traseira},${base - 22}Z`;
  return forma(d, cor);
}

/**
 * Onix, HB20, Gol, Argo, Mobi: compacto e baixo (bem mais baixo que o SUV), teto que cai para trás
 * e tampa traseira inclinada logo depois da roda; balanço traseiro curto, rodas menores e sem
 * moldura nos arcos — o que separa o hatch do SUV mesmo em 120px.
 */
const carroHatch: Desenho = ({ pintura }) => {
  const rodas: Ponto[] = [[118, 210], [290, 210]];
  return [
    carroceria("L66,164Q66,154 72,150L102,128Q110,123 122,123L204,123Q216,123 226,130L262,154L320,162Q340,166 342,184", 66, 342, 212, rodas, 34, pintura),
    // vidros: o de trás acompanha a tampa inclinada; o da porta da frente desce até o capô
    forma("M88,152L108,134Q113,130 122,130L158,130L158,152Z", VIDRO),
    forma("M170,130L203,130Q213,130 221,135L244,152L170,152Z", VIDRO),
    // porta e maçanetas
    traco([[164, 156], [164, 204]], NAVY, 4),
    traco([[128, 164], [140, 164]], NAVY, 5),
    traco([[196, 164], [208, 164]], NAVY, 5),
    // farol e lanterna
    forma("M314,163L338,169Q342,174 338,179L314,175Z", BRANCO),
    forma("M66,164L80,160L80,180L66,180Z", CORAL),
    // para-choques
    forma("M322,196L344,194Q346,206 336,212L322,212Z", ESCURO),
    forma("M64,196L84,196L84,212L74,212Q64,206 64,196Z", ESCURO),
    // retrovisor
    forma("M230,141L246,139L250,152L234,154Z", pintura),
    ...rodaCarro(...rodas[0], 26),
    ...rodaCarro(...rodas[1], 26),
  ];
};

/**
 * Corolla, Civic, Virtus, Cronos, HB20S: três volumes claros — capô, cabine e porta-malas comprido
 * com a tampa reta à mostra.
 */
const carroSedan: Desenho = ({ pintura }) => {
  const rodas: Ponto[] = [[100, 208], [300, 208]];
  return [
    carroceria("L24,160Q26,150 40,148L94,146L124,124Q132,118 144,118L218,118Q232,118 244,126L282,152L346,160Q366,164 368,182", 22, 368, 210, rodas, 36, pintura),
    // vidros: traseira de trás, porta de trás, porta da frente
    forma("M112,148L128,132Q134,127 142,127L172,127L172,150L110,150Z", VIDRO),
    forma("M184,127L216,127Q228,127 238,133L266,152L184,152Z", VIDRO),
    // tampa do porta-malas: o vinco reto que separa o terceiro volume
    traco([[40, 152], [96, 152]], NAVY, 4),
    traco([[178, 158], [178, 202]], NAVY, 4),
    traco([[112, 158], [116, 186]], NAVY, 4),
    traco([[146, 166], [158, 166]], NAVY, 5),
    traco([[218, 166], [230, 166]], NAVY, 5),
    forma("M338,160L362,166Q368,172 362,178L338,174Z", BRANCO),
    forma("M24,160L40,158L40,176L22,176Z", CORAL),
    forma("M346,194L370,192Q372,204 362,210L346,210Z", ESCURO),
    forma("M20,194L40,194L40,210L30,210Q20,204 20,194Z", ESCURO),
    forma("M252,140L268,138L272,152L256,154Z", pintura),
    ...rodaCarro(...rodas[0], 28),
    ...rodaCarro(...rodas[1], 28),
  ];
};

/** Compass, Creta, HR-V, T-Cross: alto, rodas grandes, molduras pretas nos arcos, rack no teto */
const carroSuv: Desenho = ({ pintura }) => {
  const rodas: Ponto[] = [[108, 202], [292, 202]];
  return [
    ...tubo([[104, 86], [104, 96]], 4, ESCURO),
    ...tubo([[216, 86], [216, 96]], 4, ESCURO),
    ...tubo([[96, 86], [224, 86]], 4, ESCURO),
    carroceria("L42,128Q42,104 60,98L96,94L224,94Q240,94 252,104L284,134L338,144Q358,148 358,168", 40, 358, 206, rodas, 42, pintura),
    // molduras pretas dos arcos e saia
    paralama(...rodas[0], 41, 54, -4, 184, ESCURO),
    paralama(...rodas[1], 41, 54, -4, 184, ESCURO),
    forma("M156,196L242,196L242,206L156,206Z", ESCURO),
    // vidros
    forma("M56,108Q58,102 66,102L106,102L106,134L56,134Z", VIDRO),
    forma("M118,102L172,102L172,136L118,136Z", VIDRO),
    forma("M184,102L222,102Q234,102 242,110L268,136L184,136Z", VIDRO),
    traco([[178, 142], [178, 192]], NAVY, 4),
    traco([[112, 142], [112, 166]], NAVY, 4),
    traco([[148, 152], [162, 152]], NAVY, 5),
    traco([[214, 152], [228, 152]], NAVY, 5),
    forma("M328,146L354,152Q358,158 354,164L328,160Z", BRANCO),
    forma("M42,128L56,128L56,154L40,154Z", CORAL),
    forma("M338,186L360,184Q362,198 354,206L338,206Z", ESCURO),
    forma("M38,186L58,186L58,206L46,206Q38,200 38,186Z", ESCURO),
    forma("M262,122L278,120L282,134L266,136Z", pintura),
    ...rodaCarro(...rodas[0], 32),
    ...rodaCarro(...rodas[1], 32),
  ];
};

/** Strada, Hilux, S10, Toro, Saveiro: cabine + caçamba aberta, alta */
const carroPicape: Desenho = ({ pintura }) => {
  const rodas: Ponto[] = [[100, 202], [298, 202]];
  return [
    carroceria("L24,134L176,134L178,106Q180,92 196,92L236,92Q252,92 262,102L292,132L346,142Q364,146 364,166", 24, 364, 206, rodas, 41, pintura),
    // borda da caçamba e tampa
    traco([[34, 146], [166, 146]], NAVY, 4),
    traco([[38, 158], [38, 186]], NAVY, 4),
    forma("M186,102L236,100Q248,100 254,108L274,134L186,134Z", VIDRO),
    traco([[178, 140], [180, 200]], NAVY, 4),
    traco([[222, 154], [236, 154]], NAVY, 5),
    forma("M336,146L360,152Q364,158 360,164L336,160Z", BRANCO),
    forma("M24,136L38,136L38,160L22,160Z", CORAL),
    forma("M344,188L366,186Q368,200 360,206L344,206Z", ESCURO),
    forma("M20,188L40,188L40,206L30,206Q20,200 20,188Z", ESCURO),
    forma("M262,122L278,120L282,134L266,136Z", pintura),
    ...rodaCarro(...rodas[0], 32),
    ...rodaCarro(...rodas[1], 32),
  ];
};


const DESENHOS: Record<Silhueta, Desenho> = {
  "moto-street": motoStreet,
  "moto-cub": motoCub,
  "moto-scooter": motoScooter,
  "moto-trail": motoTrail,
  "moto-esportiva": motoEsportiva,
  "moto-custom": motoCustom,
  "carro-hatch": carroHatch,
  "carro-sedan": carroSedan,
  "carro-suv": carroSuv,
  "carro-picape": carroPicape,
};

// ---------------------------------------------------------------------------------------------
// Montagem: recorte (fio de tinta + borda branca) e arte
// ---------------------------------------------------------------------------------------------

/** a mesma forma, engordada e pintada de uma cor só: vira a borda de recorte */
function engordar(no: No, cor: string, extra: number): Elemento {
  const largura = Number(no.a["stroke-width"] ?? S);
  const { d, points, cx, cy, r, rx, ry, x, y, width, height } = no.a;
  const geometria = Object.fromEntries(
    Object.entries({ d, points, cx, cy, r, rx, ry, x, y, width, height }).filter(([, v]) => v !== undefined),
  ) as Atributos;
  const linha = no.t === "polyline" || no.t === "line";
  return {
    t: no.t,
    a: { ...geometria, fill: linha ? "none" : cor, stroke: cor, "stroke-width": largura + 2 * extra },
  };
}

function limpar(no: No): Elemento {
  return { t: no.t, a: no.a };
}

/** a árvore completa (um <g> com as três camadas), pronta para virar React ou texto */
export function arteDaSilhueta(silhueta: Silhueta, pintura: Pintura): Elemento {
  const nos = DESENHOS[silhueta](pintura);
  const contorno = nos.filter((n) => n.so !== "arte");
  return {
    t: "g",
    a: { "stroke-linejoin": "round", "stroke-linecap": "round" },
    filhos: [
      { t: "g", a: {}, filhos: contorno.map((n) => engordar(n, NAVY, B + F)) },
      { t: "g", a: {}, filhos: contorno.map((n) => engordar(n, BRANCO, B)) },
      {
        t: "g",
        a: { stroke: NAVY, "stroke-width": S },
        filhos: nos.filter((n) => n.so !== "recorte").map(limpar),
      },
    ],
  };
}

const escapar = (v: string | number) =>
  String(v).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

export function paraTexto(el: Elemento): string {
  const atributos = Object.entries(el.a)
    .map(([k, v]) => ` ${k}="${escapar(v)}"`)
    .join("");
  if (!el.filhos?.length) return `<${el.t}${atributos}/>`;
  return `<${el.t}${atributos}>${el.filhos.map(paraTexto).join("")}</${el.t}>`;
}

/** o SVG inteiro como texto (com xmlns e tamanho natural), para o next/og */
export function svgTexto(silhueta: Silhueta, pintura: Pintura): string {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${LARGURA} ${ALTURA}" width="${LARGURA}" height="${ALTURA}">${paraTexto(arteDaSilhueta(silhueta, pintura))}</svg>`;
}
