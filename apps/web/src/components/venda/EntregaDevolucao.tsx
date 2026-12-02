"use client";

/**
 * Entrega do veículo (data, hora e km: vão no termo de responsabilidade) e dados da devolução
 * da venda cancelada (vão no termo de devolução). Usados no detalhe da venda.
 */

import { useState } from "react";
import { usePode } from "@/components/Sessao";
import { AreaTexto, Aviso, Botao, Campo, CampoValor, Selecao, useAcao } from "@/components/ui";
import { api } from "@/lib/api";
import { data, hojeIso, moeda, normalizarValor, numero, valorParaCampo } from "@/lib/formato";
import type { Devolucao, DevolucaoEditar, FormaDevolucao, Venda } from "@/lib/tipos";

const FUSO = "America/Fortaleza";

export const FORMA_DEVOLUCAO: Record<FormaDevolucao, string> = {
  pix: "Pix",
  dinheiro: "Dinheiro",
  transferencia: "Transferência bancária",
  estorno_cartao: "Estorno no cartão",
  outro: "Outra (explicar nas observações)",
};

/** Instante ISO → "2026-12-02T14:30" (campo datetime-local, no horário da loja). */
function paraCampoDataHora(iso: string): string {
  return new Intl.DateTimeFormat("sv-SE", {
    timeZone: FUSO,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  })
    .format(new Date(iso))
    .replace(" ", "T");
}

/** Instante ISO → "02/12/2026 às 14h30" (horário da loja). */
export function entregaLegivel(iso: string): string {
  const [dia, hora] = paraCampoDataHora(iso).split("T");
  return `${data(dia)} às ${hora.replace(":", "h")}`;
}

const DISCRETO = "text-sm text-suave";

// ---------- Entrega (termo de responsabilidade)

/** Data/hora e km da entrega, com "Editar entrega" para quem pode. */
export function EntregaDaVenda({ venda, aoAtualizar }: { venda: Venda; aoAtualizar: (v: Venda) => void }) {
  const pode = usePode();
  const podeEditar = pode("vendas.registrar") && (venda.status === "ativa" || pode("vendas.cancelar"));
  const [editando, setEditando] = useState(false);
  const [quando, setQuando] = useState("");
  const [km, setKm] = useState("");
  const acao = useAcao();

  function abrir() {
    setQuando(venda.entregue_em ? paraCampoDataHora(venda.entregue_em) : "");
    setKm(venda.km_entrega?.toString() ?? "");
    acao.limparErro();
    setEditando(true);
  }

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    acao.executar(async () => {
      // sem fuso: a API entende como o horário da loja
      const corpo = { entregue_em: quando || null, km_entrega: km ? Number(km) : null };
      aoAtualizar(await api<Venda>(`/vendas/${venda.id}/entrega`, { metodo: "PATCH", corpo }));
      setEditando(false);
    });
  }

  if (editando) {
    return (
      <form onSubmit={salvar} className="space-y-4 rounded-bloco bg-gelo p-4 sm:p-5">
        <p className="text-sm text-suave">
          Vai no termo de responsabilidade: o comprador responde pelo veículo a partir deste momento.
        </p>
        <div className="grid gap-4 sm:grid-cols-[1fr_10rem]">
          <Campo
            rotulo="Data e hora da entrega"
            type="datetime-local"
            value={quando}
            min={`${venda.data_venda}T00:00`}
            max={`${hojeIso()}T23:59`}
            onChange={(e) => setQuando(e.target.value)}
            dica={`Horário da loja, a partir do dia da venda (${data(venda.data_venda)}). Em branco: sai como linha para preencher à mão.`}
          />
          <Campo
            rotulo="Km na entrega"
            inputMode="numeric"
            value={km}
            onChange={(e) => setKm(e.target.value.replace(/\D/g, "").slice(0, 7))}
          />
        </div>
        <Aviso>{acao.erro}</Aviso>
        <div className="flex flex-wrap justify-end gap-2">
          <Botao tom="neutro" pequeno onClick={() => setEditando(false)}>
            Voltar
          </Botao>
          <Botao pequeno type="submit" ocupado={acao.ocupado}>
            Salvar entrega
          </Botao>
        </div>
      </form>
    );
  }

  return (
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
      <p className="min-w-0 text-sm">
        <span className="block text-suave">Entrega do veículo</span>
        {venda.entregue_em ? (
          <span className="num font-medium">
            {entregaLegivel(venda.entregue_em)}
            {venda.km_entrega !== null && ` · ${numero(venda.km_entrega)} km`}
          </span>
        ) : (
          <span className="font-medium text-laranja">
            Não informada{venda.km_entrega !== null && ` · ${numero(venda.km_entrega)} km`}
          </span>
        )}
      </p>
      {podeEditar && (
        <Botao tom="neutro" pequeno onClick={abrir}>
          {venda.entregue_em ? "Editar entrega" : "Informar entrega"}
        </Botao>
      )}
    </div>
  );
}

