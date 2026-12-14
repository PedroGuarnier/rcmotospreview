"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useRef, useState } from "react";
import useSWR from "swr";
import { ListaEventos } from "@/components/Eventos";
import { ParcelasDaVenda } from "@/components/cobranca/ParcelasDaVenda";
import { VendedorEComissao } from "@/components/comissoes/Comissao";
import { Documentos } from "@/components/documentos/Documentos";
import { InteressadosDoVeiculo } from "@/components/interessados/InteressadosDoVeiculo";
import { LinhaDoVeiculo } from "@/components/linha/LinhaDoVeiculo";
import { Semaforo } from "@/components/placa/Laudo";
import { FormVeiculo } from "@/components/FormVeiculo";
import { Exigir, usePode } from "@/components/Sessao";
import { DocumentosDaVenda } from "@/components/venda/Documentos";
import { EscolhaIlustracao } from "@/components/veiculo/EscolhaIlustracao";
import {
  Aviso,
  Botao,
  Campo,
  CampoValor,
  Carregando,
  Cartao,
  Etiqueta,
  Modal,
  Selecao,
  classeBotao,
  useAcao,
} from "@/components/ui";
import { ErroApi, api, buscar, mensagemDe } from "@/lib/api";
import {
  COR_SITUACAO,
  FORMA,
  SITUACAO,
  SITUACOES_ESTOQUE,
  SITUACOES_VENDIDO,
  TIPO,
  TIPO_CUSTO,
  data,
  hojeIso,
  moeda,
  numero,
  placa,
  valorParaApi,
} from "@/lib/formato";
import { diferencaFipe } from "@/lib/relacionamento";
import type { Evento, Laudo, ProcuraVeiculo, Situacao, TipoCusto, VeiculoDetalhe } from "@/lib/tipos";

function Dado({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="sobre text-suave">{rotulo}</dt>
      <dd className="mt-1 break-words text-[15px]">{children}</dd>
    </div>
  );
}

/** Imposto estimado sobre a margem e o lucro que sobra; some enquanto não há alíquota configurada. */
function LinhasImposto({ imposto, lucro }: { imposto: string | null; lucro: string }) {
  if (imposto === null || Number(imposto) <= 0) return null;
  const liquido = Number(lucro) - Number(imposto);
  return (
    <>
      <div className="flex justify-between gap-3">
        <dt>Imposto estimado sobre a margem</dt>
        <dd>− {moeda(imposto)}</dd>
      </div>
      <div className="flex justify-between gap-3 font-semibold">
        <dt>Lucro líquido</dt>
        <dd className={liquido < 0 ? "text-vermelho" : "text-verde"}>{moeda(liquido)}</dd>
      </div>
    </>
  );
}

function Secao({ titulo, acoes, children }: { titulo: string; acoes?: React.ReactNode; children: React.ReactNode }) {
  return (
    <Cartao className="pad-cartao">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
        <h2 className="titulo-display text-[26px] sm:text-[28px]">{titulo}</h2>
        {acoes}
      </div>
      {children}
    </Cartao>
  );
}

/**
 * Sem foto, o que aparece no site e nas telas: a escolha do cadastro (automática, uma silhueta ou
 * nenhuma; salva ao tocar) e o desenho próprio enviado (fundo transparente), que é o que a
 * automática mostra. Não é foto: a primeira foto passa na frente sozinha.
 */
