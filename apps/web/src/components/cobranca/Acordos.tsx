"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { LINHA_CLICAVEL, TITULO_SECAO } from "@/components/gestao/visual";
import { usePode } from "@/components/Sessao";
import { AreaTexto, Aviso, Botao, Campo, Carregando, Cartao, Etiqueta, Modal, Selecao, Vazio, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { CANAL_ACEITE, COR_ACORDO, STATUS_ACORDO, data, dataHora, moeda } from "@/lib/formato";
import type { Acordo, CanalAceite, CobrancaDetalhe } from "@/lib/tipos";
import { SimuladorAcordo, TabelaPagamentos, descreverPagamentos } from "./Negociar";

function agoraLocal(): string {
  const d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 16);
}

/** Registro do aceite do cliente ("ACEITO"): quando, por onde e o quê. */
function RegistrarAceite({ acordo, aoFechar, aoMudar }: { acordo: Acordo; aoFechar: () => void; aoMudar: () => void }) {
  const [quando, setQuando] = useState(agoraLocal);
  const [canal, setCanal] = useState<CanalAceite>("whatsapp");
  const [confirmou, setConfirmou] = useState(false);
  const [obs, setObs] = useState("");
  const acao = useAcao();
  return (
    <Modal titulo={`Aceite do acordo nº ${acordo.id}`} aoFechar={aoFechar}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          acao.executar(async () => {
            await api(`/cobranca/acordos/${acordo.id}/aceite`, {
              corpo: { em: new Date(quando).toISOString(), canal, resposta: "ACEITO", obs: obs || null },
            });
            aoMudar();
            aoFechar();
          });
        }}
      >
        <p className="rounded-bloco bg-gelo px-5 py-3.5 text-sm">
          {descreverPagamentos(acordo.pagamentos)} · total <b className="num">{moeda(acordo.total)}</b>
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Campo
            rotulo="Quando respondeu"
            type="datetime-local"
            required
            max={agoraLocal()}
            value={quando}
            onChange={(e) => setQuando(e.target.value)}
          />
          <Selecao
            rotulo="Por onde"
            valor={canal}
            aoMudar={setCanal}
            opcoes={(Object.keys(CANAL_ACEITE) as CanalAceite[]).map((c) => ({ valor: c, rotulo: CANAL_ACEITE[c] }))}
          />
        </div>
        <AreaTexto
          rotulo="Mensagem do cliente ou observação"
          maxLength={1000}
          placeholder="Cole aqui a resposta do cliente ou descreva como ele aceitou."
          value={obs}
          onChange={(e) => setObs(e.target.value)}
        />
        <label className="flex items-start gap-2.5 py-1 text-sm">
          <input
            type="checkbox"
            required
            className="mt-0.5 size-4 accent-azul"
            checked={confirmou}
            onChange={(e) => setConfirmou(e.target.checked)}
          />
          <span>
            O cliente respondeu <b>“ACEITO”</b> a esta proposta.
          </span>
        </label>
        <Aviso>{acao.erro}</Aviso>
        <p className="text-xs text-suave">
          Ao registrar, as parcelas em atraso são canceladas no Asaas e as cobranças do acordo são criadas.
        </p>
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Botao tom="neutro" onClick={aoFechar}>
            Voltar
          </Botao>
          <Botao type="submit" ocupado={acao.ocupado} disabled={!confirmou}>
            Registrar aceite e efetivar
          </Botao>
        </div>
      </form>
    </Modal>
  );
}

