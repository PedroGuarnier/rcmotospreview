"use client";

import { useState } from "react";
import useSWR from "swr";
import { usePode } from "@/components/Sessao";
import {
  AreaTexto,
  Aviso,
  BOTOES_RODAPE,
  Botao,
  Campo,
  CampoValor,
  Etiqueta,
  Modal,
  Selecao,
  useAcao,
} from "@/components/ui";
import { api, buscar } from "@/lib/api";
import {
  REGRA,
  STATUS_COMISSAO,
  data,
  hojeIso,
  moeda,
  normalizarValor,
  regraDescrita,
  valorParaApi,
  valorParaCampo,
} from "@/lib/formato";
import type {
  AcertoForma,
  ComissaoDefinir,
  ComissaoResumo,
  RegraComissao,
  VendedorOpcao,
} from "@/lib/tipos";

/** Regra de comissão em edição: "" = sem comissão. */
export interface EstadoComissao {
  regra: RegraComissao | "";
  valor: string;
}

export function estadoDe(
  regra: RegraComissao | null | undefined,
  valor: string | null | undefined,
): EstadoComissao {
  if (!regra || valor === null || valor === undefined)
    return { regra: "", valor: "" };
  return {
    regra,
    valor:
      regra === "valor_fixo"
        ? valorParaCampo(valor)
        : String(Number(valor)).replace(".", ","),
  };
}

export function comissaoParaApi(e: EstadoComissao): ComissaoDefinir | null {
  if (!e.regra) return null;
  return { regra: e.regra, valor: valorParaApi(e.valor) ?? "" };
}

/** A mesma conta da API (servicos.calcular_comissao), para a prévia na tela. */
export function calcularComissao(
  e: EstadoComissao,
  valorVenda: number,
  lucro: number | null,
): number | null {
  if (!e.regra) return 0;
  const n = Number(normalizarValor(e.valor));
  if (!e.valor || !Number.isFinite(n)) return null;
  if (e.regra === "valor_fixo") return n;
  if (e.regra === "percentual_venda") return Math.round(valorVenda * n) / 100;
  if (lucro === null) return null; // sem custos.ver, a API calcula
  return Math.round(Math.max(lucro, 0) * n) / 100;
}

export function erroComissao(e: EstadoComissao): string | null {
  if (!e.regra) return null;
  const n = Number(normalizarValor(e.valor));
  if (!e.valor || !Number.isFinite(n))
    return e.regra === "valor_fixo"
      ? "Informe o valor da comissão."
      : "Informe o percentual.";
  if (e.regra !== "valor_fixo" && n > 100)
    return "O percentual não pode passar de 100%.";
  return null;
}

export function CamposComissao({
  estado,
  aoMudar,
  className = "grid gap-3 sm:grid-cols-2",
}: {
  estado: EstadoComissao;
  aoMudar: (e: EstadoComissao) => void;
  className?: string;
}) {
  return (
    <div className={className}>
      <Selecao
        rotulo="Comissão desta venda"
        valor={estado.regra}
        aoMudar={(regra) =>
          aoMudar({ regra, valor: regra === estado.regra ? estado.valor : "" })
        }
        opcoes={[
          { valor: "", rotulo: "Sem comissão" },
          ...(Object.keys(REGRA) as RegraComissao[]).map((r) => ({
            valor: r,
            rotulo: REGRA[r],
          })),
        ]}
      />
      {estado.regra === "valor_fixo" && (
        <CampoValor
          rotulo="Valor da comissão"
          valor={estado.valor}
          aoMudar={(valor) => aoMudar({ ...estado, valor })}
          required
        />
      )}
      {(estado.regra === "percentual_lucro" ||
        estado.regra === "percentual_venda") && (
        <Campo
          rotulo="Percentual (%)"
          inputMode="decimal"
          required
          placeholder="10"
          value={estado.valor}
          onChange={(e) =>
            aoMudar({
              ...estado,
              valor: e.target.value.replace(/[^\d.,]/g, ""),
            })
          }
        />
      )}
    </div>
  );
}

/** O que a tela precisa da venda para ajustar vendedor e comissão. */
export interface VendaParaComissao {
  id: number;
  valor: string;
  lucro: string | null;
  vendedor: { id: number; nome: string };
  comissao: { regra: RegraComissao; regra_valor: string } | null;
  veiculo?: string;
}