function Ilustracao({ v, aoMudar }: { v: VeiculoDetalhe; aoMudar: (v: VeiculoDetalhe) => void }) {
  const pode = usePode();
  const editar = pode("estoque.editar");
  const entrada = useRef<HTMLInputElement>(null);
  const { ocupado, erro, executar } = useAcao();
  if (!editar) return null;

  function enviar(arquivos: FileList | null) {
    const arquivo = arquivos?.[0];
    if (!arquivo) return;
    executar(async () => {
      // desenho novo: volta para a automática, que é quem mostra o desenho enviado
      let novo = await api<VeiculoDetalhe>(`/veiculos/${v.id}/ilustracao`, { metodo: "PUT", arquivo });
      if (novo.ilustracao_escolha !== "automatica") {
        novo = await api<VeiculoDetalhe>(`/veiculos/${v.id}`, {
          metodo: "PATCH",
          corpo: { ilustracao_escolha: "automatica" },
        });
      }
      aoMudar(novo);
    }).finally(() => {
      if (entrada.current) entrada.current.value = "";
    });
  }

  return (
    <Secao
      titulo="Imagem enquanto não tem foto"
      acoes={
        <>
          <input
            ref={entrada}
            type="file"
            accept="image/png,image/webp,image/jpeg"
            hidden
            onChange={(e) => enviar(e.target.files)}
          />
          <Botao tom="neutro" pequeno ocupado={ocupado} onClick={() => entrada.current?.click()}>
            {v.ilustracao_url ? "Trocar desenho" : "Enviar desenho próprio"}
          </Botao>
        </>
      }
    >
      <div className="mb-4 empty:hidden">
        <Aviso>{erro}</Aviso>
      </div>
      <p className="mb-4 text-sm text-suave">
        {v.fotos.length > 0
          ? "O site mostra as fotos; isto só aparece se as fotos forem excluídas."
          : "Aparece no site (com o aviso “Ilustração · fotos em breve”) e nas telas até chegar a foto real."}
        {!v.ilustracao_url && " Desenho próprio: PNG ou WebP com fundo transparente."}
      </p>
      <EscolhaIlustracao
        tipo={v.tipo}
        marca={v.marca}
        modelo={v.modelo}
        cor={v.cor}
        valor={v.ilustracao_escolha}
        desenhoUrl={v.ilustracao_url}
        desativado={ocupado}
        aoMudar={(escolha) =>
          executar(async () => {
            aoMudar(
              await api<VeiculoDetalhe>(`/veiculos/${v.id}`, { metodo: "PATCH", corpo: { ilustracao_escolha: escolha } }),
            );
          })
        }
      />
      {v.ilustracao_url && (
        <div className="mt-4">
          <Botao
            tom="perigo"
            pequeno
            ocupado={ocupado}
            onClick={() =>
              executar(async () => {
                aoMudar(await api<VeiculoDetalhe>(`/veiculos/${v.id}/ilustracao`, { metodo: "DELETE" }));
              })
            }
          >
            Tirar desenho próprio
          </Botao>
        </div>
      )}
    </Secao>
  );
}

