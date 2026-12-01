"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import useSWR from "swr";
import { AtalhosRetorno, FormInteressado } from "@/components/interessados/FormInteressado";
import { Atraso, BotaoWhats, LinhaAviso } from "@/components/interessados/Retornos";
import { Exigir, usePode } from "@/components/Sessao";
import {
  AreaTexto,
  Aviso,
  Botao,
  Campo,
  Carregando,
  Cartao,
  Etiqueta,
  Modal,
  classeBotao,
  useAcao,
} from "@/components/ui";
import { ErroApi, api, buscar, mensagemDe } from "@/lib/api";
import { COR_SITUACAO, SITUACAO, data, dataHora, moeda, telefone } from "@/lib/formato";
import {
  COR_SITUACAO_INTERESSADO,
  ORIGEM,
  SITUACAO_INTERESSADO,
  SITUACOES_INTERESSADO,
  STATUS_AVISO,
  retornoRelativo,
} from "@/lib/relacionamento";
import type { Cliente, InteressadoDetalhe, SituacaoInteressado, Veiculo, VeiculoInteresse } from "@/lib/tipos";

function Secao({ titulo, acoes, children }: { titulo: string; acoes?: React.ReactNode; children: React.ReactNode }) {
  return (
    <Cartao className="pad-cartao">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="titulo-display text-[26px] sm:text-[28px]">{titulo}</h2>
        {acoes}
      </div>
      {children}
    </Cartao>
  );
}

function LinhaVeiculo({ v, acao }: { v: VeiculoInteresse; acao?: React.ReactNode }) {
  return (
    <li className="flex items-center gap-3 py-3">
      {v.foto_capa ? (
        // eslint-disable-next-line @next/next/no-img-element -- miniatura já otimizada pela API
        <img src={v.foto_capa} alt="" loading="lazy" className="size-12 shrink-0 rounded-xl object-cover" />
      ) : (
        <span aria-hidden className="size-12 shrink-0 rounded-xl bg-gelo" />
      )}
      <Link href={`/estoque/${v.id}`} className="min-w-0 flex-1 hover:text-azul">
        <span className="block truncate font-semibold">{v.descricao}</span>
        <span className="mt-0.5 flex flex-wrap items-center gap-2 text-sm">
          <Etiqueta cor={COR_SITUACAO[v.situacao]}>{SITUACAO[v.situacao]}</Etiqueta>
          {v.preco_venda && <span className="num text-suave">{moeda(v.preco_venda)}</span>}
        </span>
      </Link>
      {acao}
    </li>
  );
}

/** Registrar um contato (anotação) e marcar o próximo de uma vez. */
function NovoContato({ i, aoMudar }: { i: InteressadoDetalhe; aoMudar: (i: InteressadoDetalhe) => void }) {
  const [texto, setTexto] = useState("");
  const [retorno, setRetorno] = useState(i.proximo_contato ?? "");
  const { ocupado, erro, executar } = useAcao();
  function salvar(e: React.FormEvent) {
    e.preventDefault();
    executar(async () => {
      aoMudar(
        await api<InteressadoDetalhe>(`/interessados/${i.id}/anotacoes`, {
          corpo: { texto, proximo_contato: retorno || null },
        }),
      );
      setTexto("");
    });
  }
  return (
    <form onSubmit={salvar} className="space-y-4 rounded-bloco bg-gelo p-4 sm:p-5">
      <AreaTexto
        rotulo="Registrar contato"
        required
        maxLength={2000}
        placeholder="Ex.: liguei, pediu fotos da Biz; volta a falar depois do dia 10."
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
      />
      {i.situacao !== "comprou" && i.situacao !== "desistiu" && (
        <div>
          <Campo rotulo="Próximo contato" type="date" value={retorno} onChange={(e) => setRetorno(e.target.value)} />
          <AtalhosRetorno aoEscolher={setRetorno} />
        </div>
      )}
      <Aviso>{erro}</Aviso>
      <Botao type="submit" pequeno ocupado={ocupado}>
        Salvar contato
      </Botao>
    </form>
  );
}