/** Decisão do dono sobre um acordo fora da alçada: aprovar, contrapropor ou recusar. */
export function DecisaoDoDono({ acordo, aoMudar }: { acordo: Acordo; aoMudar: () => void }) {
  const [obs, setObs] = useState("");
  const [contrapropor, setContrapropor] = useState(false);
  const acao = useAcao();
  const venda = useSWR<CobrancaDetalhe>(contrapropor ? `/cobranca/vendas/${acordo.venda_id}` : null, buscar);
  const decidir = (caminho: "aprovar" | "recusar") =>
    acao.executar(async () => {
      await api(`/cobranca/acordos/${acordo.id}/${caminho}`, { corpo: { obs: obs || null } });
      aoMudar();
    });
  return (
    <div className="mt-4 space-y-3">
      <Campo
        rotulo="Recado (opcional)"
        maxLength={500}
        value={obs}
        onChange={(e) => setObs(e.target.value)}
        placeholder="Vai junto com a decisão"
      />
      <div className="flex flex-wrap gap-2">
        <Botao pequeno ocupado={acao.ocupado} onClick={() => decidir("aprovar")}>
          Aprovar
        </Botao>
        <Botao pequeno tom="neutro" onClick={() => setContrapropor(true)}>
          Contrapropor
        </Botao>
        <Botao pequeno tom="perigo" disabled={acao.ocupado} onClick={() => decidir("recusar")}>
          Recusar
        </Botao>
      </div>
      <Aviso>{acao.erro || (venda.error ? mensagemDe(venda.error) : "")}</Aviso>
      {contrapropor && venda.data && (
        <SimuladorAcordo
          venda={venda.data}
          contrapropostaDe={acordo}
          aoFechar={() => setContrapropor(false)}
          aoConcluir={() => {
            setContrapropor(false);
            aoMudar();
          }}
        />
      )}
    </div>
  );
}

function Detalhes({ a }: { a: Acordo }) {
  return (
    <>
      <p className="text-sm text-suave">
        Parcelas renegociadas: {a.parcelas_originais.map((p) => p.rotulo.replace("Parcela ", "")).join(", ")} ·{" "}
        <span className="num">{moeda(a.principal)}</span> + juros e multa{" "}
        <span className="num">{moeda(a.encargos)}</span>
        {Number(a.desconto) > 0 && (
          <>
            {" "}
            − desconto <span className="num">{moeda(a.desconto)}</span>
          </>
        )}
      </p>
      {a.motivos_fora.length > 0 && (
        <ul className="mt-1 list-disc pl-5 text-sm text-laranja">
          {a.motivos_fora.map((m) => (
            <li key={m}>{m}</li>
          ))}
        </ul>
      )}
      {a.observacao && <p className="mt-1 text-sm">“{a.observacao}”</p>}
    </>
  );
}

function Cabecalho({ a, comCliente }: { a: Acordo; comCliente?: boolean }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div className="min-w-0">
        <p className="font-semibold">
          Acordo nº {a.id}
          {comCliente && (
            <>
              {" "}
              · <span className="font-normal">{a.cliente}</span>
            </>
          )}
        </p>
        {comCliente && <p className="truncate text-sm text-suave">{a.veiculo} · venda nº {a.venda_id}</p>}
        <p className="text-sm">
          {descreverPagamentos(a.pagamentos)} · total <b className="num">{moeda(a.total)}</b>
        </p>
      </div>
      <span className="flex flex-wrap gap-1.5">
        {a.ilustrativo && <Etiqueta cor="amarelo">Ilustrativo</Etiqueta>}
        <Etiqueta cor={COR_ACORDO[a.status]}>{STATUS_ACORDO[a.status]}</Etiqueta>
      </span>
    </div>
  );
}

