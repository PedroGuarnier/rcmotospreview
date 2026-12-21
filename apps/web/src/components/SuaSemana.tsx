"use client";

// Avisos do sistema (sino) e o resumo "Sua semana", que abre sozinho na primeira entrada do
// dia. Dá para perguntar ao assistente dali mesmo: a conversa é a mesma da página Assistente
// (useConversa), então "Continuar no Assistente" segue de onde parou.

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { api, buscar, mensagemDe } from "@/lib/api";
import { data, hojeIso, moeda } from "@/lib/formato";
import type {
  AvisoSistema,
  Eu,
  NumeroSemana,
  RespostaAssistente,
  ResumoSemana,
} from "@/lib/tipos";
import { useConversa } from "./assistente/conversa";
import { Aviso, Botao, Carregando, Modal, classeBotao } from "./ui";

const CHAVE_VISTOS = "rc.avisos.vistos.";
const CHAVE_ABERTO = "rc.semana.aberta.";

function lerVistos(eu: Eu): string[] {
  try {
    const bruto = window.localStorage.getItem(CHAVE_VISTOS + eu.id);
    const lista: unknown = bruto ? JSON.parse(bruto) : [];
    return Array.isArray(lista)
      ? lista.filter((c): c is string => typeof c === "string")
      : [];
  } catch {
    return [];
  }
}

function gravar(chave: string, valor: string) {
  try {
    window.localStorage.setItem(chave, valor);
  } catch {
    // sem localStorage (modo privado, bloqueado): o sino só não lembra o que já foi visto
  }
}

/** Avisos do sistema e quantos a pessoa ainda não viu (some ao abrir o painel). */
export function useAvisos(eu: Eu | undefined) {
  const ativo = !!eu && !eu.dois_fatores_pendente;
  const { data: avisos, mutate } = useSWR<AvisoSistema[]>(
    ativo ? "/avisos" : null,
    buscar,
    {
      refreshInterval: 10 * 60 * 1000,
      shouldRetryOnError: false,
    },
  );
  // `eu` só existe no navegador (vem de /auth/eu), então ler o localStorage aqui não diverge da
  // página do servidor. Depois de marcar, vale o que está no estado.
  const [marcados, setMarcados] = useState<{
    id: number;
    chaves: string[];
  } | null>(null);
  const vistos = !eu
    ? []
    : marcados?.id === eu.id
      ? marcados.chaves
      : lerVistos(eu);
  const novos = (avisos ?? []).filter((a) => !vistos.includes(a.chave));
  const marcarVistos = useCallback(
    (lista: AvisoSistema[]) => {
      if (!eu) return;
      const chaves = lista.map((a) => a.chave);
      gravar(CHAVE_VISTOS + eu.id, JSON.stringify(chaves));
      setMarcados({ id: eu.id, chaves });
    },
    [eu],
  );
  return {
    avisos,
    novos: novos.length,
    urgentes: novos.filter((a) => a.gravidade === "vermelho").length,
    marcarVistos,
    recarregar: mutate,
  };
}

/** Abre sozinho uma vez por dia, por pessoa (na primeira entrada do dia). */
export function useAbrirNoDia(eu: Eu | undefined, abrir: () => void) {
  const feito = useRef(false);
  useEffect(() => {
    if (!eu || eu.dois_fatores_pendente || feito.current) return;
    feito.current = true;
    const chave = CHAVE_ABERTO + eu.id;
    let ultima: string | null = null;
    try {
      ultima = window.localStorage.getItem(chave);
    } catch {
      return; // sem como lembrar: não abre sozinho (abriria a cada página)
    }
    if (ultima === hojeIso()) return;
    gravar(chave, hojeIso());
    abrir();
  }, [eu, abrir]);
}

export function IconeSino({ className = "size-5" }: { className?: string }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      className={`${className} shrink-0`}
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M6 9.5a6 6 0 0 1 12 0c0 4.5 1.8 6.5 2.5 7.5h-17C4.2 16 6 14 6 9.5Z" />
      <path d="M10 20.5a2.2 2.2 0 0 0 4 0" />
    </svg>
  );
}

function valorDe(n: NumeroSemana, valor: string): string {
  return n.formato === "moeda"
    ? moeda(valor)
    : Number(valor).toLocaleString("pt-BR");
}

function Comparacao({ n }: { n: NumeroSemana }) {
  if (n.anterior === null) return n.detalhe ? <span>{n.detalhe}</span> : null;
  const atual = Number(n.valor);
  const antes = Number(n.anterior);
  const seta = atual > antes ? "▲" : atual < antes ? "▼" : "=";
  const cor =
    atual > antes
      ? "text-verde"
      : atual < antes
        ? "text-vermelho"
        : "text-suave";
  return (
    <span>
      <span className={cor} aria-hidden>
        {seta}
      </span>{" "}
      7 dias antes: {valorDe(n, n.anterior)}
    </span>
  );
}

const PONTO: Record<AvisoSistema["gravidade"], string> = {
  vermelho: "bg-vermelho",
  amarelo: "bg-amarelo",
  info: "bg-azul",
};

