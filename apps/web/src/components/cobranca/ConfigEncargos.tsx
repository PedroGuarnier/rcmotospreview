"use client";

import { useState } from "react";
import useSWR from "swr";
import { TITULO_SECAO } from "@/components/gestao/visual";
import { Aviso, Botao, Campo, CampoValor, Carregando, Cartao, Selecao, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { moeda, percentualParaApi, valorParaApi, valorParaCampo } from "@/lib/formato";
import type { DivisaoAcordo, EncargosConfig, PoliticaAcordo, TipoDesconto } from "@/lib/tipos";

/** "2.00" → "2" para o campo; vazio fica vazio. */
function pctCampo(valor: string | null | undefined): string {
  return valor === null || valor === undefined ? "" : Number(valor).toLocaleString("pt-BR");
}

/** Campo de percentual: vazio → null; inválido → undefined. */
function pctApi(texto: string): string | null | undefined {
  if (!texto.trim()) return null;
  return percentualParaApi(texto) ?? undefined;
}

function CampoPct(props: {
  rotulo: string;
  valor: string;
  aoMudar: (v: string) => void;
  dica?: string;
  placeholder?: string;
}) {
  return (
    <Campo
      rotulo={props.rotulo}
      inputMode="decimal"
      placeholder={props.placeholder ?? "vazio = não cobra"}
      value={props.valor}
      onChange={(e) => props.aoMudar(e.target.value.replace(/[^\d.,]/g, ""))}
      dica={props.dica}
    />
  );
}

type Desconto = "" | TipoDesconto;

function Encargos({ atual, aoSalvar }: { atual: EncargosConfig; aoSalvar: (e: EncargosConfig) => void }) {
  const [multa, setMulta] = useState(pctCampo(atual.multa_percentual));
  const [juros, setJuros] = useState(pctCampo(atual.juros_mes_percentual));
  const [tipo, setTipo] = useState<Desconto>(atual.desconto_tipo ?? "");
  const [desconto, setDesconto] = useState(
    atual.desconto_tipo === "fixo" ? valorParaCampo(atual.desconto_valor) : pctCampo(atual.desconto_valor),
  );
  const [dias, setDias] = useState(String(atual.desconto_dias ?? 0));
  const [salvo, setSalvo] = useState(false);
  const acao = useAcao();

  const multaApi = pctApi(multa);
  const jurosApi = pctApi(juros);
  const descontoApi = tipo === "" ? null : tipo === "fixo" ? valorParaApi(desconto) : (pctApi(desconto) ?? null);
  const invalido =
    multaApi === undefined || jurosApi === undefined || (tipo !== "" && !descontoApi) || !/^\d{1,2}$/.test(dias);

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    if (invalido) return;
    setSalvo(false);
    acao.executar(async () => {
      aoSalvar(
        await api<EncargosConfig>("/cobranca/encargos", {
          metodo: "PUT",
          corpo: {
            multa_percentual: multaApi,
            juros_mes_percentual: jurosApi,
            desconto_tipo: tipo || null,
            desconto_valor: descontoApi,
            desconto_dias: tipo ? Number(dias) : null,
          },
        }),
      );
      setSalvo(true);
    });
  }

  // Exemplo só para entender a conta (ilustrativo): quem calcula de verdade é o Asaas.
  const exemplo = 1500;
  const exemploMulta = multaApi ? (exemplo * Number(multaApi)) / 100 : 0;
  const exemploJuros = jurosApi ? (((exemplo * Number(jurosApi)) / 100) * 10) / 30 : 0;

  return (
    <form onSubmit={salvar} className="space-y-4" onChange={() => setSalvo(false)}>
      <div className="grid gap-3 sm:grid-cols-2">
        <CampoPct
          rotulo="Multa por atraso (%)"
          valor={multa}
          aoMudar={setMulta}
          dica="No máximo 2% da parcela (Código de Defesa do Consumidor, art. 52, § 1º)."
        />
        <CampoPct
          rotulo="Juros de mora (% ao mês)"
          valor={juros}
          aoMudar={setJuros}
          dica="No máximo 1% ao mês, contado por dia de atraso: acima disso, com consumidor, tende a ser abusivo."
        />
      </div>
      <div className="grid gap-3 sm:grid-cols-[12rem_1fr_10rem]">
        <Selecao
          rotulo="Desconto antecipado"
          valor={tipo}
          aoMudar={(v) => {
            setTipo(v);
            setDesconto("");
          }}
          opcoes={[
            { valor: "", rotulo: "Sem desconto" },
            { valor: "percentual", rotulo: "Percentual (%)" },
            { valor: "fixo", rotulo: "Valor fixo (R$)" },
          ]}
        />
        {tipo === "fixo" ? (
          <CampoValor rotulo="Desconto por parcela" valor={desconto} aoMudar={setDesconto} dica="Até R$ 2.000,00 e menor que a parcela." />
        ) : (
          <Campo
            rotulo="Desconto (%)"
            inputMode="decimal"
            disabled={tipo === ""}
            value={desconto}
            onChange={(e) => setDesconto(e.target.value.replace(/[^\d.,]/g, ""))}
            dica="Até 20% da parcela."
          />
        )}
        <Campo
          rotulo="Até quantos dias antes"
          inputMode="numeric"
          disabled={tipo === ""}
          value={dias}
          onChange={(e) => setDias(e.target.value.replace(/\D/g, "").slice(0, 2))}
          dica="0 = até o vencimento (máx. 30)."
        />
      </div>
      {(exemploMulta > 0 || exemploJuros > 0) && (
        <p className="num rounded-bloco bg-gelo px-5 py-3.5 text-sm">
          Exemplo ilustrativo: parcela de {moeda(exemplo)} paga com 10 dias de atraso → multa de {moeda(exemploMulta)}{" "}
          + juros de {moeda(exemploJuros)}. Quem calcula e cobra é o Asaas, no Pix e no boleto.
        </p>
      )}
      {invalido && <Aviso>Confira os campos: percentuais com até duas casas e o valor do desconto.</Aviso>}
      <Aviso>{acao.erro}</Aviso>
      {salvo && <Aviso tom="info">Salvo. Vale para os carnês criados a partir de agora.</Aviso>}
      <Botao type="submit" ocupado={acao.ocupado} disabled={invalido}>
        Salvar juros, multa e desconto
      </Botao>
      <ul className="divisor list-disc space-y-1 pl-5 pt-4 text-xs text-suave">
        <li>Campo vazio: nada vai ao Asaas (sem multa, sem juros, sem desconto).</li>
        <li>Cada carnê guarda os valores do dia da venda; mudar aqui não altera carnês antigos.</li>
        <li>Com atraso, a tela da venda e a régua mostram o valor atualizado que o Asaas devolver.</li>
      </ul>
    </form>
  );
}

