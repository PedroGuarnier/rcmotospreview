"use client";

import { useState } from "react";
import { ConsultaFipe } from "@/components/fipe/ConsultaFipe";
import { Botao, Campo, CampoValor, Selecao } from "@/components/ui";
import { hojeIso, moeda, percentual, somarDias, valorParaApi } from "@/lib/formato";
import type { MeioPagamento, TipoVeiculo } from "@/lib/tipos";
import { MEIO, TIPO_PAGAMENTO, centavos, paraCampo } from "@/lib/venda";
import { CampoDocumento } from "./Comprador";
import { type Parte, type VeiculoTroca, parcelaDe } from "./estado";

const so = (v: string, max: number) => v.replace(/\D/g, "").slice(0, max);

function Cabecalho({ parte, aoRemover }: { parte: Parte; aoRemover?: () => void }) {
  return (
    <div className="mb-4 flex min-h-11 items-center justify-between gap-4 lg:min-h-9">
      <p className="sobre text-azul">{TIPO_PAGAMENTO[parte.tipo]}</p>
      {aoRemover && (
        <Botao tom="fantasma" pequeno onClick={aoRemover} aria-label={`Remover ${TIPO_PAGAMENTO[parte.tipo]}`}>
          Remover
        </Botao>
      )}
    </div>
  );
}

function Entrada({ parte, mudar, dataVenda }: { parte: Parte; mudar: (p: Partial<Parte>) => void; dataVenda: string }) {
  return (
    <div className="grid gap-4 sm:grid-cols-3">
      <CampoValor rotulo="Valor" valor={parte.valor} aoMudar={(valor) => mudar({ valor })} required />
      <Selecao<MeioPagamento | "">
        rotulo="Meio"
        valor={parte.meio}
        aoMudar={(meio) => mudar({ meio })}
        opcoes={[
          { valor: "", rotulo: "Não informado" },
          ...(Object.keys(MEIO) as MeioPagamento[]).map((m) => ({ valor: m, rotulo: MEIO[m] })),
        ]}
      />
      <Campo
        rotulo="Recebido em"
        type="date"
        max={dataVenda}
        value={parte.recebidoEm || dataVenda}
        onChange={(e) => mudar({ recebidoEm: e.target.value === dataVenda ? "" : e.target.value })}
      />
    </div>
  );
}

function Troca({ parte, mudar }: { parte: Parte; mudar: (p: Partial<Parte>) => void }) {
  const t = parte.troca;
  // A consulta à FIPE só começa quando a equipe pede (a API gratuita tem limite diário).
  const [consultandoFipe, setConsultandoFipe] = useState(t.fipe !== null);
  const campo = (nome: Exclude<keyof VeiculoTroca, "tipo" | "fipe">, limpar?: (v: string) => string) => ({
    value: t[nome],
    onChange: (e: React.ChangeEvent<HTMLInputElement>) =>
      mudar({ troca: { ...t, [nome]: limpar ? limpar(e.target.value) : e.target.value } }),
  });
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-[8rem_1fr_1fr]">
        <Selecao<TipoVeiculo>
          rotulo="Tipo"
          valor={t.tipo}
          aoMudar={(tipo) => mudar({ troca: { ...t, tipo } })}
          opcoes={[
            { valor: "moto", rotulo: "Moto" },
            { valor: "carro", rotulo: "Carro" },
          ]}
        />
        <Campo rotulo="Marca" required placeholder="Honda" {...campo("marca")} />
        <Campo rotulo="Modelo" required placeholder="Biz 125" className="col-span-2 sm:col-span-1" {...campo("modelo")} />
      </div>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Campo rotulo="Ano fab." inputMode="numeric" {...campo("ano_fabricacao", (v) => so(v, 4))} />
        <Campo rotulo="Ano modelo" inputMode="numeric" {...campo("ano_modelo", (v) => so(v, 4))} />
        <Campo rotulo="Cor" {...campo("cor")} />
        <Campo rotulo="Km" inputMode="numeric" {...campo("km", (v) => so(v, 7))} />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Campo
          rotulo="Placa"
          placeholder="ABC1D23"
          maxLength={8}
          autoCapitalize="characters"
          {...campo("placa", (v) => v.toUpperCase())}
        />
        <Campo rotulo="Chassi (opcional)" maxLength={17} autoCapitalize="characters" {...campo("chassi", (v) => v.toUpperCase())} />
      </div>
      {/* Avaliação pela tabela FIPE: referência para decidir o valor abaixo; vai para o veículo. */}
      <div className="rounded-bloco bg-gelo p-4 sm:p-5">
        <p className="sobre mb-3 text-suave">Avaliação FIPE (opcional)</p>
        {consultandoFipe ? (
          <ConsultaFipe
            tipo={t.tipo}
            tipoFixo
            sugestao={{ marca: t.marca, modelo: t.modelo, ano: Number(t.ano_modelo) || null }}
            comparar={[{ rotulo: "Avaliação", valor: valorParaApi(parte.valor) }]}
            aoEscolher={(fipe) => mudar({ troca: { ...t, fipe } })}
          />
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="min-w-0 flex-1 basis-56 text-sm text-suave">
              Compare a avaliação com a tabela FIPE do mês. Fica guardada no veículo.
            </p>
            <Botao tom="neutro" pequeno onClick={() => setConsultandoFipe(true)}>
              Consultar FIPE
            </Botao>
          </div>
        )}
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <CampoValor
          rotulo="Valor da avaliação"
          valor={parte.valor}
          aoMudar={(valor) => mudar({ valor })}
          required
          dica="Entra no estoque como valor de compra."
        />
        <Campo
          rotulo="Observação (opcional)"
          maxLength={300}
          placeholder="Ex.: pneu traseiro gasto"
          value={parte.observacao}
          onChange={(e) => mudar({ observacao: e.target.value })}
        />
      </div>
    </div>
  );
}

