"use client";

import { useState } from "react";
import useSWR from "swr";
import { usePode } from "@/components/Sessao";
import { AreaTexto, Aviso, Botao, Campo, Carregando, Cartao, Etiqueta, Modal, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import {
  COR_PARCELA,
  SITUACAO_PARCELA,
  STATUS_COBRANCA,
  STATUS_DISPARO,
  cpfCnpj,
  data,
  dataHora,
  hojeIso,
  moeda,
  rotuloDia,
  somarDias,
  telefone,
} from "@/lib/formato";
import type { CobrancaDetalhe, Conciliacao, Parcela, Pix, Reenvio } from "@/lib/tipos";
import { AcordosDaVenda } from "./Acordos";
import { SimuladorAcordo } from "./Negociar";

const ORIGEM: Record<string, string> = {
  sistema: "Sistema",
  asaas: "Asaas (webhook)",
  conciliacao: "Conciliação",
  regua: "Régua",
  equipe: "Equipe",
};

function Total({ rotulo, valor, cor }: { rotulo: string; valor: string; cor?: string }) {
  return (
    <div className="rounded-xl bg-gelo px-3 py-2.5">
      <p className="text-xs font-semibold uppercase tracking-wide text-suave">{rotulo}</p>
      <p className={`num mt-0.5 font-bold ${cor ?? ""}`}>{moeda(valor)}</p>
    </div>
  );
}

/** Copia o Pix da parcela (gerado pelo Asaas). Sem acesso à área de transferência, mostra o código. */
function CopiarPix({ parcela }: { parcela: Parcela }) {
  const [estado, setEstado] = useState<"" | "copiando" | "copiado">("");
  const [codigo, setCodigo] = useState<string | null>(null);
  const [erro, setErro] = useState("");

  async function copiar() {
    setEstado("copiando");
    setErro("");
    try {
      const pix = await api<Pix>(`/cobranca/parcelas/${parcela.id}/pix`);
      try {
        await navigator.clipboard.writeText(pix.copia_e_cola);
        setEstado("copiado");
        setTimeout(() => setEstado(""), 2500);
      } catch {
        setCodigo(pix.copia_e_cola);
        setEstado("");
      }
    } catch (e) {
      setErro(mensagemDe(e));
      setEstado("");
    }
  }

  return (
    <>
      <Botao tom="amarelo" pequeno onClick={copiar} ocupado={estado === "copiando"}>
        {estado === "copiado" ? "Pix copiado ✓" : "Copiar Pix"}
      </Botao>
      {erro && <span className="w-full text-xs text-vermelho">{erro}</span>}
      {codigo && (
        <Modal titulo={`Pix da parcela ${parcela.numero}`} aoFechar={() => setCodigo(null)}>
          <p className="mb-2 text-sm text-suave">Copie o código abaixo (Pix copia e cola):</p>
          <textarea
            readOnly
            rows={5}
            value={codigo}
            onFocus={(e) => e.currentTarget.select()}
            className="num w-full rounded-xl border border-borda p-3 text-xs"
          />
        </Modal>
      )}
    </>
  );
}

type Dialogo =
  | { tipo: "promessa"; parcela: Parcela }
  | { tipo: "contestar"; parcela: Parcela }
  | { tipo: "pausar" }
  | { tipo: "reenvio"; parcela: Parcela; resultado: Reenvio };

function LinhaParcela({
  parcela,
  encargos,
  gerir,
  aoAbrir,
  aoAgir,
}: {
  parcela: Parcela;
  /** "multa de 2% e juros de 1% ao mês" (do carnê) */
  encargos: string | null;
  gerir: boolean;
  aoAbrir: (d: Dialogo) => void;
  aoAgir: (caminho: string, metodo?: string) => void;
}) {
  const aberta = parcela.situacao === "aberta" || parcela.situacao === "vencida";
  const acao = useAcao();
  return (
    <li className="py-3.5">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
        <div className="min-w-0">
          <p className="font-semibold">
            <span className="num">{parcela.rotulo}</span> · <span className="num">{moeda(parcela.valor)}</span>
          </p>
          <p className="text-sm text-suave">
            Vence em <span className="num">{data(parcela.vencimento)}</span>
            {parcela.situacao === "paga" && parcela.pago_em && (
              <>
                {" "}
                · paga em <span className="num">{data(parcela.pago_em)}</span>
                {parcela.valor_pago && parcela.valor_pago !== parcela.valor && (
                  <> ({moeda(parcela.valor_pago)})</>
                )}
              </>
            )}
            {parcela.asaas_status_texto && <> · Asaas: {parcela.asaas_status_texto}</>}
          </p>
          {parcela.valor_atualizado ? (
            <p className="text-sm">
              Valor atualizado pelo Asaas: <b className="num text-vermelho">{moeda(parcela.valor_atualizado)}</b>{" "}
              <span className="text-suave">(multa e juros de {moeda(parcela.valor_encargos)})</span>
            </p>
          ) : (
            parcela.dias_atraso > 0 &&
            encargos && <p className="text-xs text-suave">+ {encargos}, calculados pelo Asaas no pagamento.</p>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Etiqueta cor={parcela.dias_atraso > 0 ? "vermelho" : COR_PARCELA[parcela.situacao]}>
            {parcela.dias_atraso > 0
              ? `Atrasada há ${parcela.dias_atraso} ${parcela.dias_atraso === 1 ? "dia" : "dias"}`
              : SITUACAO_PARCELA[parcela.situacao]}
          </Etiqueta>
          {parcela.promessa_ate && aberta && (
            <Etiqueta cor="amarelo">Promessa até {data(parcela.promessa_ate)}</Etiqueta>
          )}
          {parcela.contestada && <Etiqueta cor="laranja">Contestada</Etiqueta>}
          {parcela.ligacao_pendente && aberta && <Etiqueta cor="laranja">Ligação pendente</Etiqueta>}
          {parcela.acordo_id && <Etiqueta cor="azul">Acordo nº {parcela.acordo_id}</Etiqueta>}
          {parcela.renegociada_acordo_id && (
            <Etiqueta cor="cinza">Renegociada no acordo nº {parcela.renegociada_acordo_id}</Etiqueta>
          )}
        </div>
      </div>
      {(parcela.promessa_obs || parcela.contestacao_motivo) && aberta && (
        <p className="mt-1 text-xs text-suave">
          {parcela.promessa_obs && <>Promessa: {parcela.promessa_obs} </>}
          {parcela.contestacao_motivo && <>Contestação: {parcela.contestacao_motivo}</>}
        </p>
      )}
      {aberta && (
        <div className="mt-2.5 flex flex-wrap gap-2">
          {parcela.tem_pix && <CopiarPix parcela={parcela} />}
          {parcela.link_fatura && (
            <a
              href={parcela.link_fatura}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-9 items-center rounded-full border border-borda bg-white px-3.5 text-sm font-semibold hover:border-azul"
            >
              Fatura ↗
            </a>
          )}
          {parcela.link_boleto && (
            <a
              href={parcela.link_boleto}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-9 items-center rounded-full border border-borda bg-white px-3.5 text-sm font-semibold hover:border-azul"
            >
              Boleto ↗
            </a>
          )}
          {gerir && (
            <>
              {parcela.tem_pix && (
                <Botao
                  tom="neutro"
                  pequeno
                  ocupado={acao.ocupado}
                  onClick={() =>
                    acao.executar(async () => {
                      const resultado = await api<Reenvio>(`/cobranca/parcelas/${parcela.id}/reenviar`, {
                        metodo: "POST",
                      });
                      aoAbrir({ tipo: "reenvio", parcela, resultado });
                    })
                  }
                >
                  Reenviar 2ª via
                </Botao>
              )}
              {parcela.promessa_ate ? (
                <Botao tom="fantasma" pequeno onClick={() => aoAgir(`/cobranca/parcelas/${parcela.id}/promessa`, "DELETE")}>
                  Retirar promessa
                </Botao>
              ) : (
                <Botao tom="fantasma" pequeno onClick={() => aoAbrir({ tipo: "promessa", parcela })}>
                  Registrar promessa
                </Botao>
              )}
              {parcela.contestada ? (
                <Botao tom="fantasma" pequeno onClick={() => aoAgir(`/cobranca/parcelas/${parcela.id}/contestacao`, "DELETE")}>
                  Resolver contestação
                </Botao>
              ) : (
                <Botao tom="fantasma" pequeno onClick={() => aoAbrir({ tipo: "contestar", parcela })}>
                  Marcar contestação
                </Botao>
              )}
              {parcela.ligacao_pendente && (
                <Botao tom="fantasma" pequeno onClick={() => aoAgir(`/cobranca/parcelas/${parcela.id}/ligacao-feita`)}>
                  Ligação feita
                </Botao>
              )}
            </>
          )}
        </div>
      )}
      {acao.erro && <p className="mt-2 text-xs text-vermelho">{acao.erro}</p>}
    </li>
  );
}

function Status({ c, gerir, aoMudar }: { c: CobrancaDetalhe; gerir: boolean; aoMudar: (n: CobrancaDetalhe) => void }) {
  const [documento, setDocumento] = useState("");
  const acao = useAcao();
  if (c.ilustrativa) {
    return <Aviso tom="info">Carnê ilustrativo (dados de demonstração): não existe no Asaas.</Aviso>;
  }
  if (c.status === "criada") return null;
  if (c.status === "cancelada") return <Aviso tom="info">Venda cancelada: carnê encerrado.</Aviso>;
  if (c.status === "pendente_dados") {
    return (
      <div className="rounded-xl border border-laranja/40 bg-laranja/5 p-4 text-sm">
        <p className="font-semibold text-laranja">O carnê ainda não foi criado no Asaas: falta o CPF/CNPJ do comprador.</p>
        <p className="mt-1 text-suave">A venda está gravada. Informe o documento para gerar os boletos e o Pix.</p>
        {gerir && (
          <form
            className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-end"
            onSubmit={(e) => {
              e.preventDefault();
              acao.executar(async () =>
                aoMudar(
                  await api<CobrancaDetalhe>(`/cobranca/vendas/${c.venda_id}/completar`, {
                    corpo: { cpf_cnpj: documento },
                  }),
                ),
              );
            }}
          >
            <Campo
              rotulo="CPF ou CNPJ do comprador"
              className="sm:w-64"
              required
              inputMode="numeric"
              value={documento}
              onChange={(e) => setDocumento(e.target.value)}
            />
            <Botao type="submit" ocupado={acao.ocupado}>
              Salvar e criar carnê
            </Botao>
          </form>
        )}
        <div className="mt-2 empty:hidden">
          <Aviso>{acao.erro}</Aviso>
        </div>
      </div>
    );
  }
  return (
    <div className="rounded-xl border border-vermelho/30 bg-vermelho/5 p-4 text-sm">
      <p className="font-semibold text-vermelho">
        {c.status === "erro" ? "Erro ao criar o carnê no Asaas." : "O carnê ainda está sendo criado no Asaas."}
      </p>
      {c.ultimo_erro && <p className="mt-1">{c.ultimo_erro}</p>}
      <p className="mt-1 text-suave">
        A venda está gravada. {c.tentativas > 0 && `Tentativas: ${c.tentativas}. `}O sistema tenta de novo sozinho
        de tempos em tempos; você pode tentar agora.
      </p>
      {gerir && (
        <Botao
          className="mt-3"
          pequeno
          ocupado={acao.ocupado}
          onClick={() =>
            acao.executar(async () =>
              aoMudar(await api<CobrancaDetalhe>(`/cobranca/vendas/${c.venda_id}/criar`, { metodo: "POST" })),
            )
          }
        >
          Tentar de novo
        </Botao>
      )}
      <div className="mt-2 empty:hidden">
        <Aviso>{acao.erro}</Aviso>
      </div>
    </div>
  );
}

/** Parcelas de uma venda parcelada na loja: situação no Asaas, Pix, régua e histórico. */
export function ParcelasDaVenda({ vendaId }: { vendaId: number }) {
  const pode = usePode();
  const gerir = pode("cobranca.gerir");
  const { data: c, error, mutate } = useSWR<CobrancaDetalhe>(`/cobranca/vendas/${vendaId}`, buscar);
  const [dialogo, setDialogo] = useState<Dialogo | null>(null);
  const [promessaAte, setPromessaAte] = useState("");
  const [texto, setTexto] = useState("");
  const [conciliacao, setConciliacao] = useState("");
  const [negociando, setNegociando] = useState(false);
  const acao = useAcao();

  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!c) return <Carregando />;

  const atualizar = (novo: CobrancaDetalhe) => mutate(novo, { revalidate: false });
  const agir = (caminho: string, metodo = "POST", corpo?: unknown) =>
    acao.executar(async () => {
      atualizar(await api<CobrancaDetalhe>(caminho, { metodo, corpo }));
      setDialogo(null);
    });
  const abrir = (d: Dialogo) => {
    setTexto("");
    setPromessaAte(somarDias(hojeIso(), 3));
    setDialogo(d);
  };

  return (
    <Cartao className="p-5 sm:p-6" >
      <div id="parcelas" className="mb-4 flex flex-wrap items-start justify-between gap-3 scroll-mt-20">
        <div>
          <h2 className="text-lg font-bold">Parcelas</h2>
          <p className="text-sm text-suave">
            {c.cliente.nome}
            {c.cliente.telefone && <> · {telefone(c.cliente.telefone)}</>}
            {c.cliente.cpf_cnpj && <> · {cpfCnpj(c.cliente.cpf_cnpj)}</>}
          </p>
        </div>
        <Etiqueta cor={c.status === "criada" ? "verde" : c.status === "cancelada" ? "cinza" : "laranja"}>
          {c.ilustrativa ? "Ilustrativo" : STATUS_COBRANCA[c.status]}
        </Etiqueta>
      </div>

      <div className="space-y-3">
        <Status c={c} gerir={gerir} aoMudar={atualizar} />
        {c.regua_pausada && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-amarelo/30 px-4 py-3 text-sm">
            <span>
              <b>Régua pausada</b>
              {c.regua_pausada_motivo && <>: {c.regua_pausada_motivo}</>}. Nenhuma mensagem automática para esta venda.
            </span>
            {gerir && (
              <Botao tom="neutro" pequeno onClick={() => agir(`/cobranca/vendas/${c.venda_id}/retomar`)}>
                Retomar régua
              </Botao>
            )}
          </div>
        )}
        {c.cliente.cobranca_optout && (
          <Aviso tom="info">O cliente pediu para não receber cobrança automática: só a equipe fala com ele.</Aviso>
        )}
        {c.encargos && (c.encargos.descricao || c.encargos.desconto_tipo) && (
          <p className="text-sm text-suave">
            {c.encargos.descricao && <>Após o vencimento: {c.encargos.descricao}. </>}
            {c.encargos.desconto_tipo && (
              <>
                Desconto de{" "}
                {c.encargos.desconto_tipo === "fixo"
                  ? moeda(c.encargos.desconto_valor)
                  : `${Number(c.encargos.desconto_valor).toLocaleString("pt-BR")}%`}{" "}
                {c.encargos.desconto_dias
                  ? `até ${c.encargos.desconto_dias} ${c.encargos.desconto_dias === 1 ? "dia" : "dias"} antes do vencimento`
                  : "até o vencimento"}
                .{" "}
              </>
            )}
            Quem calcula é o Asaas.
          </p>
        )}
      </div>

      <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Total rotulo="Total" valor={c.total} />
        <Total rotulo="Pago" valor={c.pago} cor="text-verde" />
        <Total rotulo="Em aberto" valor={c.em_aberto} />
        <Total rotulo="Em atraso" valor={c.em_atraso} cor={Number(c.em_atraso) > 0 ? "text-vermelho" : ""} />
      </div>

      <ul className="mt-2 divide-y divide-borda">
        {c.parcelas.map((p) => (
          <LinhaParcela
            key={p.id}
            parcela={p}
            encargos={c.encargos?.descricao ?? null}
            gerir={gerir && c.status !== "cancelada"}
            aoAbrir={abrir}
            aoAgir={(caminho, metodo) => agir(caminho, metodo)}
          />
        ))}
      </ul>
      <div className="mt-2 empty:hidden">
        <Aviso>{acao.erro}</Aviso>
      </div>

      <AcordosDaVenda acordos={c.acordos} aoMudar={() => mutate()} />

      {(gerir || pode("cobranca.negociar")) && c.status !== "cancelada" && (
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-borda pt-4">
          {c.pode_negociar && pode("cobranca.negociar") && (
            <Botao tom="amarelo" pequeno onClick={() => setNegociando(true)}>
              Negociar
            </Botao>
          )}
          {gerir && !c.regua_pausada && (
            <Botao tom="neutro" pequeno onClick={() => abrir({ tipo: "pausar" })}>
              Pausar régua
            </Botao>
          )}
          {gerir && c.status === "criada" && !c.ilustrativa && (
            <Botao
              tom="neutro"
              pequeno
              ocupado={acao.ocupado}
              onClick={() =>
                acao.executar(async () => {
                  const r = await api<Conciliacao>(`/cobranca/vendas/${c.venda_id}/conciliar`, { metodo: "POST" });
                  setConciliacao(
                    r.erros.length
                      ? r.erros.join(" ")
                      : r.corrigidas
                        ? `${r.corrigidas} ${r.corrigidas === 1 ? "parcela atualizada" : "parcelas atualizadas"} pelo Asaas.`
                        : "Tudo conferido: igual ao Asaas.",
                  );
                  await mutate();
                })
              }
            >
              Conferir com o Asaas
            </Botao>
          )}
          <label className={`items-center gap-2 text-sm text-suave ${gerir ? "flex" : "hidden"}`}>
            <input
              type="checkbox"
              className="size-4 accent-azul"
              checked={c.cliente.cobranca_optout}
              onChange={(e) =>
                acao.executar(async () => {
                  await api(`/cobranca/clientes/${c.cliente.id}/optout`, { corpo: { ativo: e.target.checked } });
                  await mutate();
                })
              }
            />
            Não quer cobrança automática
          </label>
          {conciliacao && <p className="w-full text-sm text-azul">{conciliacao}</p>}
        </div>
      )}

      <details className="group mt-4 border-t border-borda pt-4">
        <summary className="cursor-pointer list-none text-sm font-bold [&::-webkit-details-marker]:hidden">
          <span className="text-azul group-open:hidden">▸</span>
          <span className="hidden text-azul group-open:inline">▾</span> Mensagens da régua ({c.disparos.length})
        </summary>
        {c.disparos.length === 0 ? (
          <p className="mt-2 text-sm text-suave">Nenhuma mensagem ainda.</p>
        ) : (
          <ul className="mt-3 space-y-3">
            {c.disparos.map((d) => (
              <li key={d.id} className="rounded-xl bg-gelo p-3 text-sm">
                <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <b className="num">{data(d.dia)}</b>
                  <span>
                    {d.etapa} ({rotuloDia(d.etapa_dias)}) · parcela {d.parcela_rotulo || d.parcela_numero}
                  </span>
                  <Etiqueta cor={d.status === "falhou" ? "vermelho" : d.status === "enviado" ? "verde" : "cinza"}>
                    {STATUS_DISPARO[d.status] ?? d.status}
                  </Etiqueta>
                </p>
                <p className="mt-1.5 whitespace-pre-line break-words text-[13px] text-tinta/80">{d.texto}</p>
                {d.detalhe && d.status !== "registrado" && <p className="mt-1 text-xs text-suave">{d.detalhe}</p>}
              </li>
            ))}
          </ul>
        )}
      </details>

      <details className="group mt-3">
        <summary className="cursor-pointer list-none text-sm font-bold [&::-webkit-details-marker]:hidden">
          <span className="text-azul group-open:hidden">▸</span>
          <span className="hidden text-azul group-open:inline">▾</span> Histórico da cobrança ({c.eventos.length})
        </summary>
        <ol className="mt-3 space-y-2 text-sm">
          {c.eventos.map((e) => (
            <li key={e.id} className="flex flex-col gap-0.5 border-l-2 border-borda pl-3 sm:flex-row sm:gap-3">
              <span className="num shrink-0 text-xs text-suave sm:w-32">{dataHora(e.criado_em)}</span>
              <span className="min-w-0">
                <span className="mr-1.5 text-xs font-semibold uppercase tracking-wide text-azul">
                  {ORIGEM[e.origem] ?? e.origem}
                </span>
                {e.resumo}
                {e.usuario_nome && <span className="text-suave"> — {e.usuario_nome}</span>}
              </span>
            </li>
          ))}
        </ol>
      </details>

      {dialogo?.tipo === "promessa" && (
        <Modal titulo={`Promessa: parcela ${dialogo.parcela.numero}`} aoFechar={() => setDialogo(null)}>
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              agir(`/cobranca/parcelas/${dialogo.parcela.id}/promessa`, "POST", {
                ate: promessaAte,
                obs: texto || null,
              });
            }}
          >
            <Campo
              rotulo="Vai pagar até"
              type="date"
              required
              min={hojeIso()}
              max={somarDias(hojeIso(), 60)}
              value={promessaAte}
              onChange={(e) => setPromessaAte(e.target.value)}
              dica="A régua desta parcela pausa até esta data. Se passar sem pagamento, ela volta sozinha."
            />
            <Campo rotulo="Observação (opcional)" maxLength={300} value={texto} onChange={(e) => setTexto(e.target.value)} />
            <Aviso>{acao.erro}</Aviso>
            <div className="flex justify-end gap-2">
              <Botao tom="neutro" onClick={() => setDialogo(null)}>
                Voltar
              </Botao>
              <Botao type="submit" ocupado={acao.ocupado}>
                Registrar promessa
              </Botao>
            </div>
          </form>
        </Modal>
      )}
      {(dialogo?.tipo === "contestar" || dialogo?.tipo === "pausar") && (
        <Modal
          titulo={dialogo.tipo === "pausar" ? "Pausar a régua" : `Contestação: parcela ${dialogo.parcela.numero}`}
          aoFechar={() => setDialogo(null)}
        >
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              agir(
                dialogo.tipo === "pausar"
                  ? `/cobranca/vendas/${c.venda_id}/pausar`
                  : `/cobranca/parcelas/${dialogo.parcela.id}/contestacao`,
                "POST",
                { motivo: texto || null },
              );
            }}
          >
            <p className="text-sm text-suave">
              {dialogo.tipo === "pausar"
                ? "Nenhuma mensagem automática vai para este cliente sobre esta venda até você retomar (ex.: alguém da equipe assumiu a conversa). O alerta interno continua."
                : "A régua para de cobrar esta parcela até a contestação ser resolvida."}
            </p>
            <AreaTexto
              rotulo="Motivo (opcional)"
              maxLength={200}
              value={texto}
              onChange={(e) => setTexto(e.target.value)}
            />
            <Aviso>{acao.erro}</Aviso>
            <div className="flex justify-end gap-2">
              <Botao tom="neutro" onClick={() => setDialogo(null)}>
                Voltar
              </Botao>
              <Botao type="submit" ocupado={acao.ocupado}>
                {dialogo.tipo === "pausar" ? "Pausar" : "Marcar contestação"}
              </Botao>
            </div>
          </form>
        </Modal>
      )}
      {negociando && (
        <SimuladorAcordo
          venda={c}
          aoFechar={() => setNegociando(false)}
          aoConcluir={() => {
            setNegociando(false);
            mutate();
          }}
        />
      )}
      {dialogo?.tipo === "reenvio" && (
        <Modal titulo="2ª via" aoFechar={() => { setDialogo(null); mutate(); }}>
          <Aviso tom="info">{STATUS_DISPARO[dialogo.resultado.status] ?? dialogo.resultado.status}</Aviso>
          <p className="mt-3 text-sm text-suave">Mensagem para {c.cliente.nome}:</p>
          <p className="mt-1 whitespace-pre-line break-words rounded-xl bg-gelo p-3 text-sm">{dialogo.resultado.texto}</p>
        </Modal>
      )}
    </Cartao>
  );
}