function Fotos({ v, aoMudar }: { v: VeiculoDetalhe; aoMudar: (v: VeiculoDetalhe) => void }) {
  const pode = usePode();
  const editar = pode("estoque.editar");
  const entrada = useRef<HTMLInputElement>(null);
  const [aberta, setAberta] = useState<number | null>(null);
  const { ocupado, erro, executar } = useAcao();

  function enviar(arquivos: FileList | null) {
    if (!arquivos?.length) return;
    executar(async () => {
      for (const arquivo of Array.from(arquivos)) {
        aoMudar(await api<VeiculoDetalhe>(`/veiculos/${v.id}/fotos`, { arquivo }));
      }
    }).finally(() => {
      if (entrada.current) entrada.current.value = "";
    });
  }

  const foto = v.fotos.find((f) => f.id === aberta);
  return (
    <Secao
      titulo={`Fotos (${v.fotos.length})`}
      acoes={
        editar && (
          <>
            <input
              ref={entrada}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              multiple
              hidden
              onChange={(e) => enviar(e.target.files)}
            />
            <Botao tom="neutro" pequeno ocupado={ocupado} onClick={() => entrada.current?.click()}>
              + Adicionar fotos
            </Botao>
          </>
        )
      }
    >
      <div className="mb-4 empty:hidden">
        <Aviso>{erro}</Aviso>
      </div>
      {v.fotos.length === 0 ? (
        <p className="text-sm text-suave">Nenhuma foto ainda.</p>
      ) : (
        <ul className="grid grid-cols-3 gap-2 sm:grid-cols-4 sm:gap-3 md:grid-cols-5">
          {v.fotos.map((f, i) => (
            <li key={f.id} className="relative">
              <button
                type="button"
                onClick={() => setAberta(f.id)}
                className="block aspect-square w-full overflow-hidden rounded-bloco bg-gelo"
                aria-label={`Abrir foto ${i + 1}`}
              >
                {/* eslint-disable-next-line @next/next/no-img-element -- miniatura já otimizada pela API */}
                <img src={f.miniatura_url} alt="" loading="lazy" className="size-full object-cover" />
              </button>
              {i === 0 && (
                <span className="absolute left-2 top-2">
                  <Etiqueta sobreFoto cor="amarelo">
                    Capa
                  </Etiqueta>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}

      {foto && (
        <Modal titulo="Foto" aoFechar={() => setAberta(null)} largo>
          {/* eslint-disable-next-line @next/next/no-img-element -- foto servida pela API */}
          <img src={foto.url} alt={v.descricao} className="max-h-[65dvh] w-full rounded-bloco object-contain" />
          {editar && (
            <div className="mt-5 flex flex-wrap justify-end gap-2">
              {v.fotos[0]?.id !== foto.id && (
                <Botao
                  tom="neutro"
                  pequeno
                  ocupado={ocupado}
                  onClick={() =>
                    executar(async () => {
                      aoMudar(
                        await api<VeiculoDetalhe>(`/veiculos/${v.id}/fotos/${foto.id}/capa`, { metodo: "POST" }),
                      );
                      setAberta(null);
                    })
                  }
                >
                  Usar como capa
                </Botao>
              )}
              <Botao
                tom="perigo"
                pequeno
                ocupado={ocupado}
                onClick={() =>
                  executar(async () => {
                    aoMudar(await api<VeiculoDetalhe>(`/veiculos/${v.id}/fotos/${foto.id}`, { metodo: "DELETE" }));
                    setAberta(null);
                  })
                }
              >
                Excluir foto
              </Botao>
            </div>
          )}
        </Modal>
      )}
    </Secao>
  );
}

function Custos({ v, aoMudar }: { v: VeiculoDetalhe; aoMudar: (v: VeiculoDetalhe) => void }) {
  const pode = usePode();
  const editar = pode("estoque.editar");
  const [tipo, setTipo] = useState<TipoCusto>("manutencao");
  const [descricao, setDescricao] = useState("");
  const [valor, setValor] = useState("");
  const [dia, setDia] = useState(hojeIso());
  const { ocupado, erro, executar } = useAcao();
  if (v.custos === null) return null;

  function lancar(e: React.FormEvent) {
    e.preventDefault();
    executar(async () => {
      aoMudar(
        await api<VeiculoDetalhe>(`/veiculos/${v.id}/custos`, {
          corpo: { tipo, descricao, valor: valorParaApi(valor), data: dia },
        }),
      );
      setDescricao("");
      setValor("");
    });
  }

  return (
    <Secao titulo="Custos">
      {v.custos.length > 0 && (
        <ul className="lista-pontilhada mb-5">
          {v.custos.map((c) => (
            <li key={c.id} className="flex items-center justify-between gap-3 py-3 text-sm">
              <div className="min-w-0">
                <p className="truncate">{c.descricao}</p>
                <p className="mt-0.5 text-xs text-suave">
                  {TIPO_CUSTO[c.tipo]} · {data(c.data)}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <span className="num font-semibold">{moeda(c.valor)}</span>
                {editar && (
                  <button
                    type="button"
                    aria-label={`Remover custo ${c.descricao}`}
                    disabled={ocupado}
                    onClick={() => {
                      if (!confirm(`Remover o custo "${c.descricao}"?`)) return;
                      executar(async () =>
                        aoMudar(
                          await api<VeiculoDetalhe>(`/veiculos/${v.id}/custos/${c.id}`, { metodo: "DELETE" }),
                        ),
                      );
                    }}
                    className="-mr-2 grid size-11 place-items-center rounded-full text-xl text-suave hover:bg-vermelho/10 hover:text-vermelho lg:size-9"
                  >
                    ×
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}

      <dl className="num space-y-1.5 rounded-bloco bg-gelo px-5 py-4 text-sm">
        <div className="flex justify-between gap-3">
          <dt>Valor de compra</dt>
          <dd>{v.valor_compra === null ? <span className="text-laranja">a informar</span> : moeda(v.valor_compra)}</dd>
        </div>
        <div className="flex justify-between gap-3">
          <dt>Custos</dt>
          <dd>{moeda(v.total_custos)}</dd>
        </div>
        <div className="divisor flex justify-between gap-3 pt-1.5 font-semibold">
          <dt>Investido no veículo</dt>
          <dd>{v.custo_total === null ? "—" : moeda(v.custo_total)}</dd>
        </div>
        {v.venda?.lucro != null ? (
          <>
            <div className="flex justify-between gap-3 font-semibold">
              <dt>Lucro da venda</dt>
              <dd className={Number(v.venda.lucro) < 0 ? "text-vermelho" : "text-verde"}>{moeda(v.venda.lucro)}</dd>
            </div>
            <LinhasImposto imposto={v.venda.imposto} lucro={v.venda.lucro} />
          </>
        ) : (
          v.lucro_previsto !== null && (
            <>
              <div className="flex justify-between gap-3 font-semibold">
                <dt>Lucro previsto (no preço anunciado)</dt>
                <dd className={Number(v.lucro_previsto) < 0 ? "text-vermelho" : "text-verde"}>
                  {moeda(v.lucro_previsto)}
                </dd>
              </div>
              <LinhasImposto imposto={v.imposto_previsto} lucro={v.lucro_previsto} />
            </>
          )
        )}
      </dl>

      {editar && (
        <form onSubmit={lancar} className="divisor mt-6 space-y-4 pt-6">
          <h3 className="text-lg font-semibold">Lançar custo</h3>
          <div className="grid gap-4 sm:grid-cols-2">
            <Selecao
              rotulo="Tipo"
              valor={tipo}
              aoMudar={setTipo}
              opcoes={(Object.keys(TIPO_CUSTO) as TipoCusto[]).map((t) => ({ valor: t, rotulo: TIPO_CUSTO[t] }))}
            />
            <Campo
              rotulo="Descrição"
              placeholder="Ex.: troca de óleo"
              required
              maxLength={200}
              value={descricao}
              onChange={(e) => setDescricao(e.target.value)}
            />
            <CampoValor rotulo="Valor" valor={valor} aoMudar={setValor} required />
            <Campo
              rotulo="Data"
              type="date"
              required
              max={hojeIso()}
              value={dia}
              onChange={(e) => setDia(e.target.value)}
            />
          </div>
          <Aviso>{erro}</Aviso>
          <Botao type="submit" tom="neutro" ocupado={ocupado}>
            Lançar custo
          </Botao>
        </form>
      )}
    </Secao>
  );
}

const SINAL = { verde: "Nada consta", amarelo: "Ponto de atenção", vermelho: "Restrição encontrada" } as const;
const COR_ITEM = { ok: "bg-verde", atencao: "bg-amarelo-escuro", alerta: "bg-vermelho" } as const;

function Procedencia({ v }: { v: VeiculoDetalhe }) {
  const pode = usePode();
  const { data: laudos } = useSWR<Laudo[]>(`/veiculos/${v.id}/laudos`, buscar);
  const ultimo = laudos?.[0];
  return (
    <Secao
      titulo="Procedência"
      acoes={
        pode("procedencia.consultar") &&
        v.placa && (
          <Link href={`/procedencia?placa=${v.placa}`} className={classeBotao("neutro", true)}>
            {ultimo ? "Consultar de novo" : "Consultar pela placa"}
          </Link>
        )
      }
    >
      {!laudos ? (
        <Carregando />
      ) : !ultimo ? (
        <p className="text-sm text-suave">
          {v.placa ? "Nenhuma consulta feita para esta placa." : "Cadastre a placa para consultar a procedência."}
        </p>
      ) : (
        <>
          <div className="flex items-center gap-3">
            <Semaforo cor={ultimo.semaforo} deitado tamanho="1.1rem" />
            <p>
              <b className="font-semibold">{SINAL[ultimo.semaforo]}</b>
              <span className="text-sm text-suave">
                {" "}
                · {data(ultimo.criado_em)}
                {ultimo.consultado_por && ` · ${ultimo.consultado_por}`}
              </span>
              {ultimo.ilustrativo && (
                <span className="ml-2">
                  <Etiqueta cor="amarelo">Ilustrativo</Etiqueta>
                </span>
              )}
            </p>
          </div>
          <ul className="lista-pontilhada mt-4 text-sm">
            {ultimo.itens.map((item) => (
              <li key={item.chave} className="flex items-start gap-3 py-3">
                <i aria-hidden className={`mt-1.5 size-2.5 shrink-0 rounded-full ${COR_ITEM[item.situacao]}`} />
                <span>
                  <b className="font-semibold">{item.titulo}</b>
                  <span className="mt-0.5 block text-suave">{item.detalhe}</span>
                </span>
              </li>
            ))}
          </ul>
          {laudos.length > 1 && (
            <p className="mt-3 text-xs text-suave">{laudos.length} consultas guardadas para este veículo.</p>
          )}
        </>
      )}
    </Secao>
  );
}

/** Veículo que entrou sem o valor de compra: pode ir à venda (site sem preço), mas não é vendido até alguém informar. */
function AvisoFaltaCompra({ v, aoEditar }: { v: VeiculoDetalhe; aoEditar?: () => void }) {
  if (!v.falta_valor_compra) return null;
  return (
    <div
      role="status"
      className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 rounded-bloco bg-amarelo/25 px-5 py-4 text-sm"
    >
      <p className="min-w-0 flex-1 basis-64">
        Falta o valor de compra. Sem ele o veículo não pode ser vendido (o lucro sai dele).
      </p>
      {aoEditar && (
        <Botao tom="secundario" pequeno onClick={aoEditar}>
          Informar valores
        </Botao>
      )}
    </div>
  );
}

/** "Mostrar preço no site": liga e desliga na hora (quem edita o estoque). */
function PrecoNoSite({ v, editar, aoMudar }: { v: VeiculoDetalhe; editar: boolean; aoMudar: (v: VeiculoDetalhe) => void }) {
  const { ocupado, erro, executar } = useAcao();
  const texto = v.mostrar_preco ? "O site mostra o preço" : "O site mostra “Quer saber mais?” no lugar do preço";
  if (!editar) return <p className="mt-1 text-xs text-suave">{texto}</p>;
  return (
    <div className="mt-2">
      <label className="flex items-center gap-2.5 text-sm">
        <input
          type="checkbox"
          checked={v.mostrar_preco}
          disabled={ocupado}
          onChange={(e) => {
            const mostrar = e.target.checked;
            executar(async () =>
              aoMudar(await api<VeiculoDetalhe>(`/veiculos/${v.id}`, { metodo: "PATCH", corpo: { mostrar_preco: mostrar } })),
            );
          }}
          className="size-4 accent-azul"
        />
        <span className="font-semibold">Mostrar preço no site</span>
      </label>
      {!v.mostrar_preco && <p className="mt-0.5 pl-[26px] text-xs text-suave">Desligado: o site mostra “Quer saber mais?”.</p>}
      <Aviso>{erro}</Aviso>
    </div>
  );
}

/**
 * Pôr à venda sem laudo é permitido (a loja pode estar sem crédito no provedor), mas o veículo
 * vai para o site sem laudo: a tela avisa e oferece o atalho para consultar.
 */
function AvisoSemLaudo({ v }: { v: VeiculoDetalhe }) {
  const pode = usePode();
  if (v.situacao !== "a_venda" || v.laudo_valido) return null;
  return (
    <div
      role="status"
      className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 rounded-bloco bg-amarelo/25 px-5 py-4 text-sm"
    >
      <p className="min-w-0 flex-1 basis-64">
        Este veículo ainda não tem laudo de procedência. Ele vai para o site sem laudo.
      </p>
      {pode("procedencia.consultar") &&
        (v.placa ? (
          <Link href={`/procedencia?placa=${v.placa}`} className={`${classeBotao("secundario", true)} shrink-0`}>
            Consultar pela placa
          </Link>
        ) : (
          <span className="text-suave">Cadastre a placa para consultar.</span>
        ))}
    </div>
  );
}

/** Valor FIPE guardado no cadastro e a diferença para o preço (e para a compra, com custos.ver). */
function AvaliacaoFipe({ v }: { v: VeiculoDetalhe }) {
  if (!v.fipe_valor) return null;
  const linhas = [
    { rotulo: "Preço de venda", dif: diferencaFipe(v.preco_venda, v.fipe_valor) },
    { rotulo: "Valor de compra", dif: diferencaFipe(v.valor_compra, v.fipe_valor) },
  ].filter((l) => l.dif !== null);
  return (
    <div className="mt-6 rounded-bloco bg-gelo px-5 py-4 text-sm">
      <p className="flex flex-wrap items-baseline justify-between gap-x-3">
        <span className="sobre text-suave">
          Tabela FIPE{v.fipe_referencia ? ` · ${v.fipe_referencia}` : ""}
        </span>
        <b className="num text-lg font-semibold">{moeda(v.fipe_valor)}</b>
      </p>
      {v.fipe_descricao && (
        <p className="mt-0.5 text-xs text-suave">
          {v.fipe_descricao}
          {v.fipe_codigo && ` · código ${v.fipe_codigo}`}
        </p>
      )}
      {linhas.length > 0 && (
        <ul className="num divisor mt-3 space-y-1 pt-3">
          {linhas.map((l) => (
            <li key={l.rotulo} className="flex flex-wrap justify-between gap-x-3">
              <span className="text-suave">{l.rotulo}</span>
              <b className="font-semibold">{l.dif!.texto}</b>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Visitas ao anúncio do site e cliques no WhatsApp (contagem sem dado de quem visitou). */
function ProcuraNoSite({ v }: { v: VeiculoDetalhe }) {
  const { data, error } = useSWR<ProcuraVeiculo>(`/procura/veiculos/${v.id}`, buscar);
  const origens = (n: ProcuraVeiculo["recente"]) =>
    [
      n.cliques_cartao && `${numero(n.cliques_cartao)} no cartão da vitrine`,
      n.cliques_pagina && `${numero(n.cliques_pagina)} na página do veículo`,
      n.cliques_proposta && `${numero(n.cliques_proposta)} em propostas`,
    ]
      .filter(Boolean)
      .join(" · ");
  return (
    <Secao titulo="Procura no site">
      {error ? (
        <Aviso>{mensagemDe(error)}</Aviso>
      ) : !data ? (
        <Carregando />
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-3">
            {(
              [
                ["Visualizações", data.recente.visualizacoes, data.total.visualizacoes],
                ["Cliques no WhatsApp", data.recente.cliques, data.total.cliques],
              ] as const
            ).map(([rotulo, recente, total]) => (
              <div key={rotulo} className="rounded-bloco bg-gelo px-4 py-4 sm:px-5">
                <dt className="sobre text-suave">{rotulo}</dt>
                <dd className="mt-1.5">
                  <span className="num text-2xl font-semibold">{numero(recente)}</span>
                  <span className="mt-0.5 block text-xs text-suave">
                    últimos {data.dias} dias · {numero(total)} no total
                  </span>
                </dd>
              </div>
            ))}
          </dl>
          {origens(data.recente) && (
            <p className="mt-4 text-xs text-suave">Cliques nos últimos {data.dias} dias: {origens(data.recente)}.</p>
          )}
          {data.total.visualizacoes === 0 && data.total.cliques === 0 && (
            <p className="mt-4 text-xs text-suave">
              {v.situacao === "a_venda"
                ? "Ninguém abriu o anúncio no site ainda."
                : "O veículo só aparece no site enquanto está à venda."}
            </p>
          )}
        </>
      )}
    </Secao>
  );
}

function Veiculo() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const pode = usePode();
  const { data: v, error, mutate } = useSWR<VeiculoDetalhe>(`/veiculos/${id}`, buscar);
  const verHistorico = pode("historico.veiculo_ver");
  const { data: eventos, mutate: recarregarHistorico } = useSWR<Evento[]>(
    verHistorico ? `/veiculos/${id}/historico` : null,
    buscar,
  );
  const [editando, setEditando] = useState(false);
  const situacao = useAcao();
  const exclusao = useAcao();
  // Confirmação na própria tela (o confirm() do navegador some em alguns navegadores de app)
  const [confirmarExclusao, setConfirmarExclusao] = useState(false);

  if (error) {
    return (
      <Aviso>
        {error instanceof ErroApi && error.status === 404 ? "Veículo não encontrado." : mensagemDe(error)}
      </Aviso>
    );
  }
  if (!v) return <Carregando />;

  const atualizar = (novo: VeiculoDetalhe) => {
    mutate(novo, { revalidate: false });
    recarregarHistorico();
  };
  const editar = pode("estoque.editar");
  const etapas = v.venda ? SITUACOES_VENDIDO : SITUACOES_ESTOQUE;

  function mudarSituacao(nova: Situacao) {
    situacao.executar(async () =>
      atualizar(await api<VeiculoDetalhe>(`/veiculos/${v!.id}`, { metodo: "PATCH", corpo: { situacao: nova } })),
    );
  }

  function excluir() {
    exclusao.executar(async () => {
      const junto = v!.vendas_canceladas ? "?com_vendas_canceladas=true" : "";
      await api(`/veiculos/${v!.id}${junto}`, { metodo: "DELETE" });
      router.replace("/estoque");
    });
  }

  return (
    <>
      <Link href="/estoque" className={`${classeBotao("fantasma", true)} -ml-4 mb-3`}>
        ‹ Estoque
      </Link>
      <div className="mb-8 flex flex-wrap items-end justify-between gap-x-4 gap-y-5 lg:mb-10">
        <div className="min-w-0">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <Etiqueta cor={COR_SITUACAO[v.situacao]}>{SITUACAO[v.situacao]}</Etiqueta>
            {v.importado ? (
              <Etiqueta cor="azul">Importado do Asaas</Etiqueta>
            ) : (
              <span className="text-xs text-suave">
                há {v.dias_na_situacao} {v.dias_na_situacao === 1 ? "dia" : "dias"} nesta etapa
              </span>
            )}
          </div>
          <h1 className="titulo-display text-[32px] sm:text-[40px] lg:text-5xl">
            {v.marca} {v.modelo}
          </h1>
          {!v.importado && (
            <p className="num mt-2 text-2xl font-semibold text-azul">
              {v.preco_venda ? moeda(v.preco_venda) : "Sem preço de venda"}
            </p>
          )}
          {!v.venda && <PrecoNoSite v={v} editar={editar} aoMudar={atualizar} />}
        </div>
        <div className="flex flex-wrap gap-2">
          {editar && (
            <Botao tom="secundario" onClick={() => setEditando(true)}>
              Editar
            </Botao>
          )}
          {v.situacao === "a_venda" && pode("vendas.registrar") && (
            <Botao tom="amarelo" onClick={() => router.push(`/vendas/nova?veiculo=${v.id}`)}>
              Vender
            </Botao>
          )}
        </div>
      </div>

      <div className="space-y-5 lg:space-y-6">
        {v.venda?.importada && (
          <Cartao className="pad-cartao border-azul/30 bg-azul/5">
            <p className="text-sm leading-relaxed">
              <b className="font-semibold">Venda importada do Asaas</b> (carnê de antes do sistema) para{" "}
              {v.venda.cliente.nome}: <b className="num font-semibold">{moeda(v.venda.valor)}</b> no carnê.{" "}
              <Link href={`/vendas?venda=${v.venda.id}`} className="font-semibold text-azul hover:underline">
                Ver a venda
              </Link>
            </p>
            <p className="mt-2 text-sm text-suave">
              O veículo saiu da descrição da cobrança no Asaas: confira e corrija em “Editar”. Só a cobrança é
              acompanhada aqui; não entra no estoque, no faturamento, no lucro nem nas comissões.
            </p>
          </Cartao>
        )}
        {v.venda && !v.venda.importada && (
          <Cartao className="pad-cartao border-verde/30 bg-verde/5">
            <p className="text-sm leading-relaxed">
              <b className="font-semibold">Vendido em {data(v.venda.data_venda)}</b> para {v.venda.cliente.nome} por{" "}
              <b className="num font-semibold">{moeda(v.venda.valor)}</b> ({FORMA[v.venda.forma].toLowerCase()}).{" "}
              <Link href="/vendas" className="font-semibold text-azul hover:underline">
                Ver vendas
              </Link>
            </p>
            <VendedorEComissao
              venda={v.venda}
              veiculo={`${v.marca} ${v.modelo}`}
              aoMudar={() => Promise.all([mutate(), recarregarHistorico()])}
            />
            <div className="mt-4">
              <DocumentosDaVenda vendaId={v.venda.id} />
            </div>
          </Cartao>
        )}
        {v.troca_da_venda && (
          <Aviso tom="info">Entrou no estoque na troca da venda nº {v.troca_da_venda}.</Aviso>
        )}

        {v.venda?.forma === "parcelado_loja" && pode("cobranca.ver") && <ParcelasDaVenda vendaId={v.venda.id} />}

        {editar && !v.importado && (
          <Secao titulo="Etapa do veículo">
            <div className="flex flex-wrap gap-2">
              {etapas.map((s) => (
                <button
                  key={s}
                  type="button"
                  disabled={situacao.ocupado || s === v.situacao || s === "vendido"}
                  aria-pressed={s === v.situacao}
                  onClick={() => mudarSituacao(s)}
                  className={`min-h-11 rounded-full border-[1.5px] px-4 text-sm font-medium transition-colors lg:min-h-10 ${
                    s === v.situacao
                      ? "border-tinta bg-tinta text-white"
                      : "border-tinta/45 bg-white hover:border-tinta disabled:opacity-50 disabled:hover:border-tinta/45"
                  }`}
                >
                  {SITUACAO[s]}
                </button>
              ))}
            </div>
            <div className="mt-4 space-y-3 empty:hidden">
              <Aviso>{situacao.erro}</Aviso>
              <AvisoFaltaCompra v={v} aoEditar={editar ? () => setEditando(true) : undefined} />
              <AvisoSemLaudo v={v} />
            </div>
          </Secao>
        )}

        {pode("quadro.ver") && !v.importado && (
          <LinhaDoVeiculo
            v={v}
            aoMudarVeiculo={() => {
              mutate();
              recarregarHistorico();
            }}
          />
        )}

        <Fotos v={v} aoMudar={atualizar} />
        <Ilustracao v={v} aoMudar={atualizar} />

        <Secao titulo="Dados do veículo">
          <dl className="grid grid-cols-2 gap-x-4 gap-y-5 sm:grid-cols-4">
            <Dado rotulo="Tipo">{TIPO[v.tipo]}</Dado>
            <Dado rotulo="Ano">
              {v.ano_fabricacao ?? "—"}/{v.ano_modelo ?? "—"}
            </Dado>
            <Dado rotulo="Cor">{v.cor ?? "—"}</Dado>
            <Dado rotulo="Km">{numero(v.km)}</Dado>
            <Dado rotulo="Placa">{placa(v.placa)}</Dado>
            <Dado rotulo="Chassi">{v.chassi ?? "—"}</Dado>
            <Dado rotulo="RENAVAM">{v.renavam ?? "—"}</Dado>
            <Dado rotulo="Data da compra">{data(v.data_compra)}</Dado>
          </dl>
          {v.observacoes && <p className="divisor mt-5 whitespace-pre-line pt-4 text-sm text-suave">{v.observacoes}</p>}
          <AvaliacaoFipe v={v} />
        </Secao>

        <Procedencia v={v} />

        {pode("interessados.ver") && !v.importado && <InteressadosDoVeiculo v={v} />}

        {pode("documentos.veiculo") && <Documentos dono="veiculos" id={v.id} podeEditar />}

        {/* veículo de venda importada do Asaas: sem site, sem custos (não se sabe a compra) */}
        {!v.importado && <ProcuraNoSite v={v} />}

        {!v.importado && <Custos v={v} aoMudar={atualizar} />}

        {verHistorico && (
          <Secao titulo="Histórico do veículo">
            {!eventos ? <Carregando /> : <ListaEventos eventos={eventos} />}
          </Secao>
        )}

        {pode("usuarios.gerir") && !v.venda && (
          <div className="pt-2 text-right">
            <Botao tom="perigo" pequeno onClick={() => setConfirmarExclusao(true)}>
              Excluir veículo
            </Botao>
          </div>
        )}
      </div>

      {confirmarExclusao && (
        <Modal titulo="Excluir veículo?" aoFechar={() => setConfirmarExclusao(false)}>
          <div className="space-y-4">
            {v.exclusao_bloqueada ? (
              <Aviso>{v.exclusao_bloqueada}</Aviso>
            ) : (
              <>
                <p className="text-sm leading-relaxed">
                  <b className="font-semibold">{v.descricao}</b> sai do estoque e do site, com as fotos, os custos e os
                  documentos anexados. Não dá para desfazer (fica só o registro no Histórico).
                </p>
                {!!v.vendas_canceladas && (
                  <Aviso tom="info">
                    {v.vendas_canceladas === 1
                      ? "Este veículo teve uma venda cancelada. Ela sai junto, com os documentos dela."
                      : `Este veículo teve ${v.vendas_canceladas} vendas canceladas. Elas saem junto, com os documentos delas.`}{" "}
                    O comprador continua em Clientes.
                  </Aviso>
                )}
              </>
            )}
            {/* O motivo de não excluir aparece aqui, junto do botão. */}
            <Aviso>{exclusao.erro}</Aviso>
            <div className="flex flex-wrap justify-end gap-2">
              <Botao tom="neutro" onClick={() => setConfirmarExclusao(false)}>
                {v.exclusao_bloqueada ? "Fechar" : "Cancelar"}
              </Botao>
              {!v.exclusao_bloqueada && (
                <Botao tom="perigo" onClick={excluir} ocupado={exclusao.ocupado}>
                  Excluir de vez
                </Botao>
              )}
            </div>
          </div>
        </Modal>
      )}
      {editando && (
        <Modal titulo="Editar veículo" aoFechar={() => setEditando(false)} largo>
          <FormVeiculo
            veiculo={v}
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
    <Exigir permissao="estoque.ver">
      <Veiculo />
    </Exigir>
  );
}
