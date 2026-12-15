"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { GravameB3Painel } from "@/components/linha/GravameB3";
import { PONTO } from "@/components/linha/Pendencias";
import { usePode } from "@/components/Sessao";
import {
  AreaTexto,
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
import { api, buscar, mensagemDe } from "@/lib/api";
import {
  SITUACAO,
  SITUACAO_GRAVAME,
  STATUS_AVISO,
  TIPO_DEBITO,
  data,
  dataHora,
  hojeIso,
  moeda,
  prazoRelativo,
  valorParaApi,
  valorParaCampo,
} from "@/lib/formato";
import type {
  Debito,
  LinhaVeiculo,
  PosVenda,
  SituacaoGravame,
  TipoDebito,
  VeiculoDetalhe,
} from "@/lib/tipos";

function Secao({
  id,
  titulo,
  acoes,
  children,
}: {
  id?: string;
  titulo: string;
  acoes?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <Cartao className="pad-cartao scroll-mt-20">
      <div id={id} className="mb-5 flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
        <h2 className="titulo-display text-[26px] sm:text-[28px]">{titulo}</h2>
        {acoes}
      </div>
      {children}
    </Cartao>
  );
}

function corPrazo(dias: number): "vermelho" | "laranja" | "amarelo" | "cinza" {
  if (dias <= 0) return "vermelho";
  if (dias <= 7) return "laranja";
  if (dias <= 15) return "amarelo";
  return "cinza";
}

// ---------- etapas, pendências e avisos

function Etapas({ l }: { l: LinhaVeiculo }) {
  return (
    <ol className="relative ml-1 space-y-3.5 border-l-[1.5px] border-dotted border-divisor pl-5">
      {l.etapas.map((e, i) => {
        const atual = i === l.etapas.length - 1;
        return (
          <li key={`${e.situacao}-${e.entrou_em}`} className="relative">
            <i
              aria-hidden
              className={`absolute -left-[1.62rem] top-1 size-3 rounded-full border-2 border-white ${
                atual ? "bg-azul" : "bg-suave/50"
              }`}
            />
            <p className="text-sm">
              <b className={`font-semibold ${atual ? "text-azul" : ""}`}>{SITUACAO[e.situacao]}</b>
              <span className="text-suave">
                {" "}
                · {data(e.entrou_em.slice(0, 10))} ·{" "}
                {atual ? `há ${e.dias} ${e.dias === 1 ? "dia" : "dias"} (etapa atual)` : `${e.dias} ${e.dias === 1 ? "dia" : "dias"}`}
                {e.usuario_nome && ` · ${e.usuario_nome}`}
              </span>
            </p>
          </li>
        );
      })}
    </ol>
  );
}

function ListaPendencias({ l }: { l: LinhaVeiculo }) {
  if (l.pendencias.length === 0) {
    return <p className="text-sm text-verde">Nenhuma pendência na linha deste veículo.</p>;
  }
  return (
    <ul className="space-y-2.5">
      {l.pendencias.map((p) => (
        <li key={`${p.tipo}-${p.titulo}`} className="flex gap-2.5 text-sm">
          <i aria-hidden className={`mt-1.5 size-2.5 shrink-0 rounded-full ${PONTO[p.gravidade]}`} />
          <span>
            <b className={`font-semibold ${p.gravidade === "vermelho" ? "text-vermelho" : ""}`}>{p.titulo}</b>
            {p.detalhe && <span className="mt-0.5 block text-xs text-suave">{p.detalhe}</span>}
          </span>
        </li>
      ))}
    </ul>
  );
}

function Avisos({ l }: { l: LinhaVeiculo }) {
  if (l.avisos.length === 0) return null;
  return (
    <details className="group divisor mt-6 pt-2">
      <summary className="-mx-3 flex min-h-11 cursor-pointer list-none items-center gap-2 rounded-full px-3 text-sm font-semibold hover:bg-gelo [&::-webkit-details-marker]:hidden">
        Avisos já dados ({l.avisos.length}){" "}
        <span aria-hidden className="text-suave transition-transform group-open:rotate-180">
          ▾
        </span>
      </summary>
      <ul className="lista-pontilhada mt-1 text-sm">
        {l.avisos.map((a) => (
          <li key={a.id} className="py-2.5">
            <span className="text-xs text-suave">
              {data(a.dia)} · {a.para === "comprador" ? `ao comprador (${STATUS_AVISO[a.status] ?? a.status})` : "equipe"}
            </span>
            <p className="mt-0.5 whitespace-pre-line">{a.texto}</p>
          </li>
        ))}
      </ul>
    </details>
  );
}

// ---------- débitos

const TIPOS_DEBITO = (Object.keys(TIPO_DEBITO) as TipoDebito[]).map((t) => ({ valor: t, rotulo: TIPO_DEBITO[t] }));

function FormDebito({
  debito,
  aoSalvar,
  aoCancelar,
  url,
  metodo,
}: {
  debito?: Debito;
  url: string;
  metodo: "POST" | "PATCH";
  aoSalvar: (l: LinhaVeiculo) => void;
  aoCancelar?: () => void;
}) {
  const [tipo, setTipo] = useState<TipoDebito>(debito?.tipo ?? "ipva");
  const [descricao, setDescricao] = useState(debito?.descricao ?? "");
  const [valor, setValor] = useState(valorParaCampo(debito?.valor));
  const [prazo, setPrazo] = useState(debito?.prazo ?? "");
  const { ocupado, erro, executar } = useAcao();

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    executar(async () => {
      aoSalvar(
        await api<LinhaVeiculo>(url, {
          metodo,
          corpo: { tipo, descricao, valor: valorParaApi(valor), prazo },
        }),
      );
      if (!debito) {
        setDescricao("");
        setValor("");
        setPrazo("");
      }
    });
  }

  return (
    <form onSubmit={salvar} className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <Selecao rotulo="Tipo" valor={tipo} aoMudar={setTipo} opcoes={TIPOS_DEBITO} />
        <Campo
          rotulo="Descrição"
          required
          maxLength={200}
          placeholder={tipo === "ipva" ? "Ex.: IPVA 2026" : tipo === "multa" ? "Ex.: multa de velocidade" : "Ex.: licenciamento 2026"}
          value={descricao}
          onChange={(e) => setDescricao(e.target.value)}
        />
        <CampoValor rotulo="Valor" valor={valor} aoMudar={setValor} required />
        <Campo
          rotulo="Prazo limite"
          type="date"
          required
          value={prazo}
          onChange={(e) => setPrazo(e.target.value)}
          dica="Alertas em 15 e 7 dias e no dia do prazo."
        />
      </div>
      <Aviso>{erro}</Aviso>
      <div className="flex flex-wrap gap-2">
        <Botao type="submit" tom={debito ? "primario" : "neutro"} ocupado={ocupado}>
          {debito ? "Salvar" : "Lançar débito"}
        </Botao>
        {aoCancelar && (
          <Botao tom="fantasma" onClick={aoCancelar}>
            Cancelar
          </Botao>
        )}
      </div>
    </form>
  );
}

