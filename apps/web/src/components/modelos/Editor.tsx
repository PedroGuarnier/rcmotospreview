"use client";

/**
 * Editor de um modelo de documento (o texto do advogado): nome, texto, botões de campo que
 * inserem {campo} no cursor, negrito, ajustes sugeridos pela análise da API (campo desconhecido,
 * campo importante que falta, lacunas com cara de "[NOME]" / "<<CPF>>" / "XXX" / "____", negrito
 * sem fechar) e prévia ao vivo, com uma venda de verdade ou o exemplo ilustrativo.
 *
 * As mudanças no texto feitas pelos botões passam por document.execCommand("insertText"), que
 * mantém o "desfazer" (Ctrl+Z) do navegador; sem ele, cai no setRangeText.
 *
 * As sugestões de campo nunca são aplicadas sem conferência: cada lacuna mostra as palavras em
 * volta e como fica preenchida, e só as marcadas são trocadas. Sair com o texto alterado (menu,
 * "voltar" do celular, fechar a aba) pede confirmação, e o rascunho fica guardado nesta aba do
 * navegador (sessionStorage) para recuperar na biblioteca.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { DocumentoImpresso } from "@/components/impressao/DocumentoImpresso";
import { Aviso, Botao, CLASSE_AREA, CLASSE_CAMPO, Campo, Chip, Etiqueta, Resumo, useAcao } from "@/components/ui";
import { api, buscar } from "@/lib/api";
import { data } from "@/lib/formato";
import { semFonte } from "@/lib/modeloTexto";
import type {
  AnaliseModelo,
  LacunaModelo,
  ModeloDoc,
  OrigemModelo,
  PreviaModelo,
  TipoModelos,
  VendaParaPrevia,
} from "@/lib/tipos";

export type ValoresLoja = Record<"loja" | "cnpj" | "endereco_loja" | "cidade_loja", string | null>;

/** O que abre o editor: modelo existente, novo (escrito/colado/do provisório) ou importado. */
export interface Rascunho {
  /** modelo existente (editar); sem id = novo */
  id?: number;
  nome: string;
  texto: string;
  origem: OrigemModelo;
  arquivo_nome?: string | null;
  /** o que a importação avisou (o que mudou ou ficou de fora) */
  avisos?: string[];
  /** editar o modelo em uso: o que se emitir daqui em diante sai com o texto novo */
  padrao?: boolean;
}

/** Rascunho guardado nesta aba do navegador (recuperar na biblioteca depois de sair sem querer). */
export interface RascunhoGuardado {
  tipo: TipoModelos["tipo"];
  base: Rascunho;
  nome: string;
  texto: string;
  em: string;
}

const CHAVE_RASCUNHO = "rcmotos:modelo-rascunho";

export function lerRascunhoGuardado(): RascunhoGuardado | null {
  try {
    const bruto = window.sessionStorage.getItem(CHAVE_RASCUNHO);
    return bruto ? (JSON.parse(bruto) as RascunhoGuardado) : null;
  } catch {
    return null;
  }
}

export function apagarRascunhoGuardado(): void {
  try {
    window.sessionStorage.removeItem(CHAVE_RASCUNHO);
  } catch {
    // sem armazenamento (aba anônima, bloqueado): nada a apagar
  }
}

function guardarRascunho(r: RascunhoGuardado): void {
  try {
    window.sessionStorage.setItem(CHAVE_RASCUNHO, JSON.stringify(r));
  } catch {
    // sem armazenamento ou cheio: o editor continua funcionando, só não há recuperação
  }
}

const SAIR_SEM_SALVAR = "Sair sem salvar? O que foi escrito aqui se perde.";

/** Tela de computador (lg: 1024 px)? O rodapé do editor usa botões grandes só nela. */
function useTelaGrande(): boolean {
  const [grande, setGrande] = useState(true);
  useEffect(() => {
    const consulta = window.matchMedia("(min-width: 1024px)");
    const ler = () => setGrande(consulta.matches);
    ler();
    consulta.addEventListener("change", ler);
    return () => consulta.removeEventListener("change", ler);
  }, []);
  return grande;
}

const SEM_ANALISE: AnaliseModelo = { desconhecidas: [], ausentes: [], lacunas: [], negrito_sem_fechar: [], usadas: [] };

/** Troca o trecho [inicio, fim) do campo de texto por `novo`, mantendo o desfazer do navegador. */
function trocarNoCampo(campo: HTMLTextAreaElement, inicio: number, fim: number, novo: string) {
  campo.focus();
  campo.setSelectionRange(inicio, fim);
  let foi = false;
  try {
    foi = document.execCommand("insertText", false, novo);
  } catch {
    foi = false;
  }
  if (!foi) {
    campo.setRangeText(novo, inicio, fim, "end");
    campo.dispatchEvent(new Event("input", { bubbles: true }));
  }
}

