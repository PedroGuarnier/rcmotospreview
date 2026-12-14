"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import useSWR from "swr";
import { Exigir, usePode } from "@/components/Sessao";
import { DocumentosDaVenda, PartesDaVenda } from "@/components/venda/Documentos";
import {
  CamposDevolucao,
  DEVOLUCAO_VAZIA,
  DevolucaoDaVenda,
  EntregaDaVenda,
  contaDevolucao,
  devolucaoParaApi,
  temDevolucao,
} from "@/components/venda/EntregaDevolucao";
import {
  Aviso,
  BOTOES_RODAPE,
  Botao,
  Campo,
  Carregando,
  Cartao,
  Chip,
  Etiqueta,
  Modal,
  RODAPE_MODAL,
  Resumo,
  SeletorMes,
  Titulo,
  Vazio,
  useAcao,
} from "@/components/ui";
import { Numero } from "@/components/gestao/visual";
import { api, buscar, mensagemDe } from "@/lib/api";
import {
  FORMA,
  STATUS_COBRANCA,
  cpfCnpj,
  data,
  mesAtual,
  mesLongo,
  mesVizinho,
  moeda,
  numero,
  percentual,
  placa,
  regraDescrita,
  telefone,
} from "@/lib/formato";
import type { Venda, VendaAnterior } from "@/lib/tipos";

function Linha({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 py-2.5">
      <dt className="text-suave">{rotulo}</dt>
      <dd className="num text-right font-medium">{children}</dd>
    </div>
  );
}

