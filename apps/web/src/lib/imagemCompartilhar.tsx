/**
 * Imagens da prévia ao compartilhar um link do site (WhatsApp, Facebook, X), 1200×630, geradas
 * com `ImageResponse` (next/og) no visual do site: papel amarelo, tinta navy, Anton gigante,
 * contornos e figurinhas giradas, com as barras do "R" infladas (azuis) na composição.
 * Veículo sem foto ganha a ilustração-figurinha na cor dele (a mesma arte do site, em SVG).
 * Só no servidor: lê as fontes e a logo do disco (incluídas no build por `outputFileTracingIncludes`).
 */
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { ImageResponse } from "next/og";
import { anoVeiculo, fundoDaFigurinha, precoVeiculo } from "@/components/site/anuncio";
import { silhuetaEscolhida, svgDaIlustracao } from "@/components/site/ilustracao";
import { numero } from "@/lib/formato";
import type { VeiculoPublico } from "@/lib/tipos";
import { API_URL } from "@/lib/vitrine";

export const TAMANHO = { width: 1200, height: 630 };

const TINTA = "#0A0940";
const AMARELO = "#ECD02F";
const CREME = "#FFF6CF";
const MENTA = "#5BD6A0";
const CORAL = "#FF6B4A";
const CONTORNO = `5px solid ${TINTA}`;

let recursos: Promise<{ anton: Buffer; b612: Buffer; logo: string }> | null = null;

function carregarRecursos() {
  // Satori não lê woff2: as fontes do site vêm nos arquivos .woff dos mesmos pacotes.
  // Caminhos literais, para o build saber exatamente quais arquivos levar.
  recursos ??= Promise.all([
    readFile(join(process.cwd(), "node_modules/@fontsource/anton/files/anton-latin-400-normal.woff")),
    readFile(join(process.cwd(), "node_modules/@fontsource/b612/files/b612-latin-700-normal.woff")),
    readFile(join(process.cwd(), "public/logo.png")),
  ]).then(([anton, b612, logo]) => ({
    anton,
    b612,
    logo: `data:image/png;base64,${logo.toString("base64")}`,
  }));
  return recursos;
}

const dataSvg = (svg: string) => `data:image/svg+xml;base64,${Buffer.from(svg).toString("base64")}`;

const AZUL = "#1610C4";

/**
 * As barras de velocidade do "R", grandes e infladas (as mesmas do site): cápsulas azuis com
 * contorno de tinta e um contorno branco fino e contínuo por dentro. Saem do mesmo ponto e terminam
 * escalonadas; `espelhar` faz saírem da direita (a ponta redonda fica à esquerda).
 */
function barrasInfladas(espelhar = false): string {
  const barras = [
    [0, 600],
    [92, 430],
    [184, 270],
  ]
    .map(([y, w]) => {
      const x = espelhar ? 600 - w : 0;
      return (
        `<rect x="${x}" y="${y}" width="${w}" height="72" rx="36" fill="${AZUL}" stroke="${TINTA}" stroke-width="6"/>` +
        `<rect x="${x + 12}" y="${y + 12}" width="${w - 24}" height="48" rx="24" fill="none" stroke="#fff" stroke-width="3"/>`
      );
    })
    .join("");
  return dataSvg(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="-4 -4 608 264">${barras}</svg>`);
}

/**
 * Uma barra inflada de `largura`×`altura` que vem da borda esquerda (o lado esquerdo fica fora do
 * quadro) e termina redonda: é o fundo de uma linha do título, que fica inteira dentro dela.
 */
function barraDeTitulo(largura: number, altura: number): string {
  const r = altura / 2;
  const c = 14;
  return dataSvg(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${largura} ${altura}">` +
      `<rect x="-${altura}" y="3" width="${largura + altura - 3}" height="${altura - 6}" rx="${r - 3}" fill="${AZUL}" stroke="${TINTA}" stroke-width="6"/>` +
      `<rect x="-${altura}" y="${c}" width="${largura + altura - c}" height="${altura - 2 * c}" rx="${r - c}" fill="none" stroke="#fff" stroke-width="4"/>` +
      `</svg>`,
  );
}

/** Pílula contornada (etiqueta) em B612 maiúsculo. */
function Pilula({ children, fundo = "#fff", tamanho = 22 }: { children: React.ReactNode; fundo?: string; tamanho?: number }) {
  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        padding: `${tamanho * 0.45}px ${tamanho * 0.9}px`,
        border: `4px solid ${TINTA}`,
        borderRadius: 999,
        background: fundo,
        color: TINTA,
        fontFamily: "B612",
        fontSize: tamanho,
        letterSpacing: 1.5,
        textTransform: "uppercase",
      }}
    >
      {children}
    </div>
  );
}