const DIVISOES: { valor: DivisaoAcordo; rotulo: string }[] = [
  { valor: "mensal", rotulo: "Mensais, logo após a entrada" },
  { valor: "fim_do_carne", rotulo: "Depois do fim do carnê" },
];

function Politica({ atual, aoSalvar }: { atual: PoliticaAcordo; aoSalvar: (p: PoliticaAcordo) => void }) {
  const [maxParcelas, setMaxParcelas] = useState(String(atual.max_parcelas));
  const [divisao, setDivisao] = useState<DivisaoAcordo>(atual.divisao);
  const [desconto, setDesconto] = useState(pctCampo(atual.desconto_max_encargos));
  const [entrada, setEntrada] = useState(pctCampo(atual.entrada_minima));
  const [intervalo, setIntervalo] = useState(String(atual.intervalo_meses));
  const [quebra, setQuebra] = useState(String(atual.dias_quebra));
  const [salvo, setSalvo] = useState(false);
  const acao = useAcao();

  const descontoApi = percentualParaApi(desconto || "0");
  const entradaApi = percentualParaApi(entrada || "0");
  const invalido = !descontoApi || !entradaApi || !maxParcelas || !intervalo || !quebra;

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    if (invalido) return;
    setSalvo(false);
    acao.executar(async () => {
      aoSalvar(
        await api<PoliticaAcordo>("/cobranca/politica-acordo", {
          metodo: "PUT",
          corpo: {
            max_parcelas: Number(maxParcelas),
            divisao,
            desconto_max_encargos: descontoApi,
            entrada_minima: entradaApi,
            intervalo_meses: Number(intervalo),
            dias_quebra: Number(quebra),
          },
        }),
      );
      setSalvo(true);
    });
  }

  const numero = (set: (v: string) => void) => (e: React.ChangeEvent<HTMLInputElement>) => {
    setSalvo(false);
    set(e.target.value.replace(/\D/g, "").slice(0, 2));
  };

  return (
    <form onSubmit={salvar} className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <Campo rotulo="Parcelas no acordo (máximo)" inputMode="numeric" value={maxParcelas} onChange={numero(setMaxParcelas)} dica="Sem contar a entrada. Até 36." />
        <Selecao rotulo="Como dividir o atraso" valor={divisao} aoMudar={setDivisao} opcoes={DIVISOES} />
        <CampoPct
          rotulo="Desconto máximo nos juros e multa (%)"
          valor={desconto}
          aoMudar={setDesconto}
          dica="Só sobre juros e multa: o valor das parcelas nunca tem desconto."
          placeholder="0"
        />
        <CampoPct rotulo="Entrada mínima (% do acordo)" valor={entrada} aoMudar={setEntrada} placeholder="0" />
        <Campo
          rotulo="Um acordo por contrato a cada (meses)"
          inputMode="numeric"
          value={intervalo}
          onChange={numero(setIntervalo)}
          dica="Padrão do contrato: 6 meses."
        />
        <Campo
          rotulo="Acordo quebra com atraso de (dias)"
          inputMode="numeric"
          value={quebra}
          onChange={numero(setQuebra)}
          dica="Parcela do acordo vencida há tantos dias: a régua volta."
        />
      </div>
      <Aviso>{acao.erro}</Aviso>
      {salvo && <Aviso tom="info">Política salva. Vale para as próximas propostas.</Aviso>}
      <Botao type="submit" ocupado={acao.ocupado} disabled={invalido}>
        Salvar política
      </Botao>
      <p className="divisor pt-4 text-xs text-suave">
        Dentro destes limites, financeiro e gerente fecham o acordo. Fora deles, a proposta vira um card para o dono
        aprovar, contrapropor ou recusar. O acordo só vale com o “ACEITO” do cliente.
      </p>
    </form>
  );
}