/** Um acordo na página do veículo, com as ações da vez. */
function AcordoDaVenda({ a, aoMudar }: { a: Acordo; aoMudar: () => void }) {
  const pode = usePode();
  const negociar = pode("cobranca.negociar");
  const [aceite, setAceite] = useState(false);
  const acao = useAcao();
  const agir = (caminho: string, corpo?: unknown) =>
    acao.executar(async () => {
      await api(`/cobranca/acordos/${a.id}/${caminho}`, { metodo: "POST", corpo });
      aoMudar();
    });
  const encerrado = ["quitado", "recusado", "contraproposta", "cancelado"].includes(a.status);

  return (
    <li
      className={`rounded-bloco border-[1.5px] p-4 sm:p-5 ${encerrado ? "border-transparent bg-gelo" : "border-azul/30 bg-white"}`}
    >
      <Cabecalho a={a} />
      <div className="mt-2">
        <Detalhes a={a} />
      </div>
      <p className="mt-2 text-xs text-suave">
        Proposto por {a.criado_por ?? "sistema"} em {dataHora(a.criado_em)}
        {a.decidido_por && (
          <>
            {" "}
            · decisão de {a.decidido_por}
            {a.decisao_obs && <>: “{a.decisao_obs}”</>}
          </>
        )}
        {a.aceite_em && (
          <>
            {" "}
            · aceite em {dataHora(a.aceite_em)} ({a.aceite_canal ? CANAL_ACEITE[a.aceite_canal] : "—"})
            {a.aceite_texto && <>: “{a.aceite_texto}”</>}
          </>
        )}
      </p>

      {(a.status === "ativo" || a.status === "quebrado" || a.status === "quitado") && (
        <p className="mt-2 text-sm">
          <b>{a.pagos}</b> de {a.pagamentos.length} pagos · em aberto <b className="num">{moeda(a.em_aberto)}</b>
          {a.status === "quebrado" && a.motivo_encerramento && (
            <span className="block text-vermelho">Quebrado: {a.motivo_encerramento} A régua voltou a cobrar.</span>
          )}
        </p>
      )}
      {a.status === "erro" && (
        <Aviso>
          {a.ultimo_erro ?? "Erro no Asaas."} O aceite está guardado: tente de novo ou desfaça (as cobranças originais
          voltam a valer).
        </Aviso>
      )}
      {a.status === "aguardando_aprovacao" &&
        (pode("cobranca.aprovar_acordo") ? (
          <DecisaoDoDono acordo={a} aoMudar={aoMudar} />
        ) : (
          <p className="mt-2 text-sm text-suave">Fora da alçada: esperando a decisão do dono.</p>
        ))}

      {!encerrado && (
        <details className="mt-2">
          <summary className="cursor-pointer py-1.5 text-sm font-medium text-azul">Pagamentos do acordo</summary>
          <div className="mt-2 rounded-bloco bg-gelo px-4 py-2">
            <TabelaPagamentos pagamentos={a.pagamentos} />
          </div>
        </details>
      )}

      {negociar && (
        <div className="mt-3 flex flex-wrap gap-2 empty:hidden">
          {a.status === "aguardando_aceite" && (
            <Botao pequeno onClick={() => setAceite(true)}>
              Registrar aceite do cliente
            </Botao>
          )}
          {(a.status === "erro" || a.status === "efetivando") && (
            <Botao pequeno ocupado={acao.ocupado} onClick={() => agir("efetivar")}>
              Tentar de novo
            </Botao>
          )}
          {(a.status === "aguardando_aceite" || a.status === "aguardando_aprovacao" || a.status === "erro") && (
            <Botao
              pequeno
              tom="perigo"
              disabled={acao.ocupado}
              onClick={() => {
                const pergunta =
                  a.status === "erro"
                    ? "Desfazer o acordo? As cobranças originais voltam a valer no Asaas."
                    : "Cancelar esta proposta?";
                if (confirm(pergunta)) agir("cancelar", { motivo: null });
              }}
            >
              {a.status === "erro" ? "Desfazer" : "Cancelar proposta"}
            </Botao>
          )}
        </div>
      )}
      <div className="mt-2 empty:hidden">
        <Aviso>{acao.erro}</Aviso>
      </div>
      {aceite && <RegistrarAceite acordo={a} aoFechar={() => setAceite(false)} aoMudar={aoMudar} />}
    </li>
  );
}

/** Acordos de uma venda (página do veículo). */
export function AcordosDaVenda({ acordos, aoMudar }: { acordos: Acordo[]; aoMudar: () => void }) {
  if (!acordos.length) return null;
  return (
    <div id="acordos" className="divisor mt-5 scroll-mt-20 pt-5">
      <h3 className="mb-3 text-lg font-semibold">Acordos</h3>
      <ul className="space-y-3">
        {acordos.map((a) => (
          <AcordoDaVenda key={a.id} a={a} aoMudar={aoMudar} />
        ))}
      </ul>
    </div>
  );
}