function DetalheVenda({
  venda,
  aoFechar,
  aoAtualizar,
}: {
  venda: Venda;
  aoFechar: () => void;
  /** a venda mudou (entrega, cancelamento, devolução): atualiza a janela e a lista */
  aoAtualizar: (v: Venda) => void;
}) {
  const pode = usePode();
  const [cancelando, setCancelando] = useState(false);
  const [motivo, setMotivo] = useState("");
  const [devolucao, setDevolucao] = useState(DEVOLUCAO_VAZIA);
  const [aviso, setAviso] = useState("");
  const { ocupado, erro, executar } = useAcao();

  function cancelar(e: React.FormEvent) {
    e.preventDefault();
    // dados da devolução: opcionais no ato (dá para informar depois, na venda cancelada)
    const dadosDevolucao = temDevolucao(devolucao) ? devolucaoParaApi(devolucao) : null;
    executar(async () => {
      if (typeof dadosDevolucao === "string") throw new Error(dadosDevolucao);
      if (dadosDevolucao && contaDevolucao(devolucao, venda.valor_pago) && !devolucao.confirmar)
        throw new Error("A conta da devolução não fecha com o que o comprador pagou: confira ou confirme a diferença.");
      const cancelada = await api<Venda>(`/vendas/${venda.id}/cancelar`, {
        corpo: { motivo, devolucao: dadosDevolucao },
      });
      setAviso(cancelada.aviso ?? "");
      setCancelando(false);
      aoAtualizar(cancelada);
    });
  }

  return (
    <Modal titulo={`Venda nº ${venda.id}`} aoFechar={aoFechar}>
      {venda.importada && (
        <div className="mb-4 space-y-2">
          <Etiqueta cor="azul">Importada do Asaas</Etiqueta>
          <p className="text-sm text-suave">
            Carnê de antes do sistema, trazido do Asaas: só a cobrança é acompanhada aqui (parcelas, régua, acordos).
            Não entra no faturamento, no lucro nem nas comissões, e não tem documentos, entrega ou cancelamento por
            aqui. Mudanças no carnê, direto no Asaas.
          </p>
        </div>
      )}
      <dl className="lista-pontilhada text-sm">
        <Linha rotulo="Veículo">
          <Link href={`/estoque/${venda.veiculo.id}`} className="text-azul hover:underline">
            {venda.veiculo.descricao}
          </Link>
        </Linha>
        <Linha rotulo="Data">{data(venda.data_venda)}</Linha>
        <Linha rotulo="Comprador">{venda.cliente.nome}</Linha>
        {venda.cliente.telefone && <Linha rotulo="WhatsApp">{telefone(venda.cliente.telefone)}</Linha>}
        {venda.cliente.cpf_cnpj && <Linha rotulo="CPF/CNPJ">{cpfCnpj(venda.cliente.cpf_cnpj)}</Linha>}
        <Linha rotulo={venda.importada ? "Importada por" : "Vendedor"}>{venda.vendedor.nome}</Linha>
        <Linha rotulo="Valor">{moeda(venda.valor)}</Linha>
        {venda.preco_anunciado && Number(venda.preco_anunciado) !== Number(venda.valor) && (
          <Linha rotulo="Anunciado por">{moeda(venda.preco_anunciado)}</Linha>
        )}
        <Linha rotulo="Forma">
          {FORMA[venda.forma]}
          {venda.banco && ` · ${venda.banco}`}
        </Linha>
        {venda.pagamentos && venda.pagamentos.length > 0 ? (
          <div className="py-2.5">
            <dt className="mb-1.5 text-suave">Pagamento</dt>
            <dd>
              <PartesDaVenda pagamentos={venda.pagamentos} />
            </dd>
          </div>
        ) : (
          <>
            {venda.entrada && <Linha rotulo="Entrada">{moeda(venda.entrada)}</Linha>}
            {venda.numero_parcelas && (
              <Linha rotulo="Parcelas">
                {venda.numero_parcelas}× {moeda(venda.valor_parcela)} · 1º venc. {data(venda.primeiro_vencimento)}
              </Linha>
            )}
          </>
        )}
        {venda.cobranca && (
          <Linha rotulo="Carnê">
            <Link href={`/estoque/${venda.veiculo.id}#parcelas`} className="text-azul hover:underline">
              {venda.cobranca.ilustrativa ? "Ilustrativo" : STATUS_COBRANCA[venda.cobranca.status]} ·{" "}
              {venda.cobranca.pagas}/{venda.cobranca.parcelas} pagas
              {venda.cobranca.em_atraso > 0 && ` · ${venda.cobranca.em_atraso} em atraso`}
            </Link>
          </Linha>
        )}
        {venda.lucro !== null && (
          <>
            <Linha rotulo="Compra + custos">
              {moeda(Number(venda.valor_compra) + Number(venda.total_custos))}
            </Linha>
            <Linha rotulo="Lucro">
              <span className={Number(venda.lucro) < 0 ? "text-vermelho" : "text-verde"}>{moeda(venda.lucro)}</span>
            </Linha>
            {Number(venda.imposto) > 0 && (
              <>
                <Linha rotulo={`Imposto estimado (${percentual(venda.imposto_aliquota ?? 0)} da margem)`}>
                  {moeda(venda.imposto)}
                </Linha>
                <Linha rotulo="Lucro líquido">
                  <span className={Number(venda.lucro_liquido) < 0 ? "text-vermelho" : "text-verde"}>
                    {moeda(venda.lucro_liquido)}
                  </span>
                </Linha>
              </>
            )}
          </>
        )}
        {venda.comissao && (
          <Linha rotulo="Comissão">
            {moeda(venda.comissao.valor)}{" "}
            <span className="font-normal text-suave">
              ({regraDescrita(venda.comissao.regra, venda.comissao.regra_valor)})
            </span>
          </Linha>
        )}
        {venda.observacoes && <Linha rotulo="Observações">{venda.observacoes}</Linha>}
        {venda.status === "cancelada" && (
          <Linha rotulo="Cancelada">{venda.motivo_cancelamento ?? "—"}</Linha>
        )}
      </dl>

      {!venda.importada && (
        <div className="divisor mt-3 pt-4">
          <EntregaDaVenda venda={venda} aoAtualizar={aoAtualizar} />
        </div>
      )}
      {venda.status === "cancelada" && (
        <div className="divisor mt-4 pt-4">
          <DevolucaoDaVenda venda={venda} aoAtualizar={aoAtualizar} />
        </div>
      )}

      {!venda.importada && (
      <div className="divisor mt-5 pt-5">
        <p className="mb-3 text-base font-semibold">Documentos</p>
        {aviso && (
          <div className="mb-3">
            <Aviso tom="info">{aviso}</Aviso>
          </div>
        )}
        <DocumentosDaVenda
          vendaId={venda.id}
          pagamentos={venda.pagamentos}
          cancelada={venda.status === "cancelada"}
          temGarantia={venda.tem_garantia}
        />
      </div>
      )}

      {venda.status === "ativa" && !venda.importada && pode("vendas.cancelar") && (
        <div className="divisor mt-5 pt-5">
          {cancelando ? (
            <form onSubmit={cancelar} className="space-y-4">
              <Campo
                rotulo="Motivo do cancelamento"
                required
                autoFocus
                maxLength={300}
                value={motivo}
                onChange={(e) => setMotivo(e.target.value)}
                dica={
                  venda.pagamentos?.some((p) => p.tipo === "troca" && p.veiculo_troca_id)
                    ? "O veículo volta para “à venda”, a comissão é cancelada e o veículo da troca sai do estoque (se ninguém mexeu nele)."
                    : "O veículo volta para “à venda” e a comissão é cancelada."
                }
              />
              <details className="group rounded-bloco bg-gelo px-4 py-1 sm:px-5">
                <Resumo>Dados da devolução (opcional)</Resumo>
                <div className="space-y-4 pb-4 pt-2">
                  <p className="text-sm text-suave">
                    Para o termo de devolução. Dá para preencher agora ou depois, na venda cancelada. Nada é estornado no
                    Asaas: o termo só registra o que a loja devolveu.
                  </p>
                  <CamposDevolucao valor={devolucao} aoMudar={setDevolucao} venda={venda} />
                </div>
              </details>
              <div className={`${RODAPE_MODAL} space-y-3`}>
                <Aviso>{erro}</Aviso>
                <div className={BOTOES_RODAPE}>
                  <Botao tom="neutro" onClick={() => setCancelando(false)}>
                    Voltar
                  </Botao>
                  <Botao tom="perigo" type="submit" ocupado={ocupado}>
                    Cancelar a venda
                  </Botao>
                </div>
              </div>
            </form>
          ) : (
            <Botao tom="perigo" pequeno onClick={() => setCancelando(true)}>
              Cancelar venda…
            </Botao>
          )}
        </div>
      )}
    </Modal>
  );
}