export function PainelSemana({
  eu,
  aoFechar,
}: {
  eu: Eu;
  aoFechar: () => void;
}) {
  const { data: semana, error } = useSWR<ResumoSemana>(
    "/avisos/semana",
    buscar,
    { revalidateOnFocus: false },
  );
  const { conversa, atual, gravar: gravarConversa } = useConversa(eu.id);
  // Só as mensagens trocadas neste painel (a conversa inteira fica no Assistente).
  const [desde] = useState(() => (conversa.mensagens.at(-1)?.id ?? 0) + 1);
  const [texto, setTexto] = useState("");
  const [enviando, setEnviando] = useState(false);
  const fim = useRef<HTMLDivElement>(null);
  const daqui = conversa.mensagens.filter((m) => m.id >= desde);

  useEffect(() => {
    if (daqui.length)
      fim.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [daqui.length, enviando]);

  async function perguntar(pergunta: string) {
    const limpa = pergunta.trim();
    if (!limpa || enviando) return;
    setEnviando(true);
    setTexto("");
    const antes = atual();
    const id = Math.max(desde, (antes.mensagens.at(-1)?.id ?? 0) + 1);
    gravarConversa({
      ...antes,
      mensagens: [...antes.mensagens, { id, de: "voce", texto: limpa }],
    });
    try {
      const r = await api<RespostaAssistente>("/assistente/mensagem", {
        corpo: { mensagem: limpa, estado: antes.estado },
      });
      const agora = atual();
      gravarConversa({
        mensagens: [
          ...agora.mensagens,
          {
            id: id + 1,
            de: "assistente",
            texto: r.resposta,
            veiculo: r.veiculo,
            acao: r.acao,
            venda: r.venda,
            duplicado: r.duplicado,
            ia: r.origem === "ia",
            relatorios: r.relatorios,
          },
        ],
        estado: r.estado,
        ultima: r,
      });
    } catch (erro) {
      const agora = atual();
      gravarConversa({
        ...agora,
        mensagens: [
          ...agora.mensagens,
          { id: id + 1, de: "sistema", texto: mensagemDe(erro) },
        ],
      });
    } finally {
      setEnviando(false);
    }
  }

  // Ação em andamento (cadastro, venda): a ficha e os botões estão no Assistente.
  const ultima = conversa.ultima;
  const continuarLa =
    daqui.length > 0 &&
    !!ultima &&
    (ultima.acao === "confirmar" || ultima.ficha.length > 0);

  return (
    <Modal
      titulo={semana?.nome ? `Sua semana, ${semana.nome}` : "Sua semana"}
      aoFechar={aoFechar}
      largo
    >
      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!semana && !error && <Carregando />}
      {semana && (
        <div className="space-y-6">
          <p className="-mt-4 text-sm text-suave">
            Últimos 7 dias: {data(semana.inicio)} a {data(semana.fim)}.
            {semana.ilustrativo &&
              " Há cobranças de demonstração (ilustrativas) nos números."}
          </p>

          {semana.numeros.length > 0 && (
            <dl className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
              {semana.numeros.map((n) => {
                const conteudo = (
                  <>
                    <dt className="text-xs font-semibold uppercase tracking-wide text-suave">
                      {n.rotulo}
                    </dt>
                    <dd className="titulo-display num mt-1 truncate text-[22px] leading-tight sm:text-[24px]">
                      {valorDe(n, n.valor)}
                    </dd>
                    <dd className="num mt-1 text-xs text-suave">
                      <Comparacao n={n} />
                    </dd>
                  </>
                );
                const classe =
                  "block min-w-0 rounded-bloco border-[1.5px] border-borda px-3.5 py-3";
                return n.link ? (
                  <Link
                    key={n.chave}
                    href={n.link}
                    onClick={aoFechar}
                    className={`${classe} hover:border-azul`}
                  >
                    {conteudo}
                  </Link>
                ) : (
                  <div key={n.chave} className={classe}>
                    {conteudo}
                  </div>
                );
              })}
            </dl>
          )}

          {semana.destaques.length > 0 && (
            <ul className="space-y-1.5 text-sm">
              {semana.destaques.map((d) => (
                <li key={d} className="flex gap-2">
                  <span
                    aria-hidden
                    className="mt-2 size-1.5 shrink-0 rounded-full bg-tinta"
                  />
                  {d}
                </li>
              ))}
            </ul>
          )}

          <section aria-labelledby="avisos-semana">
            <h3 id="avisos-semana" className="titulo-display text-[22px]">
              Avisos
            </h3>
            {semana.avisos.length === 0 ? (
              <p className="mt-1 text-sm text-suave">
                Nada pedindo atenção agora.
              </p>
            ) : (
              <ul className="lista-pontilhada mt-1">
                {semana.avisos.map((a) => (
                  <li key={a.chave} className="flex gap-3 py-3">
                    <span
                      aria-hidden
                      className={`mt-1.5 size-2.5 shrink-0 rounded-full ${PONTO[a.gravidade]}`}
                    />
                    <div className="min-w-0 flex-1 text-sm">
                      <p className="font-semibold">
                        <span className="sr-only">
                          {a.gravidade === "vermelho" ? "Urgente: " : ""}
                        </span>
                        {a.titulo}
                      </p>
                      <p className="mt-0.5 text-suave">{a.texto}</p>
                      <p className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1">
                        {a.link && (
                          <Link
                            href={a.link}
                            onClick={aoFechar}
                            className="font-semibold text-azul underline-offset-2 hover:underline"
                          >
                            Abrir
                          </Link>
                        )}
                        {a.pergunta && eu.ia_ligada && (
                          <button
                            type="button"
                            disabled={enviando}
                            onClick={() => perguntar(a.pergunta ?? "")}
                            className="font-semibold text-azul underline-offset-2 hover:underline disabled:opacity-50"
                          >
                            Perguntar ao assistente
                          </button>
                        )}
                      </p>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section
            aria-labelledby="pergunte"
            className="rounded-bloco bg-gelo p-4 sm:p-5"
          >
            <h3 id="pergunte" className="titulo-display text-[22px]">
              Pergunte ao assistente
            </h3>
            {!eu.ia_ligada ? (
              <p className="mt-1 text-sm text-suave">
                As perguntas sobre o negócio precisam da IA ligada no servidor.
                Fale com o administrador do sistema.
              </p>
            ) : (
              <>
                {daqui.length > 0 && (
                  <div
                    className="mt-3 max-h-72 space-y-2.5 overflow-y-auto pr-1"
                    aria-live="polite"
                  >
                    {daqui.map((m) =>
                      m.de === "voce" ? (
                        <p
                          key={m.id}
                          className="ml-auto w-fit max-w-[85%] whitespace-pre-line break-words rounded-bloco rounded-br-md bg-azul px-3.5 py-2.5 text-sm text-white"
                        >
                          <span className="sr-only">Você: </span>
                          {m.texto}
                        </p>
                      ) : (
                        <div key={m.id} className="space-y-1.5">
                          <p
                            role={m.de === "sistema" ? "alert" : undefined}
                            className={`w-fit max-w-[92%] whitespace-pre-line break-words rounded-bloco rounded-tl-md px-3.5 py-2.5 text-sm ${
                              m.de === "sistema"
                                ? "bg-vermelho/10 text-vermelho"
                                : "bg-white"
                            }`}
                          >
                            <span className="sr-only">Assistente: </span>
                            {m.texto}
                          </p>
                          {!!m.relatorios?.length && (
                            // a conversa é a mesma do Assistente: lá a tabela aparece inteira
                            <Link
                              href="/assistente"
                              className="inline-block text-sm font-semibold text-azul underline underline-offset-4"
                            >
                              {m.relatorios.length === 1
                                ? `Ver a tabela (${m.relatorios[0].linhas.length} ${m.relatorios[0].linhas.length === 1 ? "linha" : "linhas"}) no Assistente`
                                : `Ver as ${m.relatorios.length} tabelas no Assistente`}
                            </Link>
                          )}
                        </div>
                      ),
                    )}
                    {enviando && (
                      <p className="text-sm text-suave">Consultando…</p>
                    )}
                    <div ref={fim} />
                  </div>
                )}
                {continuarLa && (
                  <p className="mt-2 text-sm">
                    Para conferir e confirmar,{" "}
                    <Link
                      href="/assistente"
                      onClick={aoFechar}
                      className="font-semibold text-azul underline"
                    >
                      continue no Assistente de IA
                    </Link>
                    .
                  </p>
                )}
                {daqui.length === 0 && semana.perguntas.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {semana.perguntas.map((p) => (
                      <button
                        key={p}
                        type="button"
                        disabled={enviando}
                        onClick={() => perguntar(p)}
                        className="min-h-10 rounded-full border-[1.5px] border-tinta/20 bg-white px-4 text-left text-sm hover:border-azul disabled:opacity-50"
                      >
                        {p}
                      </button>
                    ))}
                  </div>
                )}
                <form
                  className="mt-3 flex gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    perguntar(texto);
                  }}
                >
                  <label className="sr-only" htmlFor="pergunta-semana">
                    Sua pergunta
                  </label>
                  <input
                    id="pergunta-semana"
                    value={texto}
                    onChange={(e) => setTexto(e.target.value)}
                    maxLength={1000}
                    placeholder="Ex.: quanto vendemos este mês?"
                    className="min-h-11 min-w-0 flex-1 rounded-full border-[1.5px] border-borda bg-white px-4 text-base outline-none focus:border-azul"
                  />
                  <Botao
                    type="submit"
                    ocupado={enviando}
                    disabled={!texto.trim()}
                  >
                    Enviar
                  </Botao>
                </form>
              </>
            )}
          </section>

          <div className="flex flex-wrap-reverse gap-2 [&>*]:flex-auto sm:justify-end sm:[&>*]:flex-none">
            <Botao tom="neutro" onClick={aoFechar}>
              Fechar
            </Botao>
            {eu.ia_ligada && (
              <Link
                href="/assistente"
                onClick={aoFechar}
                className={classeBotao("primario")}
              >
                Continuar no Assistente de IA
              </Link>
            )}
          </div>
        </div>
      )}
    </Modal>
  );
}