function Financiamento({ parte, mudar }: { parte: Parte; mudar: (p: Partial<Parte>) => void }) {
  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <Campo
          rotulo="Banco / financeira"
          required
          maxLength={80}
          value={parte.banco}
          onChange={(e) => mudar({ banco: e.target.value })}
        />
        <CampoValor rotulo="Valor financiado" valor={parte.valor} aoMudar={(valor) => mudar({ valor })} required />
      </div>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
        <Campo
          rotulo="Parcelas no banco"
          inputMode="numeric"
          placeholder="opcional"
          value={parte.parcelasBanco}
          onChange={(e) => mudar({ parcelasBanco: so(e.target.value, 3) })}
        />
        <CampoValor
          rotulo="Parcela no banco"
          valor={parte.valorParcelaBanco}
          aoMudar={(valorParcelaBanco) => mudar({ valorParcelaBanco })}
        />
        <Campo
          rotulo="Contrato do gravame"
          className="col-span-2 sm:col-span-1"
          placeholder="opcional"
          maxLength={60}
          value={parte.contrato}
          onChange={(e) => mudar({ contrato: e.target.value })}
        />
      </div>
      <p className="text-xs text-suave">O banco e o contrato vão para o gravame na linha do veículo.</p>
    </div>
  );
}

function Parcelado({
  parte,
  mudar,
  taxaMes,
  dataVenda,
  precisaCpf,
  cpf,
  aoMudarCpf,
}: {
  parte: Parte;
  mudar: (p: Partial<Parte>) => void;
  taxaMes: number;
  dataVenda: string;
  precisaCpf: boolean;
  cpf: string;
  aoMudarCpf: (v: string) => void;
}) {
  const n = Number(parte.parcelas) || 0;
  const principal = centavos(parte.valor) ?? 0;
  const { valor: parcela, calculada } = parcelaDe(parte, taxaMes);
  const total = parcela * n;
  const acrescimo = total - principal;
  const curta = n > 0 && total < principal;
  const vencimento = parte.vencimento || somarDias(dataVenda, 30);
  const amanhaDaVenda = somarDias(dataVenda, 1);
  const minimoVencimento = amanhaDaVenda > hojeIso() ? amanhaDaVenda : hojeIso();
  const vencimentoPassado = vencimento < hojeIso();
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-4 sm:grid-cols-3">
        <CampoValor
          rotulo="Valor parcelado"
          className="col-span-2 sm:col-span-1"
          valor={parte.valor}
          aoMudar={(valor) => mudar({ valor })}
          required
        />
        <Campo
          rotulo="Nº de parcelas"
          inputMode="numeric"
          required
          value={parte.parcelas}
          onChange={(e) => mudar({ parcelas: so(e.target.value, 3) })}
        />
        <Campo
          rotulo="1º vencimento"
          type="date"
          required
          min={minimoVencimento}
          value={vencimento}
          onChange={(e) => mudar({ vencimento: e.target.value })}
          aria-invalid={vencimentoPassado ? true : undefined}
          // Venda lançada com data antiga: o padrão (venda + 30 dias) pode já ter passado, e o
          // Asaas não cria carnê com vencimento no passado.
          dica={vencimentoPassado ? "Já passou: escolha uma data a partir de hoje." : undefined}
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <CampoValor
          rotulo="Valor da parcela"
          valor={parte.valorParcela || (n > 0 && principal > 0 ? paraCampo(calculada) : "")}
          // igual à calculada (inclusive ao sair do campo sem mudar): continua "calculada"
          aoMudar={(v) => mudar({ valorParcela: centavos(v) === calculada ? "" : v })}
          dica={
            parte.valorParcela
              ? "Digitado à mão."
              : `Calculado: ${taxaMes > 0 ? `Tabela Price, ${percentual(taxaMes)} ao mês` : "sem juros"}.`
          }
        />
        <div className="self-start rounded-bloco bg-gelo px-5 py-3.5 text-sm sm:mt-7">
          {n > 0 && principal > 0 ? (
            <>
              <p className="num">
                Total do carnê: <b className="font-semibold">{moeda(total / 100)}</b>
              </p>
              <p className={`num text-xs ${curta ? "font-semibold text-vermelho" : "text-suave"}`}>
                {curta
                  ? `Não cobre o valor parcelado: a parcela mínima é ${moeda(Math.ceil(principal / n) / 100)}.`
                  : acrescimo > 0
                    ? `${moeda(acrescimo / 100)} acima do valor parcelado (${
                        taxaMes > 0 && !parte.valorParcela ? "juros" : "arredondamento"
                      }).`
                    : "Igual ao valor parcelado."}
              </p>
            </>
          ) : (
            <p className="text-suave">Informe o valor e o número de parcelas.</p>
          )}
        </div>
      </div>
      {parte.valorParcela && (
        <Botao tom="fantasma" pequeno onClick={() => mudar({ valorParcela: "" })}>
          Voltar à parcela calculada
        </Botao>
      )}
      {precisaCpf && (
        <CampoDocumento
          valor={cpf}
          aoMudar={aoMudarCpf}
          rotulo="CPF/CNPJ do comprador"
          obrigatorio
          dica="Obrigatório no parcelado: o carnê no Asaas precisa dele."
        />
      )}
      <p className="text-xs text-suave">
        Carnê no Asaas com parcelas iguais, arredondadas para cima no centavo.{" "}
        {taxaMes > 0
          ? `Taxa do crediário: ${percentual(taxaMes)} ao mês.`
          : "Sem juros (o dono configura a taxa do crediário em Configurações)."}{" "}
        Juros e multa por atraso seguem a configuração da cobrança.
      </p>
    </div>
  );
}