/** A logo como figurinha redonda: borda branca de recorte e fio de tinta por fora. */
function SeloLogo({ logo, tamanho, giro = 8 }: { logo: string; tamanho: number; giro?: number }) {
  return (
    <div
      style={{
        display: "flex",
        width: tamanho,
        height: tamanho,
        padding: tamanho * 0.045,
        borderRadius: 999,
        background: "#fff",
        border: CONTORNO,
        transform: `rotate(${giro}deg)`,
      }}
    >
      {/* eslint-disable-next-line @next/next/no-img-element -- desenho do ImageResponse, não é página */}
      <img src={logo} width={tamanho * 0.91 - 10} height={tamanho * 0.91 - 10} alt="" style={{ borderRadius: 999 }} />
    </div>
  );
}

/** Ilustração-figurinha sobre um cartão colorido contornado, girado. */
function Adesivo({
  svg,
  fundo,
  largura,
  altura,
  giro,
  style,
}: {
  svg: string;
  fundo: string;
  largura: number;
  altura: number;
  giro: number;
  style?: React.CSSProperties;
}) {
  const arte = largura * 0.9;
  return (
    <div
      style={{
        position: "absolute",
        display: "flex",
        alignItems: "flex-end",
        justifyContent: "center",
        width: largura,
        height: altura,
        paddingBottom: altura * 0.08,
        border: CONTORNO,
        borderRadius: 40,
        background: fundo,
        transform: `rotate(${giro}deg)`,
        ...style,
      }}
    >
      {/* eslint-disable-next-line @next/next/no-img-element -- desenho do ImageResponse, não é página */}
      <img src={dataSvg(svg)} width={arte} height={(arte * 260) / 400} alt="" />
    </div>
  );
}

async function desenhar(conteudo: React.ReactElement, cache: string): Promise<Response> {
  const { anton, b612 } = await carregarRecursos();
  return new ImageResponse(conteudo, {
    ...TAMANHO,
    fonts: [
      { name: "Anton", data: anton, weight: 400, style: "normal" },
      { name: "B612", data: b612, weight: 700, style: "normal" },
    ],
    headers: { "cache-control": cache },
  });
}

/** Faixa de tinta no pé, como a marquee do site: frases que o site já diz, separadas pelas barras. */
function Faixa({ frases }: { frases: string[] }) {
  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        bottom: 0,
        height: 92,
        display: "flex",
        alignItems: "center",
        gap: 28,
        padding: "0 56px",
        background: TINTA,
        color: "#fff",
        fontFamily: "Anton",
        fontSize: 44,
        textTransform: "uppercase",
      }}
    >
      {frases.map((frase, i) => (
        <div key={frase} style={{ display: "flex", alignItems: "center", gap: 28 }}>
          {i > 0 && (
            <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 5 }}>
              {[40, 30, 20].map((w) => (
                <div key={w} style={{ width: w, height: 7, borderRadius: 9, background: AMARELO }} />
              ))}
            </div>
          )}
          <span>{frase}</span>
        </div>
      ))}
    </div>
  );
}

/**
 * Página inicial, como a primeira dobra do site: "RC MOTOS." escrito sobre a barra azul que vem da
 * borda, as duas barras mais curtas do "R" embaixo dela, "Seminovos." numa etiqueta branca, a logo
 * e duas figurinhas. Nenhum contorno passa por cima de letra (legível em miniatura de 300px).
 */