// ---------- Devolução (termo de devolução, venda cancelada)

export interface EstadoDevolucao {
  data: string;
  /** "14:30" */
  hora: string;
  km: string;
  devolvido: string;
  forma: FormaDevolucao | "";
  retido: string;
  motivo: string;
  observacoes: string;
  /** venda financiada: como fica o financiamento */
  financiamento: string;
  /** a conta não fecha com o pago e quem preenche confirmou que está certo assim */
  confirmar: boolean;
}

export const DEVOLUCAO_VAZIA: EstadoDevolucao = {
  data: "",
  hora: "",
  km: "",
  devolvido: "",
  forma: "",
  retido: "",
  motivo: "",
  observacoes: "",
  financiamento: "",
  confirmar: false,
};

export function estadoDe(d: Devolucao | null): EstadoDevolucao {
  if (!d) return DEVOLUCAO_VAZIA;
  return {
    data: d.data_devolucao ?? "",
    hora: d.hora_devolucao?.slice(0, 5) ?? "",
    km: d.km_devolucao?.toString() ?? "",
    devolvido: valorParaCampo(d.valor_devolvido),
    forma: d.forma_devolucao ?? "",
    retido: valorParaCampo(d.valor_retido),
    motivo: d.motivo_retencao ?? "",
    observacoes: d.observacoes ?? "",
    financiamento: d.financiamento_situacao ?? "",
    confirmar: false,
  };
}

/** Algum campo preenchido? (no cancelamento, sem nada = não manda a devolução) */
export function temDevolucao(e: EstadoDevolucao): boolean {
  return Object.values(e).some((v) => typeof v === "string" && v.trim() !== "");
}

function valorApi(texto: string): string | null {
  const limpo = normalizarValor(texto);
  return limpo === "" ? null : limpo;
}

/** Centavos (inteiro), para comparar valores sem erro de arredondamento. */
function centavos(valor: string | null | undefined): number | null {
  if (valor === null || valor === undefined || valor === "") return null;
  const n = Number(valor);
  return Number.isFinite(n) ? Math.round(n * 100) : null;
}

/** A conta da devolução: o que o comprador pagou × devolvido + retido (null: sem conta a fazer). */
export function contaDevolucao(e: EstadoDevolucao, valorPago: string | null): { pago: number; total: number } | null {
  const pago = centavos(valorPago);
  const devolvido = centavos(valorApi(e.devolvido));
  if (pago === null || devolvido === null) return null;
  const total = devolvido + (centavos(valorApi(e.retido)) ?? 0);
  return total === pago ? null : { pago, total };
}

/** O que a API espera, ou a frase do problema (para mostrar sem chamar a API). */
export function devolucaoParaApi(e: EstadoDevolucao): DevolucaoEditar | string {
  const devolvido = valorApi(e.devolvido);
  const retido = valorApi(e.retido);
  for (const [rotulo, v] of [
    ["valor devolvido", devolvido],
    ["valor retido", retido],
  ] as const) {
    if (v !== null && !(Number.isFinite(Number(v)) && Number(v) >= 0)) return `Confira o ${rotulo}.`;
  }
  if (retido !== null && Number(retido) > 0 && !e.motivo.trim()) return "Informe o motivo da retenção do valor retido.";
  return {
    data_devolucao: e.data || null,
    hora_devolucao: e.hora || null,
    km_devolucao: e.km ? Number(e.km) : null,
    valor_devolvido: devolvido,
    forma_devolucao: e.forma || null,
    valor_retido: retido,
    motivo_retencao: e.motivo.trim() || null,
    observacoes: e.observacoes.trim() || null,
    financiamento_situacao: e.financiamento.trim() || null,
    confirmar_diferenca: e.confirmar,
  };
}