/** Onde está cada lacuna da análise no texto todo (-1: o texto mudou e ela não está mais lá).
 * A API diz a coluna; se o texto mudou desde a análise, procura o trecho na mesma linha, depois
 * da lacuna anterior (para "___" repetido na linha cair no lugar certo). */
function posicoes(texto: string, lacunas: LacunaModelo[]): number[] {
  const linhas = texto.split("\n");
  const inicioDaLinha: number[] = [];
  linhas.reduce((soma, l, i) => ((inicioDaLinha[i] = soma), soma + l.length + 1), 0);
  const cursor = new Map<number, number>();
  return lacunas.map(({ linha, trecho, coluna }) => {
    const conteudo = linhas[linha - 1];
    if (conteudo === undefined) return -1;
    const dentro =
      conteudo.slice(coluna, coluna + trecho.length) === trecho
        ? coluna
        : conteudo.indexOf(trecho, cursor.get(linha) ?? 0);
    if (dentro < 0) return -1;
    cursor.set(linha, dentro + trecho.length);
    return inicioDaLinha[linha - 1] + dentro;
  });
}

/** Identifica a lacuna entre uma análise e outra (o índice muda quando o texto muda). */
function chaveLacuna(l: LacunaModelo): string {
  return `${l.linha}:${l.coluna}:${l.trecho}:${l.campo ?? ""}`;
}

/** Início e fim da linha `linha` (1, 2, 3…) no texto todo. */
function limitesDaLinha(texto: string, linha: number): [number, number] {
  const linhas = texto.split("\n");
  const inicio = linhas.slice(0, linha - 1).reduce((soma, l) => soma + l.length + 1, 0);
  return [inicio, inicio + (linhas[linha - 1]?.length ?? 0)];
}

/** Rola o campo de texto até a seleção (o navegador não faz isso sozinho no setSelectionRange). */
function mostrarSelecao(campo: HTMLTextAreaElement, inicio: number, fim: number) {
  campo.focus();
  campo.setSelectionRange(inicio, fim);
  const antes = campo.value.slice(0, inicio).split("\n").length - 1;
  const total = campo.value.split("\n").length;
  campo.scrollTop = Math.max(0, (campo.scrollHeight * antes) / Math.max(total, 1) - campo.clientHeight / 3);
  // no meio da tela: embaixo fica o rodapé fixo dos botões (no celular, quase um terço da tela)
  campo.scrollIntoView({ block: "center", behavior: "smooth" });
}

function PilulaCampo({
  nome,
  descricao,
  aoInserir,
  tom = "normal",
}: {
  nome: string;
  descricao?: string;
  aoInserir: (campo: string) => void;
  tom?: "normal" | "falta";
}) {
  return (
    <button
      type="button"
      title={descricao ? `Inserir no cursor: ${descricao}` : "Inserir no cursor"}
      // não tira o foco do texto (o cursor fica onde estava); no toque, o clique faz o resto
      onMouseDown={(e) => e.preventDefault()}
      onClick={() => aoInserir(nome)}
      className={`min-h-11 rounded-full border-[1.5px] px-3 text-xs font-medium transition-colors lg:min-h-9 ${
        tom === "falta"
          ? "border-laranja/50 bg-white text-laranja hover:border-laranja"
          : "border-borda bg-white text-azul hover:border-azul"
      }`}
    >
      {`{${nome}}`}
    </button>
  );
}