export async function imagemInicio(cidade: string | null): Promise<Response> {
  const { logo } = await carregarRecursos();
  const onde = cidade ? `${cidade}, Piauí` : "Piauí";
  const moto = svgDaIlustracao({ tipo: "moto", marca: "Honda", modelo: "CG 160", cor: "Vermelha" });
  const carro = svgDaIlustracao({ tipo: "carro", marca: "Jeep", modelo: "Renegade", cor: "Azul" });
  const rastro = (largura: number) => (
    // eslint-disable-next-line @next/next/no-img-element -- desenho do ImageResponse, não é página
    <img src={barraDeTitulo(largura, 50)} width={largura} height={50} alt="" />
  );
  return desenhar(
    <div style={{ position: "relative", width: "100%", height: "100%", display: "flex", background: AMARELO, color: TINTA }}>
      <div style={{ position: "absolute", left: 60, top: 44, display: "flex" }}>
        <Pilula>Motos e carros · {onde}</Pilula>
      </div>

      {/* linha 1: o nome na barra azul */}
      {/* eslint-disable-next-line @next/next/no-img-element -- desenho do ImageResponse, não é página */}
      <img src={barraDeTitulo(690, 200)} width={690} height={200} alt="" style={{ position: "absolute", left: 0, top: 122 }} />
      <div
        style={{
          position: "absolute",
          left: 60,
          top: 158,
          display: "flex",
          fontFamily: "Anton",
          fontSize: 150,
          lineHeight: 0.86,
          color: "#fff",
          textTransform: "uppercase",
        }}
      >
        RC Motos.
      </div>

      {/* linha 2: as barras mais curtas do "R" e a etiqueta */}
      <div style={{ position: "absolute", left: 0, top: 344, display: "flex", flexDirection: "column", gap: 12 }}>
        {rastro(176)}
        {rastro(120)}
      </div>
      <div
        style={{
          position: "absolute",
          left: 196,
          top: 340,
          display: "flex",
          padding: "12px 22px 6px",
          border: `5px solid ${TINTA}`,
          borderRadius: 20,
          background: "#fff",
          fontFamily: "Anton",
          fontSize: 104,
          lineHeight: 0.9,
          textTransform: "uppercase",
          transform: "rotate(-3deg)",
        }}
      >
        Seminovos.
      </div>

      <Adesivo svg={carro} fundo={CORAL} largura={290} altura={206} giro={6} style={{ left: 880, top: 250 }} />
      <Adesivo svg={moto} fundo={MENTA} largura={260} altura={196} giro={-7} style={{ left: 760, top: 132 }} />
      <div style={{ position: "absolute", left: 960, top: 24, display: "flex" }}>
        <SeloLogo logo={logo} tamanho={180} />
      </div>

      <Faixa frases={["Faça sua proposta", onde]} />
    </div>,
    "public, max-age=3600",
  );
}

/** Imagem da API como data URI (o satori não busca caminho relativo); sem caminho ou se falhar, null. */
async function imagemComoData(caminho: string | null | undefined): Promise<string | null> {
  if (!caminho) return null;
  try {
    const resposta = await fetch(`${API_URL}${caminho}`, { cache: "no-store", signal: AbortSignal.timeout(4000) });
    const tipo = resposta.headers.get("content-type") ?? "";
    if (!resposta.ok || !/^image\/(jpeg|png)$/.test(tipo)) return null;
    return `data:${tipo};base64,${Buffer.from(await resposta.arrayBuffer()).toString("base64")}`;
  } catch {
    return null;
  }
}

