"use client";

import { useState } from "react";
import useSWR from "swr";
import { AreaTexto, Aviso, Botao, Campo, Carregando, Cartao, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { moeda, percentual, percentualParaApi } from "@/lib/formato";
import type { ConfigVenda as Config, ModelosVenda, TipoDocumentoVenda } from "@/lib/tipos";
import { parcelaPrice } from "@/lib/venda";

// Só para mostrar a conta na tela; não é dado da loja.
const EXEMPLO = { valor: 1000000, parcelas: 10 }; // R$ 10.000,00 em 10×

function Crediario({ c, aoSalvar }: { c: Config; aoSalvar: (c: Config) => void }) {
  const [taxa, setTaxa] = useState(() => Number(c.crediario_taxa_mes).toLocaleString("pt-BR"));
  const [dias, setDias] = useState(c.garantia_dias?.toString() ?? "");
  const [km, setKm] = useState(c.garantia_km?.toString() ?? "");
  const [cobertura, setCobertura] = useState(c.garantia_cobertura ?? "");
  const [salvo, setSalvo] = useState(false);
  const acao = useAcao();
  const taxaApi = percentualParaApi(taxa);
  const taxaInvalida = taxa.trim() !== "" && (taxaApi === null || Number(taxaApi) > 10);
  const parcela = taxaApi !== null ? parcelaPrice(EXEMPLO.valor, Number(taxaApi), EXEMPLO.parcelas) : null;

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    if (taxaApi === null) return;
    setSalvo(false);
    acao.executar(async () => {
      aoSalvar(
        await api<Config>("/configuracoes/venda", {
          metodo: "PUT",
          corpo: {
            crediario_taxa_mes: taxaApi,
            garantia_dias: dias ? Number(dias) : null,
            garantia_km: km ? Number(km) : null,
            garantia_cobertura: cobertura.trim() || null,
          },
        }),
      );
      setSalvo(true);
    });
  }

  return (
    <form onSubmit={salvar} className="space-y-4">
      <div>
        <h3 className="text-lg font-semibold">Crediário (parcelado na loja)</h3>
        <p className="mt-1 text-sm text-suave">
          Juros ao mês da venda parcelada na loja, pela Tabela Price. Com 0, as parcelas são sem juros. Cada venda guarda a
          taxa do dia; mudar aqui não altera carnês já criados.
        </p>
      </div>
      <Campo
        rotulo="Taxa do crediário (% ao mês)"
        inputMode="decimal"
        className="sm:max-w-xs"
        value={taxa}
        onChange={(e) => {
          setSalvo(false);
          setTaxa(e.target.value.replace(/[^\d.,]/g, ""));
        }}
        dica={taxaInvalida ? "Informe um percentual de 0 a 10, com até duas casas." : undefined}
      />
      {parcela !== null && (
        <p className="num rounded-bloco bg-gelo px-5 py-3.5 text-sm">
          Exemplo ilustrativo: {moeda(EXEMPLO.valor / 100)} em {EXEMPLO.parcelas}× ={" "}
          <b className="font-semibold">{moeda(parcela / 100)}</b> por mês ({moeda((parcela * EXEMPLO.parcelas) / 100)} no total
          {Number(taxaApi) > 0 ? `, ${percentual(taxaApi ?? 0)} ao mês` : ", sem juros"}).
        </p>
      )}

      <div className="divisor mt-8 pt-6">
        <h3 className="text-lg font-semibold">Garantia</h3>
        <p className="mt-1 text-sm text-suave">
          Vai no termo de garantia e no contrato. Deixe dias ou km vazio se não usar. Confirme o prazo e a cobertura com o
          advogado da loja.
        </p>
      </div>
      <div className="grid grid-cols-2 items-end gap-4 sm:max-w-md">
        <Campo
          rotulo="Dias"
          inputMode="numeric"
          value={dias}
          onChange={(e) => {
            setSalvo(false);
            setDias(e.target.value.replace(/\D/g, "").slice(0, 4));
          }}
        />
        <Campo
          rotulo="Km (o que vier primeiro)"
          inputMode="numeric"
          value={km}
          onChange={(e) => {
            setSalvo(false);
            setKm(e.target.value.replace(/\D/g, "").slice(0, 7));
          }}
        />
      </div>
      <Campo
        rotulo="O que a garantia cobre"
        placeholder="Ex.: motor e câmbio"
        maxLength={300}
        value={cobertura}
        onChange={(e) => {
          setSalvo(false);
          setCobertura(e.target.value);
        }}
      />
      <Aviso>{acao.erro}</Aviso>
      {salvo && <Aviso tom="info">Salvo. Vale para as vendas registradas a partir de agora.</Aviso>}
      <Botao type="submit" ocupado={acao.ocupado} disabled={taxaApi === null || taxaInvalida}>
        Salvar crediário e garantia
      </Botao>
    </form>
  );
}