/** Botões de campo: os importantes do tipo à vista; todos, com a descrição, num "abrir". */
function Campos({ tipo, aoInserir }: { tipo: TipoModelos; aoInserir: (campo: string) => void }) {
  const todos = Object.entries(tipo.variaveis);
  return (
    <div className="space-y-2">
      <p className="text-sm font-semibold">
        Inserir campo <span className="font-medium text-suave">(entra onde está o cursor)</span>
      </p>
      <div className="flex flex-wrap gap-1.5">
        {tipo.importantes.map((nome) => (
          <PilulaCampo key={nome} nome={nome} descricao={tipo.variaveis[nome]} aoInserir={aoInserir} />
        ))}
      </div>
      <details className="group">
        <Resumo>Todos os campos ({todos.length})</Resumo>
        <ul className="lista-pontilhada mt-1 max-h-72 overflow-y-auto pr-1">
          {todos.map(([nome, descricao]) => (
            <li key={nome} className="flex items-center gap-3 py-1.5">
              <PilulaCampo nome={nome} descricao={descricao} aoInserir={aoInserir} />
              <span className="min-w-0 text-xs text-suave">{semFonte(descricao)}</span>
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

/** Ajustes sugeridos: o que a análise da API achou no texto, com o atalho para resolver. */
function Ajustes({
  analise,
  tipo,
  valores,
  ilustrativo,
  aoTrocarLacuna,
  aoTrocarMarcadas,
  aoMostrarLinha,
  aoMostrarTrecho,
  aoInserir,
  atualizando,
}: {
  analise: AnaliseModelo;
  tipo: TipoModelos;
  /** os valores da prévia (venda escolhida ou exemplo): "como fica preenchido" */
  valores: Record<string, string | null>;
  ilustrativo: boolean;
  aoTrocarLacuna: (indice: number) => void;
  aoTrocarMarcadas: (indices: number[]) => void;
  aoMostrarLinha: (linha: number) => void;
  aoMostrarTrecho: (indice: number) => void;
  aoInserir: (campo: string) => void;
  atualizando: boolean;
}) {
  const { desconhecidas, ausentes, lacunas, negrito_sem_fechar } = analise;
  const comSugestao = lacunas.filter((l) => l.campo);
  // as marcadas, pela chave (o índice muda a cada análise); nenhuma vem marcada: quem confere marca
  const [marcadas, setMarcadas] = useState<Set<string>>(new Set());
  const indicesMarcados = lacunas.flatMap((l, i) => (l.campo && marcadas.has(chaveLacuna(l)) ? [i] : []));
  const todasMarcadas = comSugestao.length > 0 && indicesMarcados.length === comSugestao.length;
  function marcar(l: LacunaModelo, sim: boolean) {
    setMarcadas((atual) => {
      const novo = new Set(atual);
      if (sim) novo.add(chaveLacuna(l));
      else novo.delete(chaveLacuna(l));
      return novo;
    });
  }
  const nada = !desconhecidas.length && !ausentes.length && !lacunas.length && !negrito_sem_fechar.length;
  const ACAO = "min-h-11 rounded-full px-3 text-xs font-semibold text-azul hover:bg-azul/10 lg:min-h-8";

  return (
    <section aria-label="Ajustes sugeridos" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-base font-semibold">Ajustes sugeridos</h3>
        {atualizando && <span className="text-xs text-suave">conferindo…</span>}
      </div>
      {nada && (
        <p className="rounded-bloco bg-verde/10 px-4 py-3 text-sm text-verde">
          Tudo certo: os campos importantes estão no texto e não há lacunas para preencher.
        </p>
      )}

      {desconhecidas.length > 0 && (
        <div className="rounded-bloco bg-vermelho/10 px-4 py-3 text-sm text-vermelho" role="alert">
          <p>
            <b className="font-semibold">Campo que o sistema não conhece:</b>{" "}
            {desconhecidas.map((d) => `{${d}}`).join(", ")}. Troque por um campo da lista (ou tire as chaves) para
            poder salvar.
          </p>
        </div>
      )}

      {negrito_sem_fechar.length > 0 && (
        <div className="rounded-bloco bg-laranja/10 px-4 py-3 text-sm text-laranja">
          <p>
            <b className="font-semibold">Negrito sem fechar</b> (** sem par): o trecho sai sem negrito e com os
            asteriscos.
          </p>
          <div className="mt-1 flex flex-wrap gap-1">
            {negrito_sem_fechar.map((linha) => (
              <button key={linha} type="button" className={ACAO} onClick={() => aoMostrarLinha(linha)}>
                Ver a linha {linha}
              </button>
            ))}
          </div>
        </div>
      )}

      {ausentes.length > 0 && (
        <div className="rounded-bloco bg-gelo px-4 py-3 text-sm">
          <p>
            <b className="font-semibold">Campos importantes que o texto não usa.</b>{" "}
            <span className="text-suave">
              Se o advogado escreveu o dado à mão (ou deixou lacuna), dá para trocar pelo campo. Toque para inserir no
              cursor:
            </span>
          </p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {ausentes.map((nome) => (
              <PilulaCampo
                key={nome}
                nome={nome}
                descricao={tipo.variaveis[nome]}
                aoInserir={aoInserir}
                tom="falta"
              />
            ))}
          </div>
        </div>
      )}

      {lacunas.length > 0 && (
        <div className="rounded-bloco bg-amarelo/25 px-4 py-3 text-sm">
          <p>
            <b className="font-semibold">
              {lacunas.length === 1 ? "1 trecho com cara de lacuna" : `${lacunas.length} trechos com cara de lacuna`}
            </b>{" "}
            <span className="text-suave">
              (para preencher). Confira cada sugestão no contexto e marque as certas: o campo é preenchido sozinho com o
              dado da venda. O que ficar sai como está, para preencher à mão.
            </span>
          </p>
          <ul className="lista-pontilhada mt-2">
            {lacunas.map((l, i) => {
              const valor = l.campo ? valores[l.campo] : null;
              const marcada = l.campo !== null && marcadas.has(chaveLacuna(l));
              return (
                <li key={`${chaveLacuna(l)}-${i}`} className="flex items-start gap-3 py-2.5">
                  {l.campo ? (
                    <input
                      type="checkbox"
                      aria-label={`Trocar “${l.trecho}” por {${l.campo}}`}
                      className="mt-1 size-5 shrink-0 accent-azul"
                      checked={marcada}
                      onChange={(e) => marcar(l, e.target.checked)}
                    />
                  ) : (
                    <span aria-hidden className="size-5 shrink-0" />
                  )}
                  <div className="min-w-0 flex-1 space-y-1">
                    <p className="break-words leading-relaxed [overflow-wrap:anywhere]">
                      <span className="text-suave">{l.antes}</span>
                      <mark className="rounded bg-white px-1 py-0.5 font-semibold text-tinta">{l.trecho}</mark>
                      <span className="text-suave">{l.depois}</span>
                    </p>
                    {l.campo ? (
                      <p className="text-xs">
                        <span className="text-suave">vira </span>
                        <code className="font-semibold text-azul">{`{${l.campo}}`}</code>
                        <span className="text-suave">
                          {" "}
                          ({semFonte(tipo.variaveis[l.campo] ?? l.campo)}) → {ilustrativo ? "ex.: " : ""}
                        </span>
                        <b className="font-semibold">{valor || "[preencher à mão]"}</b>
                      </p>
                    ) : (
                      <p className="text-xs text-suave">Sem sugestão: fica para preencher à mão, ou escolha o campo.</p>
                    )}
                    <span className="flex flex-wrap gap-1">
                      <button type="button" className={`${ACAO} -ml-3`} onClick={() => aoMostrarTrecho(i)}>
                        Ver no texto
                      </button>
                      {l.campo && (
                        <button type="button" className={ACAO} onClick={() => aoTrocarLacuna(i)}>
                          Trocar só esta
                        </button>
                      )}
                    </span>
                  </div>
                </li>
              );
            })}
          </ul>
          {comSugestao.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button
                type="button"
                className={`${ACAO} -ml-3`}
                onClick={() => setMarcadas(todasMarcadas ? new Set() : new Set(comSugestao.map(chaveLacuna)))}
              >
                {todasMarcadas ? "Desmarcar todas" : `Marcar as ${comSugestao.length} sugestões`}
              </button>
              <Botao
                pequeno
                tom="secundario"
                disabled={!indicesMarcados.length}
                onClick={() => {
                  aoTrocarMarcadas(indicesMarcados);
                  setMarcadas(new Set());
                }}
              >
                {indicesMarcados.length === 1 ? "Trocar a marcada" : `Trocar as marcadas (${indicesMarcados.length})`}
              </Botao>
            </div>
          )}
          <p className="mt-2 text-xs text-suave">
            Sem sugestão? Toque em “Ver no texto” (o trecho fica selecionado) e escolha o campo em “Inserir campo”.
          </p>
        </div>
      )}
    </section>
  );
}

/** Prévia: o texto preenchido com uma venda escolhida ou com o exemplo ilustrativo. */
function Previa({
  tipo,
  texto,
  loja,
  vendaId,
  aoEscolherVenda,
  previa,
  erro,
}: {
  tipo: TipoModelos;
  texto: string;
  loja: ValoresLoja;
  vendaId: number | null;
  aoEscolherVenda: (id: number | null) => void;
  previa: PreviaModelo | undefined;
  erro: string;
}) {
  const { data: vendas } = useSWR<VendaParaPrevia[]>(
    `/configuracoes/modelos/vendas-para-previa?tipo=${tipo.tipo}`,
    buscar,
    { revalidateOnFocus: false },
  );
  const ilustrativo = previa?.ilustrativo ?? vendaId === null;
  const valores = { ...(previa?.valores ?? {}), ...loja };
  return (
    <section aria-label="Prévia" className="space-y-3">
      <label className="block">
        <span className="mb-2 block pl-1 text-sm font-semibold">Preencher a prévia com</span>
        <select
          value={vendaId ?? ""}
          onChange={(e) => aoEscolherVenda(e.target.value ? Number(e.target.value) : null)}
          className={`${CLASSE_CAMPO} seta-selecao truncate pr-11`}
        >
          <option value="">Exemplo ilustrativo (dados inventados)</option>
          {(vendas ?? []).map((v) => (
            <option key={v.id} value={v.id}>
              Venda nº {v.id} · {data(v.data_venda)} · {v.comprador} · {v.veiculo}
            </option>
          ))}
        </select>
      </label>
      {vendas && vendas.length === 0 && (
        <p className="pl-1 text-xs text-suave">
          {tipo.tipo === "devolucao"
            ? "Ainda não há venda cancelada para a prévia: vale o exemplo ilustrativo."
            : "Ainda não há venda para a prévia: vale o exemplo ilustrativo."}
        </p>
      )}
      <Aviso>{erro}</Aviso>
      <div className="relative rounded-bloco bg-gelo p-2 sm:p-3">
        {ilustrativo && (
          <p className="mb-2 flex flex-wrap items-center gap-2 px-2 text-xs text-suave">
            <Etiqueta cor="amarelo">Exemplo ilustrativo</Etiqueta>
            nomes, valores e placa inventados, só para ver o texto preenchido
          </p>
        )}
        <div className="max-h-[70dvh] overflow-y-auto rounded-bloco [overflow-wrap:anywhere]">
          {texto.trim() ? (
            <DocumentoImpresso
              modelo={texto}
              valores={valores}
              variaveis={previa?.variaveis ?? tipo.variaveis}
              compacto
              semPagina
            />
          ) : (
            <p className="px-4 py-12 text-center text-sm text-suave">Escreva ou cole o texto para ver a prévia.</p>
          )}
        </div>
      </div>
    </section>
  );
}

export function EditorModelo({
  tipo,
  rascunho,
  inicial,
  loja,
  aoSalvar,
  aoSair,
}: {
  tipo: TipoModelos;
  rascunho: Rascunho;
  /** rascunho recuperado (nome e texto de onde parou); sem ele, os do `rascunho` */
  inicial?: { nome: string; texto: string };
  loja: ValoresLoja;
  /** salvo (e, se pediu, já em uso) */
  aoSalvar: (modelo: ModeloDoc, mensagem: string) => void;
  aoSair: () => void;
}) {
  const [nome, setNome] = useState(inicial?.nome ?? rascunho.nome);
  const [texto, setTexto] = useState(inicial?.texto ?? rascunho.texto);
  const [digitando, setDigitando] = useState(false);
  const [aba, setAba] = useState<"texto" | "previa">("texto");
  const [vendaId, setVendaId] = useState<number | null>(null);
  const [previa, setPrevia] = useState<PreviaModelo>();
  const [erroPrevia, setErroPrevia] = useState("");
  const campo = useRef<HTMLTextAreaElement>(null);
  const abas = useRef<HTMLDivElement>(null);
  const acao = useAcao();
  const telaGrande = useTelaGrande();

  /** Celular: trocar entre texto e prévia volta ao começo da aba (senão a prévia começa
   * escondida embaixo do rodapé). */
  function trocarAba(nova: "texto" | "previa") {
    setAba(nova);
    abas.current?.scrollIntoView({ block: "start" });
  }
  const alterado = nome !== rascunho.nome || texto !== rascunho.texto || !rascunho.id;

  // Prévia e análise: pede à API um pouco depois de parar de digitar (a prévia em si é
  // montada aqui com o texto atual; da API vêm os valores da venda e a análise).
  useEffect(() => {
    let valido = true;
    const espera = setTimeout(() => {
      api<PreviaModelo>("/configuracoes/modelos/previa", {
        corpo: { tipo: tipo.tipo, texto: texto || " ", venda_id: vendaId },
      })
        .then((p) => {
          if (!valido) return;
          setPrevia(p);
          setErroPrevia("");
        })
        .catch((e: Error) => valido && setErroPrevia(e.message));
    }, 450);
    return () => {
      valido = false;
      clearTimeout(espera);
    };
  }, [texto, vendaId, tipo.tipo]);

  // Não perder o texto ao fechar a aba sem salvar.
  useEffect(() => {
    if (!alterado) return;
    const aviso = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", aviso);
    return () => window.removeEventListener("beforeunload", aviso);
  }, [alterado]);

  // Rascunho guardado na aba (recuperar na biblioteca se sair sem querer)
  useEffect(() => {
    if (!alterado || !texto.trim()) return;
    const espera = setTimeout(
      () => guardarRascunho({ tipo: tipo.tipo, base: rascunho, nome, texto, em: new Date().toISOString() }),
      600,
    );
    return () => clearTimeout(espera);
  }, [alterado, nome, texto, tipo.tipo, rascunho]);

  // O editor não tem endereço próprio: o "voltar" do navegador (gesto do celular) volta para a
  // biblioteca, e não para a tela de antes; com o texto alterado, pergunta antes. Clique num
  // link (menu lateral) com o texto alterado também pergunta.
  const alteradoAgora = useRef(alterado);
  const depoisDeVoltar = useRef<(() => void) | null>(null);
  const sairAgora = useRef(aoSair);
  useEffect(() => {
    alteradoAgora.current = alterado && texto.trim() !== "";
    sairAgora.current = aoSair;
  });
  useEffect(() => {
    if (!window.history.state?.editorModelo) window.history.pushState({ editorModelo: true }, "");
    function voltou() {
      const depois = depoisDeVoltar.current;
      if (depois) {
        depoisDeVoltar.current = null;
        depois();
        return;
      }
      if (alteradoAgora.current && !window.confirm(SAIR_SEM_SALVAR)) {
        window.history.pushState({ editorModelo: true }, "");
        return;
      }
      sairAgora.current();
    }
    function clicou(e: MouseEvent) {
      if (!alteradoAgora.current || e.defaultPrevented || e.button !== 0) return;
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const link = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!link || link.target === "_blank" || link.hasAttribute("download")) return;
      const destino = new URL(link.href, window.location.href);
      if (destino.origin !== window.location.origin) return;
      if (destino.pathname === window.location.pathname && destino.search === window.location.search) return;
      if (!window.confirm(SAIR_SEM_SALVAR)) {
        e.preventDefault();
        e.stopPropagation();
      }
    }
    window.addEventListener("popstate", voltou);
    window.addEventListener("click", clicou, true);
    return () => {
      window.removeEventListener("popstate", voltou);
      window.removeEventListener("click", clicou, true);
    };
  }, []);

  /** Fecha o editor tirando do histórico a entrada que ele pôs (o "voltar" seguinte sai da
   * biblioteca, como esperado) e depois faz `depois`. */
  function fechar(depois: () => void) {
    if (window.history.state?.editorModelo) {
      depoisDeVoltar.current = depois;
      window.history.back();
    } else {
      depois();
    }
  }

  const inserir = useCallback((nomeCampo: string) => {
    const c = campo.current;
    if (!c) return;
    setAba("texto");
    trocarNoCampo(c, c.selectionStart, c.selectionEnd, `{${nomeCampo}}`);
  }, []);

  function negrito() {
    const c = campo.current;
    if (!c) return;
    const { selectionStart: inicio, selectionEnd: fim } = c;
    const selecionado = c.value.slice(inicio, fim);
    if (!selecionado) {
      trocarNoCampo(c, inicio, fim, "****");
      c.setSelectionRange(inicio + 2, inicio + 2);
      return;
    }
    // espaço nas pontas fica de fora do negrito ("** texto **" não funciona no Word)
    const antes = selecionado.match(/^\s*/)![0];
    const depois = selecionado.match(/\s*$/)![0];
    const miolo = selecionado.trim();
    if (miolo.startsWith("**") && miolo.endsWith("**") && miolo.length >= 4) {
      trocarNoCampo(c, inicio, fim, `${antes}${miolo.slice(2, -2)}${depois}`);
    } else {
      trocarNoCampo(c, inicio, fim, `${antes}**${miolo}**${depois}`);
    }
  }

  function trocarLacuna(indice: number) {
    const c = campo.current;
    const lacuna = previa?.analise.lacunas[indice];
    if (!c || !lacuna?.campo) return;
    const pos = posicoes(c.value, previa!.analise.lacunas)[indice];
    if (pos < 0) return;
    trocarNoCampo(c, pos, pos + lacuna.trecho.length, `{${lacuna.campo}}`);
  }

  function trocarMarcadas(indices: number[]) {
    const c = campo.current;
    if (!c || !previa) return;
    const { lacunas } = previa.analise;
    const onde = posicoes(c.value, lacunas);
    const escolhidas = new Set(indices);
    // de trás para a frente, para as posições das outras não mudarem
    let novo = c.value;
    lacunas
      .map((l, i) => ({ ...l, pos: onde[i], i }))
      .filter((l) => l.campo && l.pos >= 0 && escolhidas.has(l.i))
      .sort((a, b) => b.pos - a.pos)
      .forEach((l) => {
        novo = `${novo.slice(0, l.pos)}{${l.campo}}${novo.slice(l.pos + l.trecho.length)}`;
      });
    // uma troca só no campo todo: um Ctrl+Z desfaz as sugestões de uma vez
    trocarNoCampo(c, 0, c.value.length, novo);
  }

  function mostrarTrecho(indice: number) {
    const c = campo.current;
    const lacuna = previa?.analise.lacunas[indice];
    if (!c || !lacuna) return;
    setAba("texto");
    const pos = posicoes(c.value, previa!.analise.lacunas)[indice];
    if (pos >= 0) mostrarSelecao(c, pos, pos + lacuna.trecho.length);
  }

  function mostrarLinha(linha: number) {
    const c = campo.current;
    if (!c) return;
    setAba("texto");
    const [inicio, fim] = limitesDaLinha(c.value, linha);
    mostrarSelecao(c, inicio, fim);
  }

  function sair() {
    if (alterado && texto.trim() && !window.confirm(SAIR_SEM_SALVAR)) return;
    apagarRascunhoGuardado();
    fechar(aoSair);
  }

  function salvar(usar: boolean) {
    acao.executar(async () => {
      let modelo: ModeloDoc;
      if (rascunho.id) {
        modelo = await api<ModeloDoc>(`/configuracoes/modelos/${rascunho.id}`, {
          metodo: "PUT",
          corpo: { nome, texto },
        });
        if (usar && !modelo.padrao) {
          modelo = await api<ModeloDoc>(`/configuracoes/modelos/${modelo.id}/padrao`, { metodo: "POST" });
        }
      } else {
        modelo = await api<ModeloDoc>("/configuracoes/modelos", {
          corpo: {
            tipo: tipo.tipo,
            nome,
            texto,
            origem: rascunho.origem,
            arquivo_nome: rascunho.arquivo_nome ?? null,
            padrao: usar,
          },
        });
      }
      apagarRascunhoGuardado();
      const mensagem = modelo.padrao
        ? `“${modelo.nome}” salvo e em uso: ${tipo.titulo.toLowerCase()} sai com este texto daqui em diante.`
        : `“${modelo.nome}” salvo. Para usar, toque em “Usar este”.`;
      fechar(() => aoSalvar(modelo, mensagem));
    });
  }

  const analise = previa?.analise ?? SEM_ANALISE;
  // a análise que está na tela é de um texto anterior (a próxima está a caminho)
  const atualizando = !previa || previa.modelo !== (texto || " ") || previa.venda_id !== vendaId;
  const temProvisorio = texto.includes("MODELO PROVISÓRIO");

  // Atalho: Ctrl/⌘+B = negrito
  function teclas(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") {
      e.preventDefault();
      negrito();
    }
  }

  const blocoTexto = (
    <div className="space-y-4">
      <Campos tipo={tipo} aoInserir={inserir} />
      <div>
        <div className="mb-2 flex flex-wrap items-end justify-between gap-2">
          <label htmlFor="texto-modelo" className="pl-1 text-sm font-semibold">
            Texto do modelo
          </label>
          <Botao
            pequeno
            tom="neutro"
            onMouseDown={(e) => e.preventDefault()}
            onClick={negrito}
            title="Negrito no trecho selecionado (Ctrl+B)"
          >
            <b className="font-bold">N</b> Negrito
          </Botao>
        </div>
        <textarea
          id="texto-modelo"
          ref={campo}
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
          onKeyDown={teclas}
          onFocus={() => setDigitando(true)}
          onBlur={() => setDigitando(false)}
          rows={22}
          maxLength={100_000}
          spellCheck
          className={`${CLASSE_AREA} min-h-[50dvh] text-[15px] lg:min-h-[60dvh]`}
          placeholder={"Cole aqui o texto do advogado.\nUma linha = um parágrafo; linha toda em MAIÚSCULAS = título; **assim** = negrito."}
        />
        <p className="mt-1.5 pl-1 text-xs text-suave">
          Uma linha é um parágrafo; linha toda em MAIÚSCULAS vira título centralizado; <b className="font-bold">**assim**</b>{" "}
          fica em negrito; {"{campo}"} é preenchido com o dado da venda.
        </p>
      </div>
      <Ajustes
        analise={analise}
        tipo={tipo}
        valores={{ ...(previa?.valores ?? {}), ...loja }}
        ilustrativo={previa?.ilustrativo ?? vendaId === null}
        aoTrocarLacuna={trocarLacuna}
        aoTrocarMarcadas={trocarMarcadas}
        aoMostrarLinha={mostrarLinha}
        aoMostrarTrecho={mostrarTrecho}
        aoInserir={inserir}
        atualizando={atualizando && !erroPrevia}
      />
    </div>
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Botao tom="fantasma" pequeno className="-ml-4" onClick={sair}>
          ‹ Voltar aos modelos
        </Botao>
        {rascunho.arquivo_nome && (
          <span className="min-w-0 truncate text-xs text-suave">Importado de {rascunho.arquivo_nome}</span>
        )}
      </div>

      <div>
        <p className="sobre mb-1 text-azul">{tipo.titulo}</p>
        <h2 className="titulo-display text-[26px] sm:text-[32px]">
          {rascunho.id ? "Editar modelo" : rascunho.origem === "escrito" ? "Novo modelo" : "Conferir a importação"}
        </h2>
      </div>

      {rascunho.avisos && rascunho.avisos.length > 0 && (
        <div className="rounded-bloco bg-azul/10 px-5 py-3.5 text-sm text-azul" role="status">
          <p className="font-semibold">O que mudou na importação</p>
          <ul className="mt-1 list-disc space-y-1 pl-5">
            {rascunho.avisos.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        </div>
      )}
      {rascunho.padrao && (
        <Aviso tom="info">
          Este é o modelo em uso: o que for emitido depois de salvar já sai com o texto novo. Para guardar esta versão,
          volte e use “Duplicar” antes de mexer.
        </Aviso>
      )}
      {temProvisorio && (
        <p className="rounded-bloco bg-amarelo/30 px-5 py-3.5 text-sm">
          O texto tem a linha <b className="font-semibold">MODELO PROVISÓRIO</b>: o documento sai com a faixa de
          rascunho. Apague essa linha quando o texto estiver revisado pelo advogado.
        </p>
      )}

      <Campo
        rotulo="Nome do modelo"
        required
        maxLength={120}
        value={nome}
        onChange={(e) => setNome(e.target.value)}
        dica="Para achar depois: quem escreveu e quando. Ex.: Advogado — dez/2026"
        className="max-w-xl"
      />

      {/* celular: texto e prévia em abas; computador: lado a lado */}
      <div ref={abas} role="tablist" aria-label="Texto ou prévia" className="flex scroll-mt-24 gap-2 lg:hidden">
        <Chip role="tab" aria-pressed={undefined} aria-selected={aba === "texto"} ativo={aba === "texto"} onClick={() => trocarAba("texto")}>
          Texto
        </Chip>
        <Chip role="tab" aria-pressed={undefined} aria-selected={aba === "previa"} ativo={aba === "previa"} onClick={() => trocarAba("previa")}>
          Prévia
        </Chip>
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2 lg:items-start">
        <div className={`min-w-0 ${aba === "texto" ? "" : "hidden lg:block"}`}>{blocoTexto}</div>
        <div className={`min-w-0 lg:sticky lg:top-6 ${aba === "previa" ? "" : "hidden lg:block"}`}>
          <Previa
            tipo={tipo}
            texto={texto}
            loja={loja}
            vendaId={vendaId}
            aoEscolherVenda={setVendaId}
            previa={previa}
            erro={erroPrevia}
          />
        </div>
      </div>

      {/* rodapé fixo: no celular, uma linha só de botões pequenos (e some enquanto o teclado
          está aberto no texto, para não cobrir o que se digita) */}
      <div
        className={`sticky bottom-[calc(3.5rem+1px+env(safe-area-inset-bottom))] z-20 -mx-4 space-y-2 border-t-[1.5px] border-dotted border-divisor bg-gelo/95 px-4 py-2 sm:-mx-6 sm:px-6 lg:bottom-0 lg:-mx-10 lg:space-y-3 lg:px-10 lg:py-3 ${
          digitando ? "max-lg:hidden" : ""
        }`}
      >
        <Aviso>{acao.erro}</Aviso>
        <div className="flex gap-2 max-lg:[&>*]:flex-auto max-lg:[&>*]:whitespace-nowrap max-lg:[&>*]:px-3 lg:justify-end">
          <Botao tom="neutro" pequeno={!telaGrande} onClick={sair}>
            Cancelar
          </Botao>
          {!rascunho.padrao && (
            <Botao
              tom="secundario"
              pequeno={!telaGrande}
              ocupado={acao.ocupado}
              disabled={!nome.trim() || !texto.trim()}
              onClick={() => salvar(true)}
            >
              {telaGrande ? "Salvar e usar este" : "Salvar e usar"}
            </Botao>
          )}
          <Botao
            pequeno={!telaGrande}
            ocupado={acao.ocupado}
            disabled={!nome.trim() || !texto.trim()}
            onClick={() => salvar(false)}
          >
            Salvar
          </Botao>
        </div>
      </div>
    </div>
  );
}