function PagarDebito({
  v,
  l,
  debito,
  aoSalvar,
  aoFechar,
}: {
  v: VeiculoDetalhe;
  l: LinhaVeiculo;
  debito: Debito;
  aoSalvar: (l: LinhaVeiculo) => void;
  aoFechar: () => void;
}) {
  // Custos "débito pago" lançados à mão e ainda sem débito ligado: pagar por um deles não
  // cria outro custo (não duplica). O de mesmo valor vem marcado.
  const livres = (v.custos ?? []).filter(
    (c) => c.tipo === "debito" && !l.debitos.some((d) => d.custo_id === c.id),
  );
  const mesmoValor = livres.find((c) => debito.valor !== null && Number(c.valor) === Number(debito.valor));
  const [custo, setCusto] = useState<string>(mesmoValor ? String(mesmoValor.id) : "novo");
  const [dia, setDia] = useState(hojeIso());
  const { ocupado, erro, executar } = useAcao();

  function pagar(e: React.FormEvent) {
    e.preventDefault();
    executar(async () => {
      aoSalvar(
        await api<LinhaVeiculo>(`/veiculos/${v.id}/debitos/${debito.id}/pagar`, {
          corpo: { pago_em: dia, custo_id: custo === "novo" ? null : Number(custo) },
        }),
      );
      aoFechar();
    });
  }

  return (
    <Modal titulo="Débito pago" aoFechar={aoFechar}>
      <form onSubmit={pagar} className="space-y-4">
        <p className="text-sm">
          <b className="font-semibold">{debito.descricao}</b>
          {debito.valor !== null && <span className="num"> · {moeda(debito.valor)}</span>}
        </p>
        <Campo rotulo="Pago em" type="date" required max={hojeIso()} value={dia} onChange={(e) => setDia(e.target.value)} />
        <fieldset className="space-y-2">
          <legend className="mb-1.5 text-sm font-semibold">Custo do veículo</legend>
          <label className="flex cursor-pointer items-start gap-3 rounded-bloco border-[1.5px] border-borda p-4 text-sm has-[:checked]:border-azul has-[:checked]:bg-azul/5">
            <input
              type="radio"
              name="custo"
              className="mt-0.5 size-4 accent-azul"
              checked={custo === "novo"}
              onChange={() => setCusto("novo")}
            />
            <span>
              Lançar o custo agora
              <span className="mt-0.5 block text-xs text-suave">Entra nos custos como “débito pago”, com o valor do débito.</span>
            </span>
          </label>
          {livres.map((c) => (
            <label
              key={c.id}
              className="flex cursor-pointer items-start gap-3 rounded-bloco border-[1.5px] border-borda p-4 text-sm has-[:checked]:border-azul has-[:checked]:bg-azul/5"
            >
              <input
                type="radio"
                name="custo"
                className="mt-0.5 size-4 accent-azul"
                checked={custo === String(c.id)}
                onChange={() => setCusto(String(c.id))}
              />
              <span>
                Já lancei: <b className="font-semibold">{c.descricao}</b>
                <span className="num mt-0.5 block text-xs text-suave">
                  {moeda(c.valor)} · {data(c.data)} — liga o débito a este custo, sem lançar outro
                </span>
              </span>
            </label>
          ))}
        </fieldset>
        <Aviso>{erro}</Aviso>
        <Botao type="submit" ocupado={ocupado} className="w-full sm:w-auto">
          Marcar como pago
        </Botao>
      </form>
    </Modal>
  );
}