export default function Vendas() {
  return (
    <Exigir permissao={["vendas.ver_todas", "vendas.acompanhar"]}>
      <ListaDeVendas />
    </Exigir>
  );
}

type Item =
  | { tipo: "sistema"; chave: string; data: string; venda: Venda }
  | { tipo: "anterior"; chave: string; data: string; anterior: VendaAnterior };

/** "2026-12-03" → "2026-12" */
const mesDe = (dia: string) => dia.slice(0, 7);

function LinhaAnterior({ a, aoAbrir }: { a: VendaAnterior; aoAbrir: (vendaId: number) => void }) {
  const conteudo = (
    <>
      <span className="min-w-0">
        <span className="block truncate font-semibold">{a.veiculo}</span>
        <span className="mt-0.5 block truncate text-sm text-suave">
          {a.data_aproximada ? `por volta de ${data(a.data_venda)}` : data(a.data_venda)} · {a.comprador}
          {a.placa && ` · ${placa(a.placa)}`}
        </span>
      </span>
      <span className="flex shrink-0 flex-col items-end gap-1 text-right">
        <span className="flex flex-wrap justify-end gap-1.5">
          {a.origem === "bndv" && <Etiqueta cor="cinza">BNDV</Etiqueta>}
          {a.venda_id !== null && <Etiqueta cor="azul">Carnê do Asaas</Etiqueta>}
        </span>
        {a.carne && (
          <span className="text-xs text-suave">
            {a.carne.pagas}/{a.carne.parcelas} pagas
            {a.carne.em_atraso > 0 && <span className="text-vermelho"> · {a.carne.em_atraso} em atraso</span>}
          </span>
        )}
      </span>
    </>
  );
  const classe =
    "flex w-full items-center justify-between gap-4 rounded-bloco px-3 py-4 text-left transition-colors sm:px-4";
  if (a.venda_id !== null)
    return (
      <button type="button" onClick={() => aoAbrir(a.venda_id!)} className={`${classe} hover:bg-gelo`}>
        {conteudo}
      </button>
    );
  if (a.cliente_id !== null)
    return (
      <Link href={`/clientes/${a.cliente_id}`} className={`${classe} hover:bg-gelo`}>
        {conteudo}
      </Link>
    );
  return <div className={classe}>{conteudo}</div>;
}