/** Cards do dono: propostas fora da alçada esperando decisão (painel e /cobranca). */
export function PendentesDoDono() {
  const pode = usePode();
  const ativo = pode("cobranca.aprovar_acordo");
  const { data: lista, error, mutate } = useSWR<Acordo[]>(
    ativo ? "/cobranca/acordos?situacao=pendentes" : null,
    buscar,
    { refreshInterval: 60_000 },
  );
  if (!ativo || error || !lista?.length) return null;
  return (
    <Cartao className="pad-cartao border-2 border-amarelo">
      <h2 className={TITULO_SECAO}>
        Acordos para você decidir{" "}
        <span className="num align-middle font-sans text-base normal-case tracking-normal text-suave">· {lista.length}</span>
      </h2>
      <p className="mt-2 text-sm text-suave">Propostas da equipe fora da política de renegociação.</p>
      <ul className="mt-5 space-y-3">
        {lista.map((a) => (
          <li key={a.id} className="rounded-bloco bg-gelo p-4 sm:p-5">
            <Cabecalho a={a} comCliente />
            <div className="mt-2">
              <Detalhes a={a} />
            </div>
            <p className="mt-1 text-xs text-suave">
              Enviado por {a.criado_por ?? "sistema"} em {dataHora(a.criado_em)} ·{" "}
              <Link href={`/estoque/${a.veiculo_id}#parcelas`} className="font-medium text-azul hover:underline">
                Ver parcelas
              </Link>
            </p>
            <DecisaoDoDono acordo={a} aoMudar={() => mutate()} />
          </li>
        ))}
      </ul>
    </Cartao>
  );
}

type Aba = "andamento" | "ativos" | "quebrados" | "quitados" | "encerrados";
const ABAS: { valor: Aba; rotulo: string }[] = [
  { valor: "andamento", rotulo: "Em negociação" },
  { valor: "ativos", rotulo: "Ativos" },
  { valor: "quebrados", rotulo: "Quebrados" },
  { valor: "quitados", rotulo: "Quitados" },
  { valor: "encerrados", rotulo: "Encerrados" },
];

/** Lista de acordos no /cobranca, por situação. */
export function ListaAcordos() {
  const [aba, setAba] = useState<Aba>("ativos");
  const { data: lista, error } = useSWR<Acordo[]>(`/cobranca/acordos?situacao=${aba}`, buscar);
  return (
    <Cartao className="pad-cartao">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4">
        <h2 className={TITULO_SECAO}>Acordos</h2>
        <div role="tablist" className="-mx-1 flex max-w-full gap-1 overflow-x-auto px-1 py-0.5">
          {ABAS.map((a) => (
            <button
              key={a.valor}
              type="button"
              role="tab"
              aria-selected={aba === a.valor}
              onClick={() => setAba(a.valor)}
              className={`min-h-11 shrink-0 rounded-full px-4 text-sm font-medium transition-colors lg:min-h-9 ${
                aba === a.valor ? "bg-amarelo text-tinta" : "text-tinta hover:bg-gelo"
              }`}
            >
              {a.rotulo}
            </button>
          ))}
        </div>
      </div>
      {error ? (
        <Aviso>{mensagemDe(error)}</Aviso>
      ) : !lista ? (
        <Carregando />
      ) : lista.length === 0 ? (
        <Vazio>Nenhum acordo nesta situação.</Vazio>
      ) : (
        <ul className="lista-pontilhada divisor">
          {lista.map((a) => (
            <li key={a.id}>
              <Link
                href={`/estoque/${a.veiculo_id}#acordos`}
                className={`grid gap-1 py-3.5 sm:grid-cols-[1fr_auto] sm:gap-4 ${LINHA_CLICAVEL}`}
              >
                <span className="min-w-0">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="truncate font-semibold">{a.cliente}</span>
                    {a.ilustrativo && <Etiqueta cor="amarelo">Ilustrativo</Etiqueta>}
                    <Etiqueta cor={COR_ACORDO[a.status]}>{STATUS_ACORDO[a.status]}</Etiqueta>
                  </span>
                  <span className="block truncate text-sm text-suave">
                    Acordo nº {a.id} · {a.veiculo} · {descreverPagamentos(a.pagamentos)}
                  </span>
                  {a.status === "quebrado" && a.motivo_encerramento && (
                    <span className="block text-xs text-vermelho">{a.motivo_encerramento}</span>
                  )}
                </span>
                <span className="num text-sm sm:text-right">
                  <b className="block text-base font-semibold">{moeda(a.total)}</b>
                  {["ativo", "quebrado", "quitado"].includes(a.status)
                    ? `${a.pagos}/${a.pagamentos.length} pagos`
                    : a.encerrado_em
                      ? `em ${data(a.encerrado_em.slice(0, 10))}`
                      : `desde ${data(a.criado_em.slice(0, 10))}`}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Cartao>
  );
}