export function EditorParte(props: {
  parte: Parte;
  mudar: (p: Partial<Parte>) => void;
  aoRemover?: () => void;
  taxaMes: number;
  dataVenda: string;
  precisaCpf: boolean;
  cpf: string;
  aoMudarCpf: (v: string) => void;
}) {
  const { parte, mudar } = props;
  return (
    <div className="superficie pad-cartao">
      <Cabecalho parte={parte} aoRemover={props.aoRemover} />
      {parte.tipo === "entrada" && <Entrada parte={parte} mudar={mudar} dataVenda={props.dataVenda} />}
      {parte.tipo === "troca" && <Troca parte={parte} mudar={mudar} />}
      {parte.tipo === "financiamento" && <Financiamento parte={parte} mudar={mudar} />}
      {parte.tipo === "parcelado_loja" && (
        <Parcelado
          parte={parte}
          mudar={mudar}
          taxaMes={props.taxaMes}
          dataVenda={props.dataVenda}
          precisaCpf={props.precisaCpf}
          cpf={props.cpf}
          aoMudarCpf={props.aoMudarCpf}
        />
      )}
    </div>
  );
}

/**
 * "Falta R$ X" / "Sobra R$ X" / "Fechou", como texto colorido no rodapé (sem faixa cheia, para o
 * rodapé preso não tomar a tela do celular). `diferenca` em centavos: valor − soma das partes.
 */
export function Saldo({ diferenca, aoCompletar }: { diferenca: number; aoCompletar?: () => void }) {
  if (diferenca === 0) {
    return (
      <p role="status" className="mr-auto shrink-0 px-2 text-sm font-semibold text-verde sm:px-0">
        <span aria-hidden>✓</span>
        <span aria-hidden className="sm:hidden"> Fechou</span>
        <span className="max-sm:sr-only"> As partes fecham o valor da venda.</span>
      </p>
    );
  }
  const falta = diferenca > 0;
  return (
    <div className="flex basis-full flex-wrap items-center gap-x-2 sm:min-w-0 sm:flex-1 sm:basis-auto">
      <p role="status" className={`num px-2 text-sm font-semibold sm:px-0 ${falta ? "text-laranja" : "text-vermelho"}`}>
        {falta ? (
          <>
            Falta {moeda(diferenca / 100)}
            <span className="max-sm:hidden"> para fechar o valor</span>.
          </>
        ) : (
          <>
            Sobra {moeda(-diferenca / 100)}
            <span className="max-sm:hidden">: as partes passam do valor</span>.
          </>
        )}
      </p>
      {aoCompletar && (
        <Botao pequeno tom="fantasma" aria-label="Ajustar a última parte" onClick={aoCompletar}>
          <span>
            Ajustar<span className="max-sm:hidden"> a última parte</span>
          </span>
        </Botao>
      )}
    </div>
  );
}