function ListaDeVendas() {
  const pode = usePode();
  const [mes, setMes] = useState(mesAtual());
  const [todosOsMeses, setTodosOsMeses] = useState(false);
  const [canceladas, setCanceladas] = useState(false);
  const [verAnteriores, setVerAnteriores] = useState(true);
  const [aberta, setAberta] = useState<Venda | null>(null);
  const [erroAbrir, setErroAbrir] = useState("");
  const filtroMes = todosOsMeses ? "" : `mes=${mes}`;
  const { data: vendas, error, mutate } = useSWR<Venda[]>(
    `/vendas?${filtroMes}${canceladas ? "&incluir_canceladas=true" : ""}`,
    buscar,
    { keepPreviousData: true },
  );
  // de antes do sistema (BNDV e carnês do Asaas): só para quem vê todas as vendas
  const veAnteriores = pode("vendas.ver_todas");
  const { data: anteriores } = useSWR<VendaAnterior[]>(
    veAnteriores ? `/vendas/anteriores?${filtroMes}` : null,
    buscar,
    { keepPreviousData: true },
  );

  // ?venda=ID (link dos documentos: "informar a entrega/devolução na venda") abre a venda direto
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("venda");
    if (!id || !/^\d+$/.test(id)) return;
    api<Venda>(`/vendas/${id}`)
      .then(setAberta)
      .catch(() => null);
  }, []);

  function fechar() {
    setAberta(null);
    if (window.location.search.includes("venda=")) window.history.replaceState(null, "", "/vendas");
  }

  function abrirCarne(vendaId: number) {
    setErroAbrir("");
    api<Venda>(`/vendas/${vendaId}`)
      .then(setAberta)
      .catch((e) => setErroAbrir(mensagemDe(e)));
  }

  const ativas = vendas?.filter((v) => v.status === "ativa") ?? [];
  const total = ativas.reduce((soma, v) => soma + Number(v.valor), 0);
  const verLucro = pode("custos.ver");
  const lucro = ativas.reduce((soma, v) => soma + Number(v.lucro ?? 0), 0);
  const imposto = ativas.reduce((soma, v) => soma + Number(v.imposto ?? 0), 0);
  const listaAnteriores = verAnteriores ? (anteriores ?? []) : [];
  const nAnteriores = anteriores?.length ?? 0;

  const itens: Item[] = [
    ...(vendas ?? []).map((v): Item => ({ tipo: "sistema", chave: `s-${v.id}`, data: v.data_venda, venda: v })),
    ...listaAnteriores.map((a): Item => ({ tipo: "anterior", chave: a.chave, data: a.data_venda, anterior: a })),
  ].sort((x, y) => (x.data === y.data ? y.chave.localeCompare(x.chave) : y.data.localeCompare(x.data)));
  // em "todos os meses", a lista vem separada por mês
  const grupos: { mes: string; itens: Item[] }[] = [];
  for (const item of itens) {
    const m = mesDe(item.data);
    if (grupos.at(-1)?.mes !== m) grupos.push({ mes: m, itens: [] });
    grupos.at(-1)!.itens.push(item);
  }
  const periodo = todosOsMeses ? "todos os meses" : mesLongo(mes);

  return (
    <>
      <Titulo
        sobre={pode("vendas.ver_todas") ? "Todas as vendas" : "Suas vendas"}
        acoes={
          todosOsMeses ? undefined : (
            <SeletorMes
              rotulo={mesLongo(mes)}
              aoAnterior={() => setMes(mesVizinho(mes, -1))}
              aoProximo={() => setMes(mesVizinho(mes, 1))}
              podeAvancar={mes < mesAtual()}
            />
          )
        }
      >
        Vendas
      </Titulo>

      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!vendas && !error && <Carregando />}
      {vendas && (
        <>
          <div
            className={`grid grid-cols-2 gap-3 sm:gap-4 ${verLucro && imposto > 0 ? "xl:grid-cols-4" : "lg:max-w-3xl"}`}
          >
            <Numero
              destaque
              rotulo={ativas.length === 1 ? "1 venda no sistema" : `${ativas.length} vendas no sistema`}
              valor={moeda(total)}
              className={verLucro || nAnteriores > 0 ? "" : "col-span-2 sm:col-span-1"}
            />
            {verLucro && (
              <Numero rotulo="Lucro" valor={moeda(lucro)} cor={lucro < 0 ? "text-vermelho" : "text-verde"} />
            )}
            {verLucro && imposto > 0 && (
              <>
                <Numero rotulo="Imposto estimado" valor={moeda(imposto)} />
                <Numero
                  rotulo="Líquido"
                  valor={moeda(lucro - imposto)}
                  cor={lucro - imposto < 0 ? "text-vermelho" : "text-verde"}
                />
              </>
            )}
            {!verLucro && nAnteriores > 0 && (
              <Numero rotulo="Antes do sistema" valor={numero(nAnteriores)} detalhe="BNDV e Asaas, sem valores" />
            )}
          </div>
          {verLucro && nAnteriores > 0 && (
            <p className="mt-3 text-sm text-suave">
              + {numero(nAnteriores)} {nAnteriores === 1 ? "venda" : "vendas"} de antes do sistema (BNDV e carnês do
              Asaas) em {periodo}: aparecem na lista, mas não entram nos totais.
            </p>
          )}

          <div className="mb-3 mt-4 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-2">
              <Chip ativo={todosOsMeses} onClick={() => setTodosOsMeses((t) => !t)}>
                Todos os meses
              </Chip>
              {veAnteriores && (
                <Chip ativo={verAnteriores} onClick={() => setVerAnteriores((v) => !v)}>
                  Antes do sistema
                </Chip>
              )}
            </div>
            {pode("vendas.cancelar") && (
              <label className="flex min-h-11 cursor-pointer items-center gap-2.5 rounded-full px-2 text-sm text-suave">
                <input
                  type="checkbox"
                  checked={canceladas}
                  onChange={(e) => setCanceladas(e.target.checked)}
                  className="size-5 accent-azul"
                />
                Mostrar canceladas
              </label>
            )}
          </div>
          {erroAbrir && (
            <div className="mb-3">
              <Aviso>{erroAbrir}</Aviso>
            </div>
          )}

          {itens.length === 0 ? (
            <Vazio>
              Nenhuma venda em {periodo}.{" "}
              {pode("vendas.registrar") && (
                <>
                  Para dar baixa, abra o{" "}
                  <Link href="/estoque" className="text-azul underline underline-offset-4">
                    estoque
                  </Link>{" "}
                  e toque em “Vender”.
                </>
              )}
            </Vazio>
          ) : (
            <div className="space-y-5">
              {grupos.map((g) => (
                <section key={g.mes}>
                  {todosOsMeses && (
                    <h2 className="mb-2 px-1 text-sm font-semibold first-letter:uppercase">
                      {mesLongo(g.mes)}{" "}
                      <span className="font-normal text-suave">· {numero(g.itens.length)}</span>
                    </h2>
                  )}
                  <Cartao className="lista-pontilhada px-2 py-2 sm:px-4 sm:py-3 lg:px-6">
                    {g.itens.map((item) =>
                      item.tipo === "anterior" ? (
                        <div key={item.chave} className="py-1">
                          <LinhaAnterior a={item.anterior} aoAbrir={abrirCarne} />
                        </div>
                      ) : (
                        <div key={item.chave} className="py-1">
                          <button
                            type="button"
                            onClick={() => setAberta(item.venda)}
                            className="flex w-full items-center justify-between gap-4 rounded-bloco px-3 py-4 text-left transition-colors hover:bg-gelo sm:px-4"
                          >
                            <span className="min-w-0">
                              <span className="block truncate font-semibold">{item.venda.veiculo.descricao}</span>
                              <span className="mt-0.5 block truncate text-sm text-suave">
                                {data(item.venda.data_venda)} · {item.venda.cliente.nome} · {item.venda.vendedor.nome}
                              </span>
                            </span>
                            <span className="shrink-0 text-right">
                              <span
                                className={`num block font-semibold ${item.venda.status === "cancelada" ? "text-suave line-through" : ""}`}
                              >
                                {moeda(item.venda.valor)}
                              </span>
                              {item.venda.status === "cancelada" ? (
                                <Etiqueta cor="vermelho">Cancelada</Etiqueta>
                              ) : (
                                <span className="text-xs text-suave">{FORMA[item.venda.forma]}</span>
                              )}
                            </span>
                          </button>
                        </div>
                      ),
                    )}
                  </Cartao>
                </section>
              ))}
            </div>
          )}
        </>
      )}

      {aberta && (
        <DetalheVenda
          venda={aberta}
          aoFechar={fechar}
          aoAtualizar={(v) => {
            setAberta(v);
            mutate();
          }}
        />
      )}
    </>
  );
}