function Modelo({
  m,
  variaveis,
  aoSalvar,
}: {
  m: ModelosVenda["modelos"][number];
  variaveis: Record<string, string>;
  aoSalvar: (n: ModelosVenda) => void;
}) {
  const [texto, setTexto] = useState(m.modelo);
  const [salvo, setSalvo] = useState(false);
  const acao = useAcao();

  function salvar(novo: string | null) {
    setSalvo(false);
    acao.executar(async () => {
      const resposta = await api<ModelosVenda>(`/configuracoes/venda/modelos/${m.tipo}`, {
        metodo: "PUT",
        corpo: { modelo: novo },
      });
      aoSalvar(resposta);
      setTexto(resposta.modelos.find((x) => x.tipo === m.tipo)?.modelo ?? "");
      setSalvo(true);
    });
  }

  return (
    <div className="space-y-3">
      {m.provisorio && (
        <p className="rounded-bloco bg-amarelo/30 px-5 py-3.5 text-sm font-semibold">
          MODELO PROVISÓRIO — revisar com o advogado da loja. Troque o texto pelo do advogado (as variáveis entre chaves são
          preenchidas com a venda) e tire a linha do “modelo provisório”.
        </p>
      )}
      <AreaTexto
        rotulo={`Texto: ${m.titulo.toLowerCase()}`}
        rows={16}
        value={texto}
        onChange={(e) => {
          setSalvo(false);
          setTexto(e.target.value);
        }}
        className="[&_textarea]:font-mono [&_textarea]:text-[13px]"
      />
      <div className="flex flex-wrap gap-1.5">
        {Object.entries(variaveis).map(([nome, descricao]) => (
          <button
            key={nome}
            type="button"
            title={descricao}
            onClick={() => setTexto((t) => `${t}{${nome}}`)}
            className="min-h-11 rounded-full border-[1.5px] lg:min-h-9 border-borda bg-white px-3 font-mono text-xs text-azul transition-colors hover:border-azul"
          >
            {`{${nome}}`}
          </button>
        ))}
      </div>
      <p className="text-xs text-suave">
        Razão social, CNPJ, endereço e cidade da loja vêm da configuração do site (LOJA_*). O que faltar sai marcado para
        preencher na hora de imprimir.
      </p>
      <Aviso>{acao.erro}</Aviso>
      {salvo && <Aviso tom="info">Modelo salvo.</Aviso>}
      <div className="flex flex-wrap gap-2">
        <Botao ocupado={acao.ocupado} onClick={() => salvar(texto)}>
          Salvar modelo
        </Botao>
        {!m.provisorio && (
          <Botao
            tom="fantasma"
            ocupado={acao.ocupado}
            onClick={() => {
              if (confirm("Voltar ao modelo provisório do sistema?")) salvar(null);
            }}
          >
            Voltar ao provisório
          </Botao>
        )}
      </div>
    </div>
  );
}

/** Configurações da venda (só o dono): crediário, garantia e os modelos dos documentos. */
export function ConfigVenda() {
  const { data, error, mutate } = useSWR<ModelosVenda>("/configuracoes/venda/modelos", buscar);
  const [aba, setAba] = useState<TipoDocumentoVenda>("contrato");
  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!data) return <Carregando />;
  const atual = data.modelos.find((m) => m.tipo === aba) ?? data.modelos[0];

  return (
    <Cartao className="pad-cartao">
      <h2 className="titulo-display text-[26px] sm:text-[28px]">Venda: crediário, garantia e documentos</h2>
      <div className="mt-6">
        <Crediario
          c={data.configuracao}
          aoSalvar={(c) => mutate({ ...data, configuracao: c }, { revalidate: false })}
        />
      </div>
      <h3 className="divisor mt-8 pt-6 text-lg font-semibold">Contrato, recibo e termo de garantia</h3>
      <p className="mb-4 mt-1 text-sm text-suave">
        Gerados em cada venda (botões “Contrato”, “Recibo” e “Termo de garantia”), preenchidos com os dados da venda e
        prontos para imprimir ou salvar em PDF.
      </p>
      <div role="tablist" className="mb-4 flex flex-wrap gap-2">
        {data.modelos.map((m) => (
          <button
            key={m.tipo}
            type="button"
            role="tab"
            aria-selected={m.tipo === aba}
            onClick={() => setAba(m.tipo)}
            className={`min-h-11 rounded-full border-[1.5px] px-4 text-sm font-medium transition-colors lg:min-h-9 ${
              m.tipo === aba ? "border-azul bg-azul text-white" : "border-borda bg-white hover:border-tinta"
            }`}
          >
            {m.titulo}
          </button>
        ))}
      </div>
      <Modelo
        key={atual.tipo}
        m={atual}
        variaveis={data.variaveis}
        aoSalvar={(n) => mutate(n, { revalidate: false })}
      />
    </Cartao>
  );
}
