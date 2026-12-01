"use client";

import { useState } from "react";
import useSWR from "swr";
import { usePode } from "@/components/Sessao";
import { AreaTexto, Aviso, Botao, Campo, CampoValor, Etiqueta, Modal, useAcao } from "@/components/ui";
import { api } from "@/lib/api";
import { ORIGEM_ENCARGOS, data, hojeIso, moeda, somarDias, valorParaApi } from "@/lib/formato";
import type { Acordo, CobrancaDetalhe, PagamentoAcordo, PropostaAcordo, SimulacaoAcordo } from "@/lib/tipos";

/** "Entrada de R$ 1.500,00 em 03/12/2026 + 3× R$ 1.540,00 (a 1ª em 03/01/2027)" */
export function descreverPagamentos(pagamentos: PagamentoAcordo[]): string {
  const entrada = pagamentos.find((p) => p.entrada);
  const parcelas = pagamentos.filter((p) => !p.entrada);
  const partes: string[] = [];
  if (entrada) partes.push(`entrada de ${moeda(entrada.valor)} em ${data(entrada.vencimento)}`);
  if (parcelas.length) {
    const iguais = parcelas.every((p) => p.valor === parcelas[parcelas.length - 1].valor);
    const valor = iguais ? moeda(parcelas[0].valor) : `${moeda(parcelas[0].valor)} e ${moeda(parcelas[parcelas.length - 1].valor)}`;
    partes.push(`${parcelas.length}× ${valor} (a 1ª em ${data(parcelas[0].vencimento)})`);
  }
  if (!parcelas.length && entrada) return `À vista: ${moeda(entrada.valor)} em ${data(entrada.vencimento)}`;
  const texto = partes.join(" + ");
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

export function TabelaPagamentos({ pagamentos }: { pagamentos: PagamentoAcordo[] }) {
  const comEntrada = pagamentos.some((p) => p.entrada);
  const total = pagamentos.length - (comEntrada ? 1 : 0);
  return (
    <table className="num w-full text-sm">
      <tbody className="divide-y divide-borda">
        {pagamentos.map((p) => (
          <tr key={p.numero}>
            <td className="py-1.5">{p.entrada ? "Entrada" : `Parcela ${p.numero - (comEntrada ? 1 : 0)}/${total}`}</td>
            <td className="py-1.5 text-suave">{data(p.vencimento)}</td>
            <td className="py-1.5 text-right font-semibold">{moeda(p.valor)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Linha({ rotulo, valor, detalhe, forte }: { rotulo: string; valor: string; detalhe?: string; forte?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1">
      <span className="text-sm">
        {rotulo}
        {detalhe && <span className="block text-xs text-suave">{detalhe}</span>}
      </span>
      <span className={`num shrink-0 ${forte ? "text-lg font-bold" : "font-semibold"}`}>{valor}</span>
    </div>
  );
}

const simular = ([caminho, corpo]: [string, string]) =>
  api<SimulacaoAcordo>(caminho, { metodo: "POST", corpo: JSON.parse(corpo) });

/** Simulador de acordo: escolhe parcelas, entrada, nº de parcelas e desconto nos juros/multa;
 * mostra o resultado e se está dentro da alçada. Registra, envia ao dono ou contrapropõe. */
export function SimuladorAcordo({
  venda,
  contrapropostaDe,
  aoFechar,
  aoConcluir,
}: {
  venda: CobrancaDetalhe;
  contrapropostaDe?: Acordo;
  aoFechar: () => void;
  aoConcluir: (acordo: Acordo) => void;
}) {
  const pode = usePode();
  const doDono = pode("cobranca.aprovar_acordo");
  const statusAcordo = new Map(venda.acordos.map((a) => [a.id, a.status]));
  const negociaveis = venda.parcelas.filter(
    (p) =>
      (p.situacao === "aberta" || p.situacao === "vencida") &&
      (p.acordo_id === null || statusAcordo.get(p.acordo_id) === "quebrado"),
  );
  const [escolhidas, setEscolhidas] = useState<number[]>(() =>
    contrapropostaDe
      ? contrapropostaDe.parcelas_originais.map((p) => p.id)
      : negociaveis.filter((p) => p.dias_atraso > 0).map((p) => p.id),
  );
  const [entrada, setEntrada] = useState("");
  const [parcelas, setParcelas] = useState(contrapropostaDe ? String(contrapropostaDe.numero_parcelas) : "3");
  const [desconto, setDesconto] = useState("");
  const [vencEntrada, setVencEntrada] = useState(somarDias(hojeIso(), 2));
  const [primeiro, setPrimeiro] = useState("");
  const [obs, setObs] = useState("");
  const acao = useAcao();

  const proposta: PropostaAcordo = {
    parcela_ids: escolhidas,
    entrada: valorParaApi(entrada) ?? "0",
    parcelas: Number(parcelas || 0),
    desconto: valorParaApi(desconto) ?? "0",
    vencimento_entrada: vencEntrada || null,
    primeiro_vencimento: primeiro || null,
  };
  const { data: s, error, isLoading } = useSWR<SimulacaoAcordo>(
    escolhidas.length ? [`/cobranca/vendas/${venda.venda_id}/acordos/simular`, JSON.stringify(proposta)] : null,
    simular,
    { keepPreviousData: true, revalidateOnFocus: false, shouldRetryOnError: false },
  );
  const valido = s && !error;

  function enviar(aoDono: boolean) {
    acao.executar(async () => {
      const corpo = { ...proposta, obs: obs || null };
      const acordo = contrapropostaDe
        ? await api<Acordo>(`/cobranca/acordos/${contrapropostaDe.id}/contrapropor`, { corpo })
        : await api<Acordo>(`/cobranca/vendas/${venda.venda_id}/acordos`, { corpo: { ...corpo, enviar_ao_dono: aoDono } });
      aoConcluir(acordo);
    });
  }

  const alternar = (id: number) =>
    setEscolhidas((atual) => (atual.includes(id) ? atual.filter((x) => x !== id) : [...atual, id]));

  return (
    <Modal
      largo
      titulo={contrapropostaDe ? `Contraproposta ao acordo nº ${contrapropostaDe.id}` : "Negociar"}
      aoFechar={aoFechar}
    >
      <p className="-mt-3 mb-4 text-sm text-suave">
        {venda.cliente.nome} · {venda.veiculo.descricao}
        {venda.ilustrativa && " · dados ilustrativos (não vai ao Asaas)"}
      </p>

      <fieldset>
        <legend className="mb-1.5 text-sm font-semibold">Parcelas que entram no acordo</legend>
        <ul className="divide-y divide-borda rounded-xl border border-borda">
          {negociaveis.map((p) => (
            <li key={p.id}>
              <label className="flex cursor-pointer items-center gap-3 px-3 py-2.5 text-sm">
                <input
                  type="checkbox"
                  className="size-4 accent-azul"
                  checked={escolhidas.includes(p.id)}
                  onChange={() => alternar(p.id)}
                />
                <span className="num min-w-0 flex-1">
                  {p.rotulo} · {moeda(p.valor)} · vence {data(p.vencimento)}
                </span>
                {p.dias_atraso > 0 && (
                  <Etiqueta cor="vermelho">
                    {p.dias_atraso} {p.dias_atraso === 1 ? "dia" : "dias"}
                  </Etiqueta>
                )}
              </label>
            </li>
          ))}
        </ul>
      </fieldset>

      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <CampoValor
          rotulo="Entrada"
          valor={entrada}
          aoMudar={setEntrada}
          dica={s ? `Mínimo pela política: ${moeda(s.limites.entrada_minima)}` : undefined}
        />
        <Campo
          rotulo="Vencimento da entrada"
          type="date"
          min={hojeIso()}
          max={somarDias(hojeIso(), 10)}
          value={vencEntrada}
          onChange={(e) => setVencEntrada(e.target.value)}
        />
        <Campo
          rotulo="Parcelas (sem a entrada)"
          inputMode="numeric"
          value={parcelas}
          onChange={(e) => setParcelas(e.target.value.replace(/\D/g, "").slice(0, 2))}
          dica={s ? `Até ${s.limites.max_parcelas} pela política; 0 = à vista.` : "0 = à vista."}
        />
        <Campo
          rotulo="1ª parcela em"
          type="date"
          value={primeiro}
          onChange={(e) => setPrimeiro(e.target.value)}
          dica={s ? `Vazio: ${data(s.limites.primeiro_vencimento_padrao)} (pela política).` : undefined}
        />
        <CampoValor
          rotulo="Desconto nos juros e multa"
          valor={desconto}
          aoMudar={setDesconto}
          className="sm:col-span-2"
          dica={
            s
              ? `Nunca sobre o valor das parcelas. Até ${moeda(s.limites.desconto_maximo)} pela política (de ${moeda(s.encargos)} de juros e multa).`
              : "Nunca sobre o valor das parcelas."
          }
        />
      </div>

      <div className="mt-4 rounded-2xl bg-gelo p-4" aria-live="polite">
        {!escolhidas.length ? (
          <p className="text-sm text-suave">Escolha ao menos uma parcela.</p>
        ) : error ? (
          <Aviso>{error instanceof Error ? error.message : "Não foi possível simular."}</Aviso>
        ) : !s ? (
          <p className="text-sm text-suave">{isLoading ? "Calculando…" : ""}</p>
        ) : (
          <>
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-bold uppercase tracking-wider text-suave">Resultado</p>
              <Etiqueta cor={s.dentro_alcada ? "verde" : "laranja"}>
                {s.dentro_alcada ? "Dentro da alçada" : "Fora da alçada"}
              </Etiqueta>
            </div>
            <Linha rotulo="Parcelas em atraso (valor original)" valor={moeda(s.principal)} />
            <Linha
              rotulo="Juros e multa"
              valor={moeda(s.encargos)}
              detalhe={ORIGEM_ENCARGOS[s.encargos_origem] ?? s.encargos_origem}
            />
            {Number(s.desconto) > 0 && <Linha rotulo="Desconto (só nos juros e multa)" valor={`− ${moeda(s.desconto)}`} />}
            <div className="mt-1 border-t border-borda pt-1">
              <Linha rotulo="Total do acordo" valor={moeda(s.total)} forte />
            </div>
            <div className="mt-3 rounded-xl bg-white px-3 py-2">
              <TabelaPagamentos pagamentos={s.pagamentos} />
            </div>
            {s.motivos.length > 0 && (
              <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-laranja">
                {s.motivos.map((m) => (
                  <li key={m}>{m}</li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>

      <AreaTexto
        rotulo={contrapropostaDe ? "Recado para a equipe (opcional)" : "Observação (opcional)"}
        className="mt-4"
        maxLength={500}
        value={obs}
        onChange={(e) => setObs(e.target.value)}
      />
      <div className="mt-3 empty:hidden">
        <Aviso>{acao.erro}</Aviso>
      </div>
      <p className="mt-3 text-xs text-suave">
        O acordo só vale depois que o cliente responder “ACEITO”. Aí as parcelas em atraso são canceladas no Asaas e as
        novas são criadas.
      </p>
      <div className="mt-4 flex flex-wrap justify-end gap-2">
        <Botao tom="neutro" onClick={aoFechar}>
          Voltar
        </Botao>
        {contrapropostaDe ? (
          <Botao disabled={!valido} ocupado={acao.ocupado} onClick={() => enviar(false)}>
            Enviar contraproposta
          </Botao>
        ) : valido && !s.dentro_alcada && !doDono ? (
          <Botao tom="amarelo" ocupado={acao.ocupado} onClick={() => enviar(true)}>
            Enviar ao dono
          </Botao>
        ) : (
          <Botao disabled={!valido} ocupado={acao.ocupado} onClick={() => enviar(false)}>
            {valido && !s.dentro_alcada ? "Registrar (aprovado por você)" : "Registrar acordo"}
          </Botao>
        )}
      </div>
    </Modal>
  );
}