function Debitos({
  v,
  l,
  aoMudar,
}: {
  v: VeiculoDetalhe;
  l: LinhaVeiculo;
  aoMudar: (l: LinhaVeiculo) => void;
}) {
  const editar = usePode()("estoque.editar");
  const [pagando, setPagando] = useState<Debito | null>(null);
  const [editando, setEditando] = useState<Debito | null>(null);
  const [lancando, setLancando] = useState(false);
  const { ocupado, erro, executar } = useAcao();
  const abertos = l.debitos.filter((d) => d.situacao === "aberto");
  const emEstoque = ["compra", "documentacao", "preparacao", "a_venda"].includes(v.situacao);

  return (
    <Secao
      titulo="Débitos da compra"
      acoes={
        editar &&
        !lancando && (
          <Botao tom="neutro" pequeno onClick={() => setLancando(true)}>
            + Lançar débito
          </Botao>
        )
      }
    >
      <p className="mb-4 text-sm text-suave">
        IPVA, licenciamento e multas que vieram com o veículo. Pago, vira custo do veículo. Em aberto, o veículo não vai à
        venda.
      </p>
      {l.aviso && (
        <div className="mb-4">
          <Aviso>{l.aviso}</Aviso>
        </div>
      )}
      {abertos.length > 0 && emEstoque && v.situacao !== "a_venda" && (
        <p className="mb-4 rounded-bloco bg-vermelho/10 px-5 py-3.5 text-sm text-vermelho">
          Com {abertos.length === 1 ? "este débito em aberto" : "estes débitos em aberto"} o veículo não vai à venda.
        </p>
      )}
      {l.debitos.length === 0 ? (
        <p className="text-sm text-suave">Nenhum débito lançado.</p>
      ) : (
        <ul className="lista-pontilhada">
          {l.debitos.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3 text-sm">
              <div className="min-w-0">
                <p className="font-semibold">
                  {d.descricao} <span className="font-medium text-suave">· {TIPO_DEBITO[d.tipo]}</span>
                </p>
                <p className="mt-0.5 text-xs text-suave">
                  Prazo {data(d.prazo)}
                  {d.situacao === "aberto" ? (
                    <>
                      {" "}
                      ·{" "}
                      <span className={corPrazo(d.dias_para_o_prazo) === "vermelho" ? "font-semibold text-vermelho" : ""}>
                        {prazoRelativo(d.dias_para_o_prazo)}
                      </span>
                    </>
                  ) : (
                    ` · pago em ${data(d.pago_em)}${d.custo_automatico ? " (custo lançado)" : " (ligado a custo já lançado)"}`
                  )}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {d.valor !== null && <span className="num font-semibold">{moeda(d.valor)}</span>}
                {d.situacao === "pago" ? (
                  <Etiqueta cor="verde">Pago</Etiqueta>
                ) : (
                  <Etiqueta cor={corPrazo(d.dias_para_o_prazo)}>Em aberto</Etiqueta>
                )}
                {editar && d.situacao === "aberto" && (
                  <>
                    <Botao pequeno tom="amarelo" onClick={() => setPagando(d)}>
                      Pagar
                    </Botao>
                    <Botao pequeno tom="fantasma" onClick={() => setEditando(d)}>
                      Editar
                    </Botao>
                    <Botao
                      pequeno
                      tom="perigo"
                      ocupado={ocupado}
                      onClick={() => {
                        if (!confirm(`Excluir o débito “${d.descricao}”?`)) return;
                        executar(async () =>
                          aoMudar(await api<LinhaVeiculo>(`/veiculos/${v.id}/debitos/${d.id}`, { metodo: "DELETE" })),
                        );
                      }}
                    >
                      Excluir
                    </Botao>
                  </>
                )}
                {editar && d.situacao === "pago" && (
                  <Botao
                    pequeno
                    tom="fantasma"
                    ocupado={ocupado}
                    onClick={() => {
                      if (!confirm("Reabrir o débito? O custo lançado junto com o pagamento sai dos custos.")) return;
                      executar(async () =>
                        aoMudar(await api<LinhaVeiculo>(`/veiculos/${v.id}/debitos/${d.id}/reabrir`, { metodo: "POST" })),
                      );
                    }}
                  >
                    Reabrir
                  </Botao>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-3 empty:hidden">
        <Aviso>{erro}</Aviso>
      </div>
      {lancando && (
        <div className="divisor mt-5 pt-6">
          <h3 className="mb-4 text-lg font-semibold">Lançar débito</h3>
          <FormDebito
            url={`/veiculos/${v.id}/debitos`}
            metodo="POST"
            aoSalvar={(nova) => {
              aoMudar(nova);
              setLancando(false);
            }}
            aoCancelar={() => setLancando(false)}
          />
        </div>
      )}
      {pagando && <PagarDebito v={v} l={l} debito={pagando} aoSalvar={aoMudar} aoFechar={() => setPagando(null)} />}
      {editando && (
        <Modal titulo="Editar débito" aoFechar={() => setEditando(null)}>
          <FormDebito
            debito={editando}
            url={`/veiculos/${v.id}/debitos/${editando.id}`}
            metodo="PATCH"
            aoSalvar={(nova) => {
              aoMudar(nova);
              setEditando(null);
            }}
            aoCancelar={() => setEditando(null)}
          />
        </Modal>
      )}
    </Secao>
  );
}

// ---------- RENAVE

function ItemRenave({
  titulo,
  feitaEm,
  protocolo,
  url,
  editar,
  aoMudar,
  pendente,
}: {
  titulo: string;
  feitaEm: string | null;
  protocolo: string | null;
  url: string;
  editar: boolean;
  aoMudar: (l: LinhaVeiculo) => void;
  pendente: string;
}) {
  const [abrindo, setAbrindo] = useState(false);
  const [dia, setDia] = useState(hojeIso());
  const [numero, setNumero] = useState("");
  const { ocupado, erro, executar } = useAcao();

  function salvar(feita: string | null) {
    executar(async () => {
      aoMudar(await api<LinhaVeiculo>(url, { metodo: "PUT", corpo: { feita_em: feita, protocolo: numero || null } }));
      setAbrindo(false);
    });
  }

  return (
    <div className="rounded-bloco bg-gelo px-4 py-3 sm:px-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm">
          <b className="font-semibold">{titulo}</b>{" "}
          {feitaEm ? (
            <span className="text-suave">
              · feita em {data(feitaEm)}
              {protocolo && ` · protocolo ${protocolo}`}
            </span>
          ) : (
            <span className="text-suave">· {pendente}</span>
          )}
        </p>
        <span className="flex items-center gap-2">
          <Etiqueta cor={feitaEm ? "verde" : "laranja"}>{feitaEm ? "Feita" : "Pendente"}</Etiqueta>
          {editar && !abrindo && (
            <Botao
              pequeno
              tom="fantasma"
              ocupado={ocupado}
              onClick={() => {
                if (!feitaEm) setAbrindo(true);
                else if (confirm(`Voltar “${titulo}” para pendente?`)) salvar(null);
              }}
            >
              {feitaEm ? "Desfazer" : "Registrar"}
            </Botao>
          )}
        </span>
      </div>
      {abrindo && (
        <div className="mt-3 grid gap-4 pb-1 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <Campo rotulo="Feita em" type="date" max={hojeIso()} value={dia} onChange={(e) => setDia(e.target.value)} />
          <Campo
            rotulo="Nº / protocolo (opcional)"
            maxLength={40}
            value={numero}
            onChange={(e) => setNumero(e.target.value)}
          />
          <div className="flex gap-2">
            <Botao pequeno ocupado={ocupado} onClick={() => salvar(dia)}>
              Salvar
            </Botao>
            <Botao pequeno tom="fantasma" onClick={() => setAbrindo(false)}>
              Cancelar
            </Botao>
          </div>
        </div>
      )}
      <Aviso>{erro}</Aviso>
    </div>
  );
}

function Renave({ v, l, aoMudar }: { v: VeiculoDetalhe; l: LinhaVeiculo; aoMudar: (l: LinhaVeiculo) => void }) {
  const editar = usePode()("estoque.editar");
  return (
    <Secao titulo="RENAVE">
      <div className="space-y-3">
        <ItemRenave
          titulo="Entrada no estoque"
          feitaEm={l.renave.entrada_em}
          protocolo={l.renave.entrada_protocolo}
          url={`/veiculos/${v.id}/renave/entrada`}
          editar={editar}
          aoMudar={aoMudar}
          pendente="ainda não registrada"
        />
        {l.renave.tem_venda ? (
          <ItemRenave
            titulo="Saída na venda"
            feitaEm={l.renave.saida_em}
            protocolo={l.renave.saida_protocolo}
            url={`/veiculos/${v.id}/renave/saida`}
            editar={editar}
            aoMudar={aoMudar}
            pendente="ainda não registrada"
          />
        ) : (
          <p className="px-1 text-xs text-suave">A saída é registrada depois da venda.</p>
        )}
      </div>
      <p className="mt-4 text-xs text-suave">
        A entrada e a saída são feitas no sistema do RENAVE; aqui a equipe anota a data e o protocolo (sem integração).
      </p>
    </Secao>
  );
}

// ---------- pós-venda: transferência e gravame

function Transferencia({ p, aoMudar }: { p: PosVenda; aoMudar: (l: LinhaVeiculo) => void }) {
  const [abrindo, setAbrindo] = useState(false);
  const [dia, setDia] = useState(hojeIso());
  const [obs, setObs] = useState(p.transferencia_obs ?? "");
  const { ocupado, erro, executar } = useAcao();
  const url = `/linha/vendas/${p.venda_id}/transferencia`;

  function salvar(transferido: string | null) {
    executar(async () => {
      aoMudar(await api<LinhaVeiculo>(url, { metodo: "PUT", corpo: { transferido_em: transferido, observacao: obs || null } }));
      setAbrindo(false);
    });
  }

  const vencido = !p.transferido_em && p.dias_para_o_prazo < 0;
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-lg font-semibold">Transferência pelo comprador</h3>
        {p.transferido_em ? (
          <Etiqueta cor="verde">Transferido em {data(p.transferido_em)}</Etiqueta>
        ) : (
          <Etiqueta cor={corPrazo(p.dias_para_o_prazo)}>{vencido ? "Prazo vencido" : "Pendente"}</Etiqueta>
        )}
      </div>
      <p className="mt-1 text-sm text-suave">
        Comprador: <b className="font-semibold text-tinta">{p.comprador.nome}</b> · venda em {data(p.data_venda)} · prazo de 30 dias até{" "}
        <b className="font-semibold text-tinta">{data(p.prazo_transferencia)}</b>
        {!p.transferido_em && ` (${prazoRelativo(p.dias_para_o_prazo)})`}
      </p>
      {p.transferencia_obs && <p className="mt-1 text-sm">{p.transferencia_obs}</p>}
      {!p.transferido_em && (
        <p className="mt-1 text-xs text-suave">
          Lembretes ao comprador nos dias 10, 20 e 25{p.comprador_telefone ? "" : " (sem telefone cadastrado: não saem)"}; no
          dia 30, alerta para a equipe.
        </p>
      )}
      <div className="mt-4 flex flex-wrap gap-2">
        {!p.transferido_em && !abrindo && (
          <Botao pequeno tom="neutro" onClick={() => setAbrindo(true)}>
            Marcar como transferido
          </Botao>
        )}
        {p.transferido_em && (
          <Botao
            pequeno
            tom="fantasma"
            ocupado={ocupado}
            onClick={() => {
              if (confirm("Voltar a transferência para pendente?")) salvar(null);
            }}
          >
            Voltar para pendente
          </Botao>
        )}
        <Link
          href={`/notificacao/${p.venda_id}`}
          className={classeBotao(vencido ? "secundario" : "neutro", true)}
        >
          Notificação extrajudicial
        </Link>
      </div>
      {abrindo && (
        <div className="mt-4 grid gap-4 rounded-bloco bg-gelo p-4 sm:grid-cols-2 sm:p-5">
          <Campo rotulo="Transferido em" type="date" max={hojeIso()} min={p.data_venda} value={dia} onChange={(e) => setDia(e.target.value)} />
          <Campo
            rotulo="Observação (opcional)"
            maxLength={300}
            placeholder="Ex.: comprador mandou o documento novo"
            value={obs}
            onChange={(e) => setObs(e.target.value)}
          />
          <div className="flex gap-2 sm:col-span-2">
            <Botao pequeno ocupado={ocupado} onClick={() => salvar(dia)}>
              Salvar
            </Botao>
            <Botao pequeno tom="fantasma" onClick={() => setAbrindo(false)}>
              Cancelar
            </Botao>
          </div>
        </div>
      )}
      <Aviso>{erro}</Aviso>
    </div>
  );
}

const SITUACOES_GRAVAME = (Object.keys(SITUACAO_GRAVAME) as SituacaoGravame[]).map((s) => ({
  valor: s,
  rotulo: SITUACAO_GRAVAME[s],
}));
const COR_GRAVAME = { sem_gravame: "cinza", registrado: "azul", baixa_pendente: "vermelho", baixado: "verde" } as const;

function EditarGravame({
  p,
  aoMudar,
  aoFechar,
}: {
  p: PosVenda;
  aoMudar: (l: LinhaVeiculo) => void;
  aoFechar: () => void;
}) {
  const [situacao, setSituacao] = useState<SituacaoGravame>(
    p.gravame_situacao === "sem_gravame" ? "registrado" : p.gravame_situacao,
  );
  const [plataforma, setPlataforma] = useState(p.gravame_plataforma ?? "B3");
  const [credor, setCredor] = useState(p.gravame_credor ?? "");
  const [contrato, setContrato] = useState(p.gravame_contrato ?? "");
  const [registrado, setRegistrado] = useState(p.gravame_registrado_em ?? "");
  const [baixado, setBaixado] = useState(p.gravame_baixado_em ?? hojeIso());
  const [obs, setObs] = useState(p.gravame_obs ?? "");
  const { ocupado, erro, executar } = useAcao();

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    executar(async () => {
      aoMudar(
        await api<LinhaVeiculo>(`/linha/vendas/${p.venda_id}/gravame`, {
          metodo: "PUT",
          corpo: {
            situacao,
            plataforma: plataforma || null,
            credor: credor || null,
            contrato: contrato || null,
            registrado_em: registrado || null,
            baixado_em: situacao === "baixado" ? baixado || null : null,
            observacao: obs || null,
          },
        }),
      );
      aoFechar();
    });
  }

  return (
    <Modal titulo="Gravame" aoFechar={aoFechar} largo>
      <form onSubmit={salvar} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Selecao rotulo="Situação" valor={situacao} aoMudar={setSituacao} opcoes={SITUACOES_GRAVAME} />
          <Campo
            rotulo="Onde foi registrado"
            maxLength={40}
            value={plataforma}
            onChange={(e) => setPlataforma(e.target.value)}
            dica="Alienação registrada na B3."
          />
          <Campo
            rotulo="Credor"
            maxLength={120}
            placeholder={p.forma === "parcelado_loja" ? "A loja" : "Banco do financiamento"}
            value={credor}
            onChange={(e) => setCredor(e.target.value)}
          />
          <Campo rotulo="Nº do contrato" maxLength={60} value={contrato} onChange={(e) => setContrato(e.target.value)} />
          <Campo
            rotulo="Registrado em"
            type="date"
            max={hojeIso()}
            value={registrado}
            onChange={(e) => setRegistrado(e.target.value)}
          />
          {situacao === "baixado" && (
            <Campo
              rotulo="Baixa feita em"
              type="date"
              max={hojeIso()}
              value={baixado}
              onChange={(e) => setBaixado(e.target.value)}
              dica="Baixa feita na Tecnobank."
            />
          )}
        </div>
        <AreaTexto rotulo="Observação" maxLength={300} value={obs} onChange={(e) => setObs(e.target.value)} />
        <Aviso>{erro}</Aviso>
        <Botao type="submit" ocupado={ocupado}>
          Salvar gravame
        </Botao>
      </form>
    </Modal>
  );
}

function Gravame({
  p,
  aoMudar,
  aoMudarB3,
}: {
  p: PosVenda;
  aoMudar: (l: LinhaVeiculo) => void;
  aoMudarB3: () => void;
}) {
  const [editando, setEditando] = useState(false);
  const { ocupado, erro, executar } = useAcao();
  if (!p.tem_gravame) {
    return (
      <div>
        <h3 className="text-lg font-semibold">Gravame</h3>
        <p className="mt-1 text-sm text-suave">Venda à vista: sem gravame.</p>
      </div>
    );
  }

  function baixaFeita() {
    executar(async () =>
      aoMudar(
        await api<LinhaVeiculo>(`/linha/vendas/${p.venda_id}/gravame`, {
          metodo: "PUT",
          corpo: {
            situacao: "baixado",
            plataforma: p.gravame_plataforma,
            credor: p.gravame_credor,
            contrato: p.gravame_contrato,
            registrado_em: p.gravame_registrado_em,
            baixado_em: hojeIso(),
            observacao: p.gravame_obs,
          },
        }),
      ),
    );
  }

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-lg font-semibold">Gravame (alienação fiduciária)</h3>
        <span className="flex items-center gap-2">
          <Etiqueta cor={COR_GRAVAME[p.gravame_situacao]}>{SITUACAO_GRAVAME[p.gravame_situacao]}</Etiqueta>
          <Botao pequeno tom="fantasma" onClick={() => setEditando(true)}>
            {p.gravame_situacao === "sem_gravame" ? "Registrar" : "Editar"}
          </Botao>
        </span>
      </div>
      {p.gravame_situacao === "baixa_pendente" && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-bloco bg-vermelho/10 px-5 py-4 text-sm">
          <p className="min-w-0 flex-1 basis-60 font-semibold text-vermelho">
            Carnê quitado: fazer a baixa do gravame na {p.gravame_b3_apontamento != null ? "B3" : "Tecnobank"}.
            {p.gravame_baixa_avisada_em && (
              <span className="mt-0.5 block text-xs font-medium">Avisado em {dataHora(p.gravame_baixa_avisada_em)}.</span>
            )}
          </p>
          {p.gravame_b3_apontamento == null && (
            <Botao pequeno tom="perigo" ocupado={ocupado} onClick={baixaFeita}>
              Baixa feita hoje
            </Botao>
          )}
        </div>
      )}
      {p.gravame_situacao !== "sem_gravame" && (
        <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-4 text-sm sm:grid-cols-3">
          {(
            [
              ["Registrado na", p.gravame_plataforma],
              ["Credor", p.gravame_credor],
              ["Contrato", p.gravame_contrato],
              ["Registrado em", p.gravame_registrado_em && data(p.gravame_registrado_em)],
              ["Baixa em", p.gravame_baixado_em && data(p.gravame_baixado_em)],
            ] as const
          ).map(([rotulo, valor]) => (
            <div key={rotulo}>
              <dt className="sobre text-suave">{rotulo}</dt>
              <dd className="mt-1 break-words">{valor || "—"}</dd>
            </div>
          ))}
        </dl>
      )}
      {p.gravame_obs && <p className="mt-2 text-sm">{p.gravame_obs}</p>}
      {p.gravame_b3_se_aplica && (
        <div className="mt-4">
          <GravameB3Painel vendaId={p.venda_id} aoMudar={aoMudarB3} />
        </div>
      )}
      <p className="mt-4 text-xs text-suave">
        {p.tem_carne
          ? p.carne_quitado
            ? "Carnê da loja quitado."
            : "Parcelado na loja: quando a última parcela do carnê for paga, o sistema avisa para fazer a baixa."
          : "Financiado pelo banco: a baixa é feita pelo banco quando o cliente quita o financiamento."}{" "}
        {p.gravame_b3_se_aplica
          ? "Registro, consulta e baixa podem ser feitos na B3 por aqui; o que foi feito fora, anote em “Editar”."
          : "O registro e a baixa são feitos pelo banco; aqui só se anota."}
      </p>
      <Aviso>{erro}</Aviso>
      {editando && <EditarGravame p={p} aoMudar={aoMudar} aoFechar={() => setEditando(false)} />}
    </div>
  );
}

// ---------- tudo junto

/**
 * Linha do veículo na página do veículo: etapas (com a data de entrada em cada uma),
 * pendências, débitos da compra, RENAVE e, depois da venda, transferência e gravame.
 */
export function LinhaDoVeiculo({ v, aoMudarVeiculo }: { v: VeiculoDetalhe; aoMudarVeiculo: () => void }) {
  // A etapa muda na própria página (botões de etapa): a chave acompanha e a linha recarrega.
  const chave = `/veiculos/${v.id}/linha?etapa=${encodeURIComponent(v.situacao_desde)}`;
  const { data: l, error, mutate } = useSWR<LinhaVeiculo>(chave, buscar);
  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!l) return <Carregando />;

  const aoMudar = (nova: LinhaVeiculo) => {
    mutate(nova, { revalidate: false });
    aoMudarVeiculo(); // custos, lucro e histórico do veículo
  };
  // A B3 devolve só o gravame: a linha (pós-venda, pendências, avisos) recarrega.
  const aoMudarB3 = () => {
    mutate();
    aoMudarVeiculo();
  };

  return (
    <>
      <Secao id="linha" titulo="Linha do veículo">
        <div className="grid gap-8 md:grid-cols-2">
          <div>
            <h3 className="sobre mb-4 text-suave">Etapas</h3>
            <Etapas l={l} />
          </div>
          <div>
            <h3 className="sobre mb-4 text-suave">Pendências</h3>
            <ListaPendencias l={l} />
          </div>
        </div>
        <Avisos l={l} />
      </Secao>
      <Debitos v={v} l={l} aoMudar={aoMudar} />
      {l.pos_venda && (
        <Secao titulo="Pós-venda">
          <div className="space-y-6">
            <Transferencia key={`t-${l.pos_venda.transferido_em}`} p={l.pos_venda} aoMudar={aoMudar} />
            <div className="divisor pt-6">
              <Gravame p={l.pos_venda} aoMudar={aoMudar} aoMudarB3={aoMudarB3} />
            </div>
          </div>
        </Secao>
      )}
      {l.gravame_b3_cancelada && (
        <Secao titulo="Gravame de venda cancelada">
          <p className="mb-4 text-sm">
            A venda de {data(l.gravame_b3_cancelada.data_venda)} para {l.gravame_b3_cancelada.comprador} foi cancelada,
            mas o gravame continua ativo na B3 (apontamento {l.gravame_b3_cancelada.apontamento}). Cancele na B3 (até 30
            dias do registro) ou dê baixa.
          </p>
          <GravameB3Painel vendaId={l.gravame_b3_cancelada.venda_id} aoMudar={aoMudarB3} />
        </Secao>
      )}
      <Renave v={v} l={l} aoMudar={aoMudar} />
    </>
  );
}