/** Juros, multa e desconto do carnê e a política de renegociação. Só o dono altera. */
export function ConfigEncargos() {
  const encargos = useSWR<EncargosConfig>("/cobranca/encargos", buscar);
  const politica = useSWR<PoliticaAcordo>("/cobranca/politica-acordo", buscar);
  return (
    <div className="space-y-4 lg:space-y-6">
      <Cartao className="pad-cartao">
        <h2 className={TITULO_SECAO}>Juros, multa e desconto</h2>
        <p className="mb-5 mt-2 text-sm text-suave">
          Enviados ao Asaas em cada carnê novo. O Asaas calcula e cobra no Pix e no boleto; o sistema só mostra o que
          o Asaas devolve.
        </p>
        {encargos.error ? (
          <Aviso>{mensagemDe(encargos.error)}</Aviso>
        ) : !encargos.data ? (
          <Carregando />
        ) : (
          <Encargos atual={encargos.data} aoSalvar={(e) => encargos.mutate(e, { revalidate: false })} />
        )}
      </Cartao>
      <Cartao className="pad-cartao">
        <h2 className={TITULO_SECAO}>Política de renegociação</h2>
        <p className="mb-5 mt-2 text-sm text-suave">A alçada da equipe para fazer acordo com quem está em atraso.</p>
        {politica.error ? (
          <Aviso>{mensagemDe(politica.error)}</Aviso>
        ) : !politica.data ? (
          <Carregando />
        ) : (
          <Politica atual={politica.data} aoSalvar={(p) => politica.mutate(p, { revalidate: false })} />
        )}
      </Cartao>
    </div>
  );
}