/** Os campos da devolução (todos opcionais), com a conta do que o comprador pagou. */
export function CamposDevolucao({
  valor: e,
  aoMudar,
  venda,
}: {
  valor: EstadoDevolucao;
  aoMudar: (e: EstadoDevolucao) => void;
  /** a venda: data mínima, o que o comprador pagou, km da entrega e financiamento */
  venda: Venda;
}) {
  const mudar = (campo: keyof EstadoDevolucao) => (v: string) =>
    // mexeu num valor: a confirmação da diferença vale para a conta nova, não para a antiga
    aoMudar({ ...e, [campo]: v, confirmar: campo === "devolvido" || campo === "retido" ? false : e.confirmar });
  const retido = Number(valorApi(e.retido) ?? 0) > 0;
  const pago = venda.valor_pago;
  const conta = contaDevolucao(e, pago);
  const kmMenor = e.km !== "" && venda.km_entrega !== null && Number(e.km) < venda.km_entrega;
  const financiada = (venda.pagamentos ?? []).some((p) => p.tipo === "financiamento");
  return (
    <div className="space-y-4">
      {pago !== null && (
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-bloco bg-white px-4 py-3 text-sm">
          <p>
            <span className="text-suave">Pago pelo comprador até agora: </span>
            <b className="num font-semibold">{moeda(pago)}</b>
            <span className="block text-xs text-suave">Entradas e parcelas pagas (financiamento é do banco).</span>
          </p>
          {Number(pago) > 0 && (
            <Botao
              tom="neutro"
              pequeno
              onClick={() => aoMudar({ ...e, devolvido: valorParaCampo(pago), retido: "0", confirmar: false })}
            >
              Devolver tudo
            </Botao>
          )}
        </div>
      )}
      <div className="grid grid-cols-1 items-start gap-4 min-[420px]:grid-cols-2">
        <Campo
          rotulo="Data da devolução"
          type="date"
          value={e.data}
          min={venda.data_venda}
          max={hojeIso()}
          onChange={(ev) => mudar("data")(ev.target.value)}
        />
        <Campo
          rotulo="Hora da devolução"
          type="time"
          value={e.hora}
          onChange={(ev) => mudar("hora")(ev.target.value)}
          dica="Horário da loja: até quando o comprador responde pelo veículo."
        />
        <Campo
          rotulo="Km na devolução"
          inputMode="numeric"
          value={e.km}
          onChange={(ev) => mudar("km")(ev.target.value.replace(/\D/g, "").slice(0, 7))}
          dica={venda.km_entrega !== null ? `Na entrega: ${numero(venda.km_entrega)} km.` : undefined}
        />
        <CampoValor rotulo="Valor devolvido" valor={e.devolvido} aoMudar={mudar("devolvido")} />
        <Selecao<FormaDevolucao | "">
          rotulo="Forma da devolução"
          valor={e.forma}
          aoMudar={mudar("forma")}
          opcoes={[
            { valor: "", rotulo: "Escolha…" },
            ...(Object.keys(FORMA_DEVOLUCAO) as FormaDevolucao[]).map((f) => ({ valor: f, rotulo: FORMA_DEVOLUCAO[f] })),
          ]}
        />
        <CampoValor
          rotulo="Valor retido"
          valor={e.retido}
          aoMudar={mudar("retido")}
          dica="Sem retenção: 0. Em branco: sai no termo para preencher à mão."
        />
      </div>
      {kmMenor && (
        <Aviso tom="info">
          O km da devolução ({numero(Number(e.km))} km) é menor que o da entrega ({numero(venda.km_entrega ?? 0)} km).
          Confira o número.
        </Aviso>
      )}
      {retido && (
        <Campo
          rotulo="Motivo da retenção"
          required
          maxLength={300}
          value={e.motivo}
          onChange={(ev) => mudar("motivo")(ev.target.value)}
          placeholder="Ex.: conserto do para-lama riscado"
        />
      )}
      {conta && (
        <div className="space-y-2 rounded-bloco bg-laranja/10 px-4 py-3 text-sm text-laranja" role="alert">
          <p>
            <b className="font-semibold">A conta não fecha.</b> O comprador pagou {moeda(conta.pago / 100)}; devolvido +
            retido dá {moeda(conta.total / 100)} (diferença de {moeda(Math.abs(conta.total - conta.pago) / 100)}). O termo
            dá quitação: confira os valores.
          </p>
          <label className="flex min-h-11 items-start gap-2.5 text-tinta">
            <input
              type="checkbox"
              className="mt-0.5 size-4 shrink-0 accent-azul"
              checked={e.confirmar}
              onChange={(ev) => aoMudar({ ...e, confirmar: ev.target.checked })}
            />
            Os valores estão certos assim (explique a diferença nas observações).
          </label>
        </div>
      )}
      {financiada && (
        <Campo
          rotulo="Como fica o financiamento"
          maxLength={300}
          value={e.financiamento}
          onChange={(ev) => mudar("financiamento")(ev.target.value)}
          placeholder="Ex.: contrato cancelado pelo banco antes do repasse"
          dica="Quem quita com o banco ou a financeira e a baixa do gravame. Em branco: sai para preencher à mão."
        />
      )}
      <AreaTexto
        rotulo="Estado do veículo e observações"
        maxLength={2000}
        value={e.observacoes}
        onChange={(ev) => mudar("observacoes")(ev.target.value)}
      />
    </div>
  );
}