/** Veículo: a figurinha (foto ou ilustração na cor dele), o nome em Anton, a ficha e o selo do preço ou "Quer saber mais?". */
export async function imagemVeiculo(
  veiculo: VeiculoPublico,
  { cidade, ilustrativo }: { cidade: string | null; ilustrativo: boolean },
): Promise<Response> {
  const [{ logo }, foto, desenhoProprio] = await Promise.all([
    carregarRecursos(),
    imagemComoData(veiculo.fotos[0]?.url),
    // o desenho do próprio veículo só entra sem foto (a foto passa na frente)
    veiculo.fotos[0] ? null : imagemComoData(veiculo.ilustracao_url),
  ]);
  const ficha = [anoVeiculo(veiculo), veiculo.km !== null ? `${numero(veiculo.km)} km` : null, veiculo.cor]
    .filter(Boolean)
    .join(" · ");
  const letras = veiculo.modelo.length;
  // Até 10 letras cabe numa linha só (entrelinha justa). Daí em diante o nome pode quebrar: entrelinha
  // 1.25, porque no next/og o agudo da Anton sobe mais que no navegador (com 1.1 o "Á" ainda tocava a
  // letra de cima), e corpo menor para o bloco continuar acima das barras do selo (~165px de nome).
  const tamanhoModelo = letras <= 7 ? 132 : letras <= 10 ? 112 : letras <= 16 ? 74 : letras <= 24 ? 56 : 44;
  const entrelinhaModelo = letras <= 10 ? 0.92 : 1.25;
  // o fundo da figurinha é o mesmo do site, salvo quando seria o amarelo da própria imagem
  const fundo = [0, 1, 2]
    .map((passo) => fundoDaFigurinha(veiculo.id + passo, veiculo.cor))
    .find((cor) => cor !== AMARELO) ?? CREME;
  // sem foto: o desenho enviado, a silhueta escolhida (ou pelo modelo) ou, com "sem ilustração",
  // só o aviso grande
  const silhueta = silhuetaEscolhida(veiculo);
  const arte = silhueta ? svgDaIlustracao({ ...veiculo, silhueta }) : null;
  // quadro da figurinha (dentro do cartão branco): 560×420
  const quadro = { largura: 556, altura: 418 };
  return desenhar(
    <div style={{ position: "relative", width: "100%", height: "100%", display: "flex", background: AMARELO, color: TINTA }}>
      {/* cartão-figurinha girado com a foto ou a ilustração */}
      <div
        style={{
          position: "absolute",
          left: 56,
          top: 70,
          display: "flex",
          padding: 14,
          border: CONTORNO,
          borderRadius: 44,
          background: "#fff",
          transform: "rotate(-3deg)",
        }}
      >
        <div
          style={{
            position: "relative",
            display: "flex",
            alignItems: "flex-end",
            justifyContent: "center",
            width: quadro.largura,
            height: quadro.altura,
            paddingBottom: foto ? 0 : 52,
            overflow: "hidden",
            border: `4px solid ${TINTA}`,
            borderRadius: 30,
            background: foto ? CREME : fundo,
          }}
        >
          {foto ? (
            // eslint-disable-next-line @next/next/no-img-element -- desenho do ImageResponse, não é página
            <img src={foto} width={quadro.largura} height={quadro.altura} alt="" style={{ objectFit: "cover" }} />
          ) : desenhoProprio || arte ? (
            // eslint-disable-next-line @next/next/no-img-element -- desenho do ImageResponse, não é página
            <img
              src={desenhoProprio ?? dataSvg(arte!)}
              width={500}
              height={desenhoProprio ? 360 : 325}
              alt=""
              style={desenhoProprio ? { objectFit: "contain" } : undefined}
            />
          ) : (
            <div
              style={{
                display: "flex",
                alignSelf: "center",
                fontFamily: "Anton",
                fontSize: 72,
                lineHeight: 1,
                textTransform: "uppercase",
                color: fundo === "#1610C4" ? "#fff" : TINTA,
              }}
            >
              Fotos em breve
            </div>
          )}
          {!foto && (desenhoProprio || arte) && (
            <div style={{ position: "absolute", left: 16, bottom: 14, display: "flex" }}>
              <Pilula tamanho={17}>Ilustração · fotos em breve</Pilula>
            </div>
          )}
        </div>
      </div>

      {/* cabeçalho: selo + marca + cidade */}
      <div style={{ position: "absolute", right: 56, top: 40, display: "flex", alignItems: "center", gap: 16 }}>
        <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end" }}>
          <div style={{ display: "flex", fontFamily: "Anton", fontSize: 44, lineHeight: 1 }}>RC MOTOS</div>
          <div
            style={{
              display: "flex",
              marginTop: 6,
              fontFamily: "B612",
              fontSize: 18,
              letterSpacing: 1.5,
              textTransform: "uppercase",
            }}
          >
            {cidade ? `Seminovos · ${cidade}, PI` : "Motos e carros seminovos"}
          </div>
        </div>
        <SeloLogo logo={logo} tamanho={92} giro={0} />
      </div>

      {/* nome e ficha */}
      <div style={{ position: "absolute", left: 668, right: 48, top: 160, display: "flex", flexDirection: "column" }}>
        <div style={{ display: "flex", fontFamily: "B612", fontSize: 28, letterSpacing: 3, textTransform: "uppercase" }}>
          {veiculo.marca}
        </div>
        <div
          style={{
            display: "flex",
            marginTop: 6,
            fontFamily: "Anton",
            fontSize: tamanhoModelo,
            lineHeight: entrelinhaModelo,
            textTransform: "uppercase",
          }}
        >
          {veiculo.modelo}
        </div>
        {ficha && <div style={{ display: "flex", marginTop: 18, fontFamily: "B612", fontSize: 26 }}>{ficha}</div>}
      </div>

      {/* selo do preço (se a loja mostra) ou "Quer saber mais?", sobre as barras infladas */}
      {/* eslint-disable-next-line @next/next/no-img-element -- desenho do ImageResponse, não é página */}
      <img src={barrasInfladas(true)} width={540} height={233} alt="" style={{ position: "absolute", left: 700, top: 420 }} />
      <div
        style={{
          position: "absolute",
          left: 664,
          bottom: 50,
          display: "flex",
          alignItems: "baseline",
          gap: 10,
          padding: "4px 30px 6px",
          border: CONTORNO,
          borderRadius: 999,
          background: "#fff",
          fontFamily: "Anton",
          transform: "rotate(-3deg)",
        }}
      >
        {veiculo.preco ? (
          <>
            <span style={{ fontSize: 40 }}>R$</span>
            <span style={{ fontSize: 92, lineHeight: 1.05 }}>{precoVeiculo(veiculo.preco)}</span>
          </>
        ) : (
          <span style={{ fontSize: 64, lineHeight: 1.1 }}>Quer saber mais?</span>
        )}
      </div>

      {ilustrativo && (
        <div
          style={{
            position: "absolute",
            left: 70,
            bottom: 26,
            display: "flex",
            fontFamily: "B612",
            fontSize: 17,
            letterSpacing: 1.5,
            textTransform: "uppercase",
          }}
        >
          Demonstração · dados ilustrativos
        </div>
      )}
    </div>,
    // o endereço da imagem leva a data da última mudança (?v=): mudou o anúncio, muda o endereço
    "public, max-age=86400",
  );
}