/** Trocar o vendedor e/ou a comissão de uma venda registrada (dono e gerente). */
export function FormVendedorComissao({
  venda,
  aoFechar,
  aoSalvar,
}: {
  venda: VendaParaComissao;
  aoFechar: () => void;
  aoSalvar: () => Promise<unknown>;
}) {
  const { data: vendedores } = useSWR<VendedorOpcao[]>(
    "/usuarios/vendedores",
    buscar,
  );
  const [vendedorId, setVendedorId] = useState(String(venda.vendedor.id));
  const [estado, setEstado] = useState<EstadoComissao>(() =>
    venda.comissao
      ? estadoDe(venda.comissao.regra, venda.comissao.regra_valor)
      : { regra: "", valor: "" },
  );
  const { ocupado, erro, executar } = useAcao();

  // O vendedor atual pode estar desativado: continua na lista para não sumir da tela.
  const opcoes = [...(vendedores ?? [])];
  if (!opcoes.some((v) => v.id === venda.vendedor.id))
    opcoes.unshift({
      ...venda.vendedor,
      comissao_regra: null,
      comissao_valor: null,
    });

  function trocarVendedor(id: string) {
    setVendedorId(id);
    const v = opcoes.find((x) => String(x.id) === id);
    // Vendedor novo: a comissão vem preenchida com a regra dele (dá para mudar).
    if (v && v.id !== venda.vendedor.id)
      setEstado(estadoDe(v.comissao_regra, v.comissao_valor));
  }

  const valorVenda = Number(venda.valor);
  const lucro = venda.lucro === null ? null : Number(venda.lucro);
  const previa = calcularComissao(estado, valorVenda, lucro);
  const invalido = erroComissao(estado);
  const regraDele = opcoes.find((x) => String(x.id) === vendedorId);

  return (
    <Modal titulo="Vendedor e comissão" aoFechar={aoFechar}>
      <form
        className="space-y-4"
        onSubmit={async (e) => {
          e.preventDefault();
          const ok = await executar(async () => {
            await api(`/vendas/${venda.id}/vendedor`, {
              metodo: "PUT",
              corpo: {
                vendedor_id: Number(vendedorId),
                comissao: comissaoParaApi(estado),
              },
            });
            await aoSalvar();
          });
          if (ok) aoFechar();
        }}
      >
        <p className="text-sm text-suave">
          {venda.veiculo ? `${venda.veiculo} · ` : ""}venda de{" "}
          {moeda(venda.valor)}
          {lucro !== null && ` · lucro de ${moeda(lucro)}`}
        </p>
        <Selecao
          rotulo="Quem vendeu"
          valor={vendedorId}
          aoMudar={trocarVendedor}
          opcoes={opcoes.map((v) => ({ valor: String(v.id), rotulo: v.nome }))}
        />
        <CamposComissao estado={estado} aoMudar={setEstado} />
        <p className="pl-1 text-xs leading-relaxed text-suave">
          Vale só para esta venda: a regra do vendedor (em Equipe) não muda.
          {regraDele?.comissao_regra &&
            regraDele.comissao_valor &&
            ` Regra de ${regraDele.nome.split(" ")[0]}: ${regraDescrita(regraDele.comissao_regra, regraDele.comissao_valor)}.`}
        </p>
        {estado.regra && !invalido && (
          <p className="rounded-bloco bg-gelo px-4 py-3 text-sm">
            Comissão:{" "}
            <b className="num font-semibold">
              {previa === null ? "calculada ao salvar" : moeda(previa)}
            </b>
          </p>
        )}
        <Aviso>{erro || (estado.valor ? invalido : null)}</Aviso>
        <div className={BOTOES_RODAPE}>
          <Botao tom="neutro" onClick={aoFechar}>
            Cancelar
          </Botao>
          <Botao type="submit" ocupado={ocupado} disabled={!!invalido}>
            Salvar
          </Botao>
        </div>
      </form>
    </Modal>
  );
}