/** Na venda cancelada: os dados da devolução, com "Informar/Editar devolução" para quem cancela. */
export function DevolucaoDaVenda({ venda, aoAtualizar }: { venda: Venda; aoAtualizar: (v: Venda) => void }) {
  const pode = usePode();
  const [editando, setEditando] = useState(false);
  const [estado, setEstado] = useState<EstadoDevolucao>(DEVOLUCAO_VAZIA);
  const acao = useAcao();
  const d = venda.devolucao;

  function abrir() {
    setEstado(estadoDe(d));
    acao.limparErro();
    setEditando(true);
  }

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    const corpo = devolucaoParaApi(estado);
    acao.executar(async () => {
      if (typeof corpo === "string") throw new Error(corpo);
      if (contaDevolucao(estado, venda.valor_pago) && !estado.confirmar)
        throw new Error("A conta não fecha com o que o comprador pagou: confira os valores ou confirme a diferença.");
      aoAtualizar(await api<Venda>(`/vendas/${venda.id}/devolucao`, { metodo: "PUT", corpo }));
      setEditando(false);
    });
  }

  if (editando) {
    return (
      <form onSubmit={salvar} className="space-y-4 rounded-bloco bg-gelo p-4 sm:p-5">
        <p className="text-sm text-suave">
          Vai no termo de devolução. O que ficar em branco sai como linha para preencher à mão. Nada é estornado no
          Asaas: o termo só registra o que a loja devolveu.
        </p>
        <CamposDevolucao valor={estado} aoMudar={setEstado} venda={venda} />
        <Aviso>{acao.erro}</Aviso>
        <div className="flex flex-wrap justify-end gap-2">
          <Botao tom="neutro" pequeno onClick={() => setEditando(false)}>
            Voltar
          </Botao>
          <Botao pequeno type="submit" ocupado={acao.ocupado}>
            Salvar devolução
          </Botao>
        </div>
      </form>
    );
  }

  const linhas: [string, string][] = d
    ? (
        [
          ["Data", d.data_devolucao ? `${data(d.data_devolucao)}${d.hora_devolucao ? ` às ${d.hora_devolucao.slice(0, 5).replace(":", "h")}` : ""}` : ""],
          ["Km", d.km_devolucao !== null ? `${numero(d.km_devolucao)} km` : ""],
          ["Devolvido", d.valor_devolvido ? moeda(d.valor_devolvido) : ""],
          ["Forma", d.forma_devolucao ? FORMA_DEVOLUCAO[d.forma_devolucao] : ""],
          [
            "Retido",
            d.valor_retido === null
              ? ""
              : Number(d.valor_retido) > 0
                ? `${moeda(d.valor_retido)}${d.motivo_retencao ? ` (${d.motivo_retencao})` : ""}`
                : "nada",
          ],
          ["Financiamento", d.financiamento_situacao ?? ""],
          ["Observações", d.observacoes ?? ""],
        ] as [string, string][]
      ).filter(([, v]) => v)
    : [];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <p className="text-sm">
          <span className="block text-suave">Devolução</span>
          {linhas.length === 0 && <span className="font-medium text-laranja">Dados não informados</span>}
          {venda.valor_pago !== null && (
            <span className="block text-xs text-suave">Pago pelo comprador: {moeda(venda.valor_pago)}</span>
          )}
        </p>
        {pode("vendas.cancelar") && (
          <Botao tom="neutro" pequeno onClick={abrir}>
            {linhas.length ? "Editar devolução" : "Informar devolução"}
          </Botao>
        )}
      </div>
      {linhas.length > 0 && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          {linhas.map(([rotulo, valor]) => (
            <div key={rotulo} className="contents">
              <dt className={DISCRETO}>{rotulo}</dt>
              <dd className="num min-w-0 whitespace-pre-line break-words font-medium">{valor}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}