/** Procura um veículo do estoque para marcar como de interesse. */
function MarcarVeiculo({ i, aoMudar }: { i: InteressadoDetalhe; aoMudar: (i: InteressadoDetalhe) => void }) {
  const [texto, setTexto] = useState("");
  const [busca, setBusca] = useState("");
  const { ocupado, erro, executar } = useAcao();
  useEffect(() => {
    const t = setTimeout(() => setBusca(texto.trim()), 300);
    return () => clearTimeout(t);
  }, [texto]);
  const { data: achados } = useSWR<Veiculo[]>(
    busca.length >= 2 ? `/veiculos?grupo=estoque&busca=${encodeURIComponent(busca)}` : null,
    buscar,
  );
  const marcados = new Set(i.veiculos.map((v) => v.id));
  return (
    <div className="mt-4 space-y-2">
      <Campo
        rotulo="Marcar veículo do estoque"
        placeholder="Busque por modelo, marca ou placa"
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
      />
      {achados && (
        <ul className="lista-pontilhada rounded-bloco border-[1.5px] border-borda bg-white px-4">
          {achados.length === 0 ? (
            <li className="py-3 text-sm text-suave">Nada no estoque com “{busca}”.</li>
          ) : (
            achados.slice(0, 6).map((v) => (
              <li key={v.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                <span className="min-w-0 truncate">
                  {v.descricao} <span className="text-suave">· {SITUACAO[v.situacao]}</span>
                </span>
                <Botao
                  tom="neutro"
                  pequeno
                  disabled={marcados.has(v.id) || ocupado}
                  onClick={() =>
                    executar(async () => {
                      aoMudar(
                        await api<InteressadoDetalhe>(`/interessados/${i.id}/veiculos`, { corpo: { veiculo_id: v.id } }),
                      );
                      setTexto("");
                    })
                  }
                >
                  {marcados.has(v.id) ? "Marcado" : "Marcar"}
                </Botao>
              </li>
            ))
          )}
        </ul>
      )}
      <Aviso>{erro}</Aviso>
    </div>
  );
}

/** Comprou: liga o interessado ao cadastro do cliente (para a ficha mostrar quem já era interessado). */
function LigarCliente({ i, aoMudar }: { i: InteressadoDetalhe; aoMudar: (i: InteressadoDetalhe) => void }) {
  const [busca, setBusca] = useState(i.nome.replace(/\(.*?\)/g, "").trim());
  const { data: clientes } = useSWR<Cliente[]>(
    busca.trim().length >= 3 ? `/clientes?busca=${encodeURIComponent(busca.trim())}` : null,
    buscar,
  );
  const { ocupado, erro, executar } = useAcao();
  return (
    <div className="space-y-2">
      <Campo rotulo="Ligar ao cadastro do cliente" value={busca} onChange={(e) => setBusca(e.target.value)} />
      {clientes && clientes.length === 0 && <p className="text-sm text-suave">Nenhum cliente com “{busca}”.</p>}
      <ul className="lista-pontilhada">
        {clientes?.slice(0, 5).map((c) => (
          <li key={c.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
            <span className="min-w-0 truncate">
              <b className="font-semibold">{c.nome}</b> <span className="num text-suave">{c.telefone ? telefone(c.telefone) : ""}</span>
            </span>
            <Botao
              tom="neutro"
              pequeno
              ocupado={ocupado}
              onClick={() =>
                executar(async () =>
                  aoMudar(
                    await api<InteressadoDetalhe>(`/interessados/${i.id}`, {
                      metodo: "PATCH",
                      corpo: { cliente_id: c.id, situacao: "comprou" },
                    }),
                  ),
                )
              }
            >
              Ligar
            </Botao>
          </li>
        ))}
      </ul>
      <Aviso>{erro}</Aviso>
    </div>
  );
}

function Interessado() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const pode = usePode();
  const { data: i, error, mutate } = useSWR<InteressadoDetalhe>(`/interessados/${id}`, buscar);
  const [editando, setEditando] = useState(false);
  const acao = useAcao();

  if (error) {
    return (
      <Aviso>{error instanceof ErroApi && error.status === 404 ? "Interessado não encontrado." : mensagemDe(error)}</Aviso>
    );
  }
  if (!i) return <Carregando />;

  const atualizar = (novo: InteressadoDetalhe) => mutate(novo, { revalidate: false });
  const ativo = i.situacao !== "comprou" && i.situacao !== "desistiu";
  const retorno = retornoRelativo(i.proximo_contato);
  const pendentes = i.avisos.filter((a) => a.status === "pendente");
  const resolvidos = i.avisos.filter((a) => a.status !== "pendente");

  function mudarSituacao(nova: SituacaoInteressado) {
    acao.executar(async () =>
      atualizar(await api<InteressadoDetalhe>(`/interessados/${i!.id}`, { metodo: "PATCH", corpo: { situacao: nova } })),
    );
  }

  function excluir() {
    if (!confirm(`Excluir ${i!.nome}? Use para cadastro errado ou quando a pessoa pedir para apagar os dados.`)) return;
    acao.executar(async () => {
      await api(`/interessados/${i!.id}`, { metodo: "DELETE" });
      router.replace("/interessados");
    });
  }

  return (
    <>
      <Link href="/interessados" className={`${classeBotao("fantasma", true)} -ml-4 mb-3`}>
        ‹ Interessados
      </Link>
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4 lg:mb-10">
        <div className="min-w-0">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <Etiqueta cor={COR_SITUACAO_INTERESSADO[i.situacao]}>{SITUACAO_INTERESSADO[i.situacao]}</Etiqueta>
            <span className="text-xs text-suave">
              {ORIGEM[i.origem]} · desde {data(i.criado_em)}
            </span>
          </div>
          <h1 className="titulo-display break-words text-[32px] sm:text-[40px] lg:text-5xl">{i.nome}</h1>
          <p className="num mt-2 text-lg font-semibold">{telefone(i.telefone)}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <BotaoWhats href={i.link_whatsapp}>Conversar</BotaoWhats>
          <Botao tom="neutro" pequeno onClick={() => setEditando(true)}>
            Editar
          </Botao>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
        <div className="min-w-0 space-y-4">
          {pendentes.length > 0 && (
            <section className="superficie pad-cartao border-verde/30 bg-verde/5" aria-labelledby="titulo-chegou">
              <h2 id="titulo-chegou" className="titulo-display text-[26px] sm:text-[28px]">
                Chegou o que procura
              </h2>
              <ul className="lista-pontilhada mt-1">
                {pendentes.map((a) => (
                  <LinhaAviso key={a.id} aviso={a} aoMudar={() => mutate()} />
                ))}
              </ul>
            </section>
          )}

          <Secao titulo="O que procura">
            {i.resumo ? (
              <p className="text-lg font-semibold leading-snug first-letter:uppercase">{i.resumo}</p>
            ) : (
              <p className="text-sm text-suave">Nenhum critério anotado.</p>
            )}
            {i.observacao && <p className="mt-2 whitespace-pre-line text-sm text-suave">{i.observacao}</p>}
            {i.sem_criterio && ativo && (
              <p className="mt-4 rounded-bloco bg-amarelo/25 px-5 py-3.5 text-sm">
                Sem marca, modelo, ano ou preço o sistema não consegue avisar quando chegar algo. Edite o interesse.
              </p>
            )}
            {ativo && i.combinam_agora.length > 0 && (
              <div className="divisor mt-5 pt-5">
                <h3 className="text-base font-semibold">À venda agora e combinando</h3>
                <ul className="lista-pontilhada">
                  {i.combinam_agora.map((v) => (
                    <LinhaVeiculo key={v.id} v={v} />
                  ))}
                </ul>
              </div>
            )}
          </Secao>

          <Secao titulo="Atendimento">
            {ativo || i.anotacoes.length === 0 ? <NovoContato i={i} aoMudar={atualizar} /> : null}
            {i.anotacoes.length === 0 ? (
              <p className="mt-3 text-sm text-suave">Nenhum contato registrado ainda.</p>
            ) : (
              <ol className="lista-pontilhada mt-4">
                {i.anotacoes.map((a) => (
                  <li key={a.id} className="py-3.5">
                    <p className="whitespace-pre-line text-sm">{a.texto}</p>
                    <p className="mt-1 text-xs text-suave">
                      {dataHora(a.criado_em)} · {a.autor_nome ?? "Sistema"}
                    </p>
                  </li>
                ))}
              </ol>
            )}
          </Secao>

          <Secao titulo="Veículos de interesse">
            <p className="text-sm text-suave">
              Veículo marcado aqui gera aviso sempre que voltar a ficar à venda (por exemplo, se a venda for cancelada).
            </p>
            {i.veiculos.length > 0 && (
              <ul className="lista-pontilhada mt-2">
                {i.veiculos.map((v) => (
                  <LinhaVeiculo
                    key={v.id}
                    v={v}
                    acao={
                      <button
                        type="button"
                        aria-label={`Tirar ${v.descricao} da lista`}
                        disabled={acao.ocupado}
                        onClick={() =>
                          acao.executar(async () =>
                            atualizar(
                              await api<InteressadoDetalhe>(`/interessados/${i.id}/veiculos/${v.id}`, {
                                metodo: "DELETE",
                              }),
                            ),
                          )
                        }
                        className="grid size-11 shrink-0 place-items-center rounded-full text-xl text-suave transition-colors hover:bg-vermelho/10 hover:text-vermelho lg:size-9"
                      >
                        ×
                      </button>
                    }
                  />
                ))}
              </ul>
            )}
            {ativo && <MarcarVeiculo i={i} aoMudar={atualizar} />}
          </Secao>

          {resolvidos.length > 0 && (
            <Secao titulo="Avisos anteriores">
              <ul className="lista-pontilhada text-sm">
                {resolvidos.map((a) => (
                  <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                    <Link href={`/estoque/${a.veiculo.id}`} className="min-w-0 truncate hover:text-azul">
                      {a.veiculo.descricao}
                    </Link>
                    <span className="text-xs text-suave">
                      {STATUS_AVISO[a.status]}
                      {a.resolvido_em && ` em ${data(a.resolvido_em)}`}
                    </span>
                  </li>
                ))}
              </ul>
            </Secao>
          )}
        </div>

        <aside className="min-w-0 space-y-4">
          <Secao titulo="Situação">
            <div className="flex flex-wrap gap-2">
              {SITUACOES_INTERESSADO.map((s) => (
                <button
                  key={s}
                  type="button"
                  disabled={acao.ocupado || s === i.situacao || s === "comprou"}
                  aria-pressed={s === i.situacao}
                  onClick={() => mudarSituacao(s)}
                  className={`min-h-11 rounded-full border-[1.5px] px-4 text-sm font-medium transition-colors lg:min-h-9 ${
                    s === i.situacao
                      ? "border-azul bg-azul text-white"
                      : "border-borda bg-white hover:border-tinta disabled:opacity-50 disabled:hover:border-borda"
                  }`}
                >
                  {SITUACAO_INTERESSADO[s]}
                </button>
              ))}
            </div>
            <Aviso>{acao.erro}</Aviso>
            <dl className="divisor lista-pontilhada mt-5 text-sm [&>div]:py-2.5">
              <div className="flex justify-between gap-3">
                <dt className="text-suave">Responsável</dt>
                <dd className="text-right font-medium">{i.responsavel?.nome ?? "Sem responsável"}</dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-suave">Próximo contato</dt>
                <dd className="flex items-center gap-2 text-right font-medium">
                  {i.dias_atraso !== null ? <Atraso dias={i.dias_atraso} /> : retorno && <span>{retorno}</span>}
                  <span className="num">{i.proximo_contato ? data(i.proximo_contato) : "—"}</span>
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-suave">Último contato</dt>
                <dd className="num text-right font-medium">{i.ultimo_contato_em ? dataHora(i.ultimo_contato_em) : "—"}</dd>
              </div>
            </dl>
          </Secao>

          <Secao titulo="Cliente">
            {i.cliente ? (
              <p className="text-sm">
                Comprou como{" "}
                <Link href={`/clientes/${i.cliente.id}`} className="font-semibold text-azul underline underline-offset-4">
                  {i.cliente.nome}
                </Link>
                .
              </p>
            ) : (
              <>
                <p className="mb-3 text-sm text-suave">
                  A venda registrada com o mesmo WhatsApp liga sozinha. Se comprou com outro número, ligue aqui.
                </p>
                <LigarCliente i={i} aoMudar={atualizar} />
              </>
            )}
          </Secao>

          {i.consentimento_em && (
            <Secao titulo="Pedido pelo site">
              <p className="text-sm">Consentimento em {dataHora(i.consentimento_em)}:</p>
              <p className="mt-1 text-sm text-suave">“{i.consentimento_texto}”</p>
            </Secao>
          )}

          {pode("interessados.gerir") && (
            <div className="text-right">
              <Botao tom="perigo" pequeno onClick={excluir} disabled={acao.ocupado}>
                Excluir interessado
              </Botao>
            </div>
          )}
        </aside>
      </div>

      {editando && (
        <Modal titulo="Editar interessado" aoFechar={() => setEditando(false)} largo>
          <FormInteressado
            interessado={i}
            aoCancelar={() => setEditando(false)}
            aoSalvar={(novo) => {
              atualizar(novo);
              setEditando(false);
            }}
          />
        </Modal>
      )}
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="interessados.ver">
      <Interessado />
    </Exigir>
  );
}