/** Marcar a comissão como paga, com a data do pagamento (padrão: hoje). */
export function FormPagarComissao({
  comissao,
  aoFechar,
  aoSalvar,
}: {
  comissao: { id: number; valor: string; data_venda: string; vendedor: string };
  aoFechar: () => void;
  aoSalvar: () => Promise<unknown>;
}) {
  const [dia, setDia] = useState(hojeIso());
  const { ocupado, erro, executar } = useAcao();
  return (
    <Modal titulo="Comissão paga" aoFechar={aoFechar}>
      <form
        className="space-y-4"
        onSubmit={async (e) => {
          e.preventDefault();
          const ok = await executar(async () => {
            await api(`/comissoes/${comissao.id}/pagar`, {
              corpo: { data: dia },
            });
            await aoSalvar();
          });
          if (ok) aoFechar();
        }}
      >
        <p className="text-sm">
          <b className="num font-semibold">{moeda(comissao.valor)}</b> para{" "}
          {comissao.vendedor} (venda de {data(comissao.data_venda)}).
        </p>
        <Campo
          rotulo="Pago em"
          type="date"
          required
          min={comissao.data_venda}
          max={hojeIso()}
          value={dia}
          onChange={(e) => setDia(e.target.value)}
        />
        <Aviso>{erro}</Aviso>
        <div className={BOTOES_RODAPE}>
          <Botao tom="neutro" onClick={aoFechar}>
            Cancelar
          </Botao>
          <Botao type="submit" ocupado={ocupado}>
            Marcar paga
          </Botao>
        </div>
      </form>
    </Modal>
  );
}

export const ACERTO: Record<
  AcertoForma,
  { titulo: string; dica: string; curto: string }
> = {
  devolvida: {
    titulo: "O vendedor devolveu",
    dica: "O dinheiro voltou para a loja. Sai dos totais de comissão.",
    curto: "Devolvida pelo vendedor",
  },
  descontada: {
    titulo: "Vai ser descontada",
    dica: "Combinado descontar da próxima comissão. Lance o desconto ao ajustar a próxima.",
    curto: "Descontada da próxima",
  },
  mantida: {
    titulo: "A loja não vai cobrar",
    dica: "O vendedor fica com o valor. Continua nos totais pagos.",
    curto: "Mantida (a loja não cobra)",
  },
};

/** Comissão já paga de uma venda que foi cancelada: o que se fez com o dinheiro. */
export function FormAcertoComissao({
  comissao,
  aoFechar,
  aoSalvar,
}: {
  comissao: {
    id: number;
    valor: string;
    vendedor: string;
    veiculo: string;
    paga_em: string | null;
    cancelada_em: string | null;
    acerto_forma: AcertoForma | null;
    acerto_obs: string | null;
  };
  aoFechar: () => void;
  aoSalvar: () => Promise<unknown>;
}) {
  const [forma, setForma] = useState<AcertoForma | "">(
    comissao.acerto_forma ?? "",
  );
  const [obs, setObs] = useState(comissao.acerto_obs ?? "");
  const { ocupado, erro, executar } = useAcao();
  return (
    <Modal titulo="Acerto da comissão" aoFechar={aoFechar}>
      <form
        className="space-y-4"
        onSubmit={async (e) => {
          e.preventDefault();
          if (!forma) return;
          const ok = await executar(async () => {
            await api(`/comissoes/${comissao.id}/acerto`, {
              corpo: { forma, obs },
            });
            await aoSalvar();
          });
          if (ok) aoFechar();
        }}
      >
        <p className="text-sm">
          A comissão de{" "}
          <b className="num font-semibold">{moeda(comissao.valor)}</b> de{" "}
          {comissao.vendedor} ({comissao.veiculo}) foi paga
          {comissao.paga_em ? ` em ${data(comissao.paga_em.slice(0, 10))}` : ""}
          , e a venda foi cancelada
          {comissao.cancelada_em
            ? ` em ${data(comissao.cancelada_em.slice(0, 10))}`
            : ""}
          . O que foi feito com o valor?
        </p>
        <fieldset className="space-y-2">
          <legend className="sr-only">Acerto</legend>
          {(Object.keys(ACERTO) as AcertoForma[]).map((f) => (
            <label
              key={f}
              className="flex cursor-pointer items-start gap-3 rounded-bloco border-[1.5px] border-borda p-4 text-sm has-[:checked]:border-azul has-[:checked]:bg-azul/5"
            >
              <input
                type="radio"
                name="acerto"
                required
                className="mt-0.5 size-4 accent-azul"
                checked={forma === f}
                onChange={() => setForma(f)}
              />
              <span>
                <b className="font-semibold">{ACERTO[f].titulo}</b>
                <span className="mt-0.5 block text-xs text-suave">
                  {ACERTO[f].dica}
                </span>
              </span>
            </label>
          ))}
        </fieldset>
        <AreaTexto
          rotulo="Observação (opcional)"
          maxLength={300}
          rows={2}
          value={obs}
          onChange={(e) => setObs(e.target.value)}
          placeholder="Ex.: devolveu em Pix no dia 10/12"
        />
        <Aviso>{erro}</Aviso>
        <div className={BOTOES_RODAPE}>
          <Botao tom="neutro" onClick={aoFechar}>
            Cancelar
          </Botao>
          <Botao type="submit" ocupado={ocupado} disabled={!forma}>
            Registrar acerto
          </Botao>
        </div>
      </form>
    </Modal>
  );
}

/** Na página do veículo vendido: quem vendeu e a comissão, com os ajustes de quem pode. */
export function VendedorEComissao({
  venda,
  veiculo,
  aoMudar,
}: {
  venda: {
    id: number;
    data_venda: string;
    valor: string;
    lucro: string | null;
    vendedor: { id: number; nome: string };
    comissao: ComissaoResumo | null;
    comissao_visivel: boolean;
  };
  veiculo: string;
  aoMudar: () => Promise<unknown>;
}) {
  const pode = usePode();
  const [editando, setEditando] = useState(false);
  const [pagando, setPagando] = useState(false);
  const { ocupado, erro, executar } = useAcao();
  const c = venda.comissao;
  const paga = c?.status === "paga";
  const define = pode("comissoes.definir");

  return (
    <div className="divisor mt-4 pt-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <dl className="min-w-0 space-y-1.5 text-sm">
          <div className="flex flex-wrap gap-x-2">
            <dt className="text-suave">Vendedor:</dt>
            <dd className="font-semibold">{venda.vendedor.nome}</dd>
          </div>
          {venda.comissao_visivel && (
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <dt className="text-suave">Comissão:</dt>
              {c ? (
                <dd className="flex flex-wrap items-center gap-2">
                  <b className="num font-semibold">{moeda(c.valor)}</b>
                  <span className="text-suave">
                    ({regraDescrita(c.regra, c.regra_valor)})
                  </span>
                  <Etiqueta cor={paga ? "verde" : "amarelo"}>
                    {paga && c.paga_em
                      ? `Paga em ${data(c.paga_em.slice(0, 10))}`
                      : STATUS_COMISSAO[c.status]}
                  </Etiqueta>
                </dd>
              ) : (
                <dd className="text-suave">sem comissão nesta venda</dd>
              )}
            </div>
          )}
        </dl>
        <div className="flex flex-wrap gap-2">
          {define && !paga && (
            <Botao tom="neutro" pequeno onClick={() => setEditando(true)}>
              {c ? "Alterar vendedor ou comissão" : "Definir comissão"}
            </Botao>
          )}
          {pode("comissoes.pagar") && c?.status === "pendente" && (
            <Botao tom="secundario" pequeno onClick={() => setPagando(true)}>
              Marcar paga
            </Botao>
          )}
          {pode("comissoes.pagar") && paga && (
            <Botao
              tom="fantasma"
              pequeno
              disabled={ocupado}
              onClick={() =>
                executar(async () => {
                  await api(`/comissoes/${c.id}/desfazer-pagamento`, {
                    metodo: "POST",
                  });
                  await aoMudar();
                })
              }
            >
              Desfazer pagamento
            </Botao>
          )}
        </div>
      </div>
      {define && paga && (
        <p className="mt-2 text-xs text-suave">
          Comissão paga: para mudar o vendedor ou o valor, desfaça o pagamento
          antes.
        </p>
      )}
      <div className="mt-2 empty:hidden">
        <Aviso>{erro}</Aviso>
      </div>
      {editando && (
        <FormVendedorComissao
          venda={{
            ...venda,
            veiculo,
            comissao: c ? { regra: c.regra, regra_valor: c.regra_valor } : null,
          }}
          aoFechar={() => setEditando(false)}
          aoSalvar={aoMudar}
        />
      )}
      {pagando && c && (
        <FormPagarComissao
          comissao={{
            id: c.id,
            valor: c.valor,
            data_venda: venda.data_venda,
            vendedor: venda.vendedor.nome,
          }}
          aoFechar={() => setPagando(false)}
          aoSalvar={aoMudar}
        />
      )}
    </div>
  );
}
