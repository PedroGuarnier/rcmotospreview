"use client";

import { useState } from "react";
import useSWR from "swr";
import { TITULO_SECAO } from "@/components/gestao/visual";
import { AreaTexto, Aviso, Botao, Campo, Carregando, Cartao, Etiqueta, Selecao, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import {
  ACAO_ETAPA,
  DIAS_SEMANA,
  STATUS_DISPARO,
  data,
  hojeIso,
  rotuloDia,
  somarDias,
} from "@/lib/formato";
import type { AcaoEtapa, DisparoSimulado, EtapaRegua, Regua } from "@/lib/tipos";

// Só para a prévia do texto na tela: valores de exemplo, não são dados da loja.
const EXEMPLO: Record<string, string> = {
  nome: "Maria da Silva",
  primeiro_nome: "Maria",
  valor: "R$ 1.500,00",
  valor_atualizado: "R$ 1.535,00 (com multa e juros)",
  vencimento: "10/12/2026",
  situacao_vencimento: "vence em 3 dias",
  dias_atraso: "0",
  numero: "2",
  total_parcelas: "10",
  veiculo: "Honda CG 160 Fan",
  pix: "00020126…(código Pix de exemplo)",
  link: "https://www.asaas.com/i/exemplo",
};

function previa(texto: string) {
  return texto.replace(/\{(\w+)\}/g, (inteiro, nome: string) => EXEMPLO[nome] ?? inteiro);
}

function Horario({ regua, aoSalvar }: { regua: Regua; aoSalvar: (r: Regua) => void }) {
  const [dias, setDias] = useState(regua.horario.dias_semana);
  const [inicio, setInicio] = useState(String(regua.horario.hora_inicio));
  const [fim, setFim] = useState(String(regua.horario.hora_fim));
  const [feriados, setFeriados] = useState(regua.horario.feriados.map(data).join("\n"));
  const [salvo, setSalvo] = useState(false);
  const acao = useAcao();

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    setSalvo(false);
    acao.executar(async () => {
      const lista = feriados
        .split(/[\n,;]+/)
        .map((f) => f.trim())
        .filter(Boolean)
        .map((f) => {
          const m = f.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
          if (!m) throw new Error(`Feriado inválido: “${f}”. Use DD/MM/AAAA.`);
          return `${m[3]}-${m[2].padStart(2, "0")}-${m[1].padStart(2, "0")}`;
        });
      aoSalvar(
        await api<Regua>("/cobranca/regua/horario", {
          metodo: "PUT",
          corpo: { dias_semana: dias, hora_inicio: Number(inicio), hora_fim: Number(fim), feriados: lista },
        }),
      );
      setSalvo(true);
    });
  }

  const horas = Array.from({ length: 25 }, (_, h) => ({ valor: String(h), rotulo: `${String(h).padStart(2, "0")}h` }));
  return (
    <form onSubmit={salvar} className="space-y-4">
      <div>
        <p className="mb-2 pl-1 text-sm font-semibold">Dias em que a régua dispara</p>
        <div className="flex flex-wrap gap-2">
          {DIAS_SEMANA.map((rotulo, i) => {
            const marcado = dias.includes(i);
            return (
              <button
                key={rotulo}
                type="button"
                aria-pressed={marcado}
                onClick={() => setDias(marcado ? dias.filter((d) => d !== i) : [...dias, i].sort())}
                className={`min-h-11 min-w-14 rounded-full border-[1.5px] px-3 text-sm font-medium transition-colors ${
                  marcado ? "border-tinta bg-tinta text-white" : "border-borda bg-white hover:border-tinta"
                }`}
              >
                {rotulo}
              </button>
            );
          })}
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3 sm:max-w-sm">
        <Selecao rotulo="Começa às" valor={inicio} aoMudar={setInicio} opcoes={horas.slice(0, 24)} />
        <Selecao rotulo="Para às" valor={fim} aoMudar={setFim} opcoes={horas.slice(1)} />
      </div>
      <AreaTexto
        rotulo="Feriados (um por linha, DD/MM/AAAA)"
        placeholder="25/12/2026"
        value={feriados}
        onChange={(e) => setFeriados(e.target.value)}
      />
      <Aviso>{acao.erro}</Aviso>
      {salvo && <Aviso tom="info">Horário salvo.</Aviso>}
      <Botao type="submit" ocupado={acao.ocupado} disabled={dias.length === 0}>
        Salvar horário
      </Botao>
    </form>
  );
}

function EditorEtapa({
  etapa,
  variaveis,
  aoSalvar,
  aoFechar,
}: {
  etapa: EtapaRegua | null;
  variaveis: Record<string, string>;
  aoSalvar: (r: Regua) => void;
  aoFechar: () => void;
}) {
  const [dias, setDias] = useState(String(etapa?.dias ?? 1));
  const [nome, setNome] = useState(etapa?.nome ?? "");
  const [acaoEtapa, setAcaoEtapa] = useState<AcaoEtapa>(etapa?.acao ?? "mensagem");
  const [texto, setTexto] = useState(etapa?.texto ?? "");
  const [ativa, setAtiva] = useState(etapa?.ativa ?? true);
  const acao = useAcao();

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    const corpo = { dias: Number(dias), nome, acao: acaoEtapa, texto, ativa };
    acao.executar(async () => {
      aoSalvar(
        etapa
          ? await api<Regua>(`/cobranca/regua/etapas/${etapa.id}`, { metodo: "PATCH", corpo })
          : await api<Regua>("/cobranca/regua/etapas", { corpo }),
      );
      aoFechar();
    });
  }

  function excluir() {
    if (!etapa || !confirm(`Excluir a etapa “${etapa.nome}”?`)) return;
    acao.executar(async () => {
      aoSalvar(await api<Regua>(`/cobranca/regua/etapas/${etapa.id}`, { metodo: "DELETE" }));
      aoFechar();
    });
  }

  return (
    <form onSubmit={salvar} className="space-y-4 rounded-bloco border-[1.5px] border-azul/40 bg-azul/5 p-4 sm:p-5">
      <div className="grid gap-3 sm:grid-cols-[8rem_1fr_14rem]">
        <Campo
          rotulo="Dia (D±)"
          inputMode="numeric"
          required
          value={dias}
          onChange={(e) => setDias(e.target.value.replace(/[^\d-]/g, ""))}
          dica="−3 = 3 dias antes"
        />
        <Campo rotulo="Nome" required maxLength={60} value={nome} onChange={(e) => setNome(e.target.value)} />
        <Selecao
          rotulo="Ação"
          valor={acaoEtapa}
          aoMudar={setAcaoEtapa}
          opcoes={(Object.keys(ACAO_ETAPA) as AcaoEtapa[]).map((a) => ({ valor: a, rotulo: ACAO_ETAPA[a] }))}
        />
      </div>
      <AreaTexto
        rotulo={acaoEtapa === "mensagem" ? "Texto da mensagem" : "Texto do aviso para a equipe"}
        required
        rows={5}
        maxLength={1500}
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
      />
      <div className="flex flex-wrap gap-1.5">
        {Object.entries(variaveis).map(([nomeVar, descricao]) => (
          <button
            key={nomeVar}
            type="button"
            title={descricao}
            onClick={() => setTexto((t) => `${t}{${nomeVar}}`)}
            className="min-h-11 rounded-full border border-borda bg-white px-3 font-mono text-xs text-azul hover:border-azul lg:min-h-8"
          >
            {`{${nomeVar}}`}
          </button>
        ))}
      </div>
      {texto && (
        <div className="rounded-bloco bg-white p-4 text-sm">
          <p className="sobre mb-1.5 text-suave">Prévia (exemplo ilustrativo)</p>
          <p className="whitespace-pre-line break-words">{previa(texto)}</p>
        </div>
      )}
      <label className="flex min-h-11 items-center gap-2.5 text-sm">
        <input type="checkbox" className="size-4 accent-azul" checked={ativa} onChange={(e) => setAtiva(e.target.checked)} />
        Etapa ativa
      </label>
      <Aviso>{acao.erro}</Aviso>
      <div className="flex flex-wrap justify-between gap-2">
        {etapa ? (
          <Botao tom="perigo" pequeno onClick={excluir} disabled={acao.ocupado}>
            Excluir
          </Botao>
        ) : (
          <span />
        )}
        <div className="flex gap-2">
          <Botao tom="neutro" pequeno onClick={aoFechar}>
            Cancelar
          </Botao>
          <Botao type="submit" pequeno ocupado={acao.ocupado}>
            Salvar etapa
          </Botao>
        </div>
      </div>
    </form>
  );
}

function Simulacao() {
  const [desde, setDesde] = useState(hojeIso());
  const [ate, setAte] = useState(somarDias(hojeIso(), 45));
  const [resultado, setResultado] = useState<DisparoSimulado[] | null>(null);
  const acao = useAcao();

  const porDia = new Map<string, DisparoSimulado[]>();
  for (const d of resultado ?? []) porDia.set(d.dia, [...(porDia.get(d.dia) ?? []), d]);

  return (
    <div>
      <form
        className="flex flex-col gap-3 sm:flex-row sm:items-end"
        onSubmit={(e) => {
          e.preventDefault();
          acao.executar(async () =>
            setResultado(await api<DisparoSimulado[]>("/cobranca/regua/simular", { corpo: { desde, ate } })),
          );
        }}
      >
        <Campo rotulo="De" type="date" required value={desde} onChange={(e) => setDesde(e.target.value)} />
        <Campo rotulo="Até" type="date" required value={ate} onChange={(e) => setAte(e.target.value)} />
        <Botao type="submit" ocupado={acao.ocupado}>
          Simular
        </Botao>
      </form>
      <div className="mt-3 empty:hidden">
        <Aviso>{acao.erro}</Aviso>
      </div>
      {resultado && (
        <div className="mt-4">
          <p className="mb-4 rounded-bloco bg-amarelo/30 px-5 py-3.5 text-sm">
            Simulação: nada foi gravado nem enviado. {resultado.length}{" "}
            {resultado.length === 1 ? "disparo" : "disparos"} no período.
          </p>
          {resultado.length === 0 ? (
            <p className="text-sm text-suave">Nenhuma parcela chega a uma etapa da régua no período.</p>
          ) : (
            <ol className="space-y-4">
              {[...porDia.entries()].map(([dia, itens]) => (
                <li key={dia}>
                  <p className="num mb-2 text-sm font-semibold">{data(dia)}</p>
                  <ul className="space-y-2">
                    {itens.map((d, i) => (
                      <li key={`${d.venda_id}-${d.parcela}-${d.etapa}-${i}`} className="rounded-bloco bg-gelo p-4 text-sm">
                        <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
                          <span className="font-semibold">{d.cliente}</span>
                          <span className="text-suave">
                            venda nº {d.venda_id} · parcela {d.parcela} · {d.etapa} ({rotuloDia(d.etapa_dias)})
                          </span>
                          <Etiqueta cor={d.status === "pausada" ? "cinza" : d.status === "alerta" ? "vermelho" : "azul"}>
                            {STATUS_DISPARO[d.status] ?? d.status}
                          </Etiqueta>
                        </p>
                        {d.texto && <p className="mt-1.5 whitespace-pre-line break-words text-[13px]">{d.texto}</p>}
                        {d.detalhe && <p className="mt-1 text-xs text-suave">{d.detalhe}</p>}
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </div>
  );
}

/** Régua de cobrança: etapas, textos, horário e simulação. Só o dono altera. */
export function ConfigRegua() {
  const { data: regua, error, mutate } = useSWR<Regua>("/cobranca/regua", buscar);
  const [editando, setEditando] = useState<number | "nova" | null>(null);
  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!regua) return <Carregando />;
  const atualizar = (nova: Regua) => mutate(nova, { revalidate: false });

  return (
    <div className="space-y-4 lg:space-y-6">
      <Cartao className="pad-cartao">
        <h2 className={TITULO_SECAO}>Régua de cobrança</h2>
        <p className="mt-2 text-sm text-suave">
          O que o sistema faz com cada parcela em aberto, contando do vencimento. Cada etapa dispara uma vez só por
          parcela, no primeiro dia útil a partir do dia dela. Pausa quando a parcela é paga, com promessa de pagamento
          ativa, com a régua pausada na venda, com contestação ou quando o cliente pede para não receber.
        </p>
        <p className="mt-3 text-sm">
          Canal:{" "}
          {regua.canal === "registro" ? (
            <b className="font-semibold">só registro — o WhatsApp ainda não está ligado; as mensagens ficam gravadas na venda.</b>
          ) : (
            <b>{regua.canal}</b>
          )}
          {!regua.asaas_configurado && <span className="text-vermelho"> · Asaas não configurado (ASAAS_API_KEY).</span>}
        </p>

        <ul className="mt-5 space-y-2">
          {regua.etapas.map((e) =>
            editando === e.id ? (
              <li key={e.id}>
                <EditorEtapa etapa={e} variaveis={regua.variaveis} aoSalvar={atualizar} aoFechar={() => setEditando(null)} />
              </li>
            ) : (
              <li key={e.id}>
                <button
                  type="button"
                  onClick={() => setEditando(e.id)}
                  className={`flex w-full flex-wrap items-start gap-x-3 gap-y-1 rounded-bloco border-[1.5px] p-4 text-left transition-colors hover:border-azul ${
                    e.ativa ? "border-borda bg-white" : "border-transparent bg-gelo opacity-70"
                  }`}
                >
                  <b className="num w-12 shrink-0 font-semibold text-azul">{rotuloDia(e.dias)}</b>
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold">{e.nome}</span>
                      <Etiqueta cor={e.acao === "mensagem" ? "azul" : e.acao === "ligacao" ? "laranja" : "vermelho"}>
                        {ACAO_ETAPA[e.acao]}
                      </Etiqueta>
                      {!e.ativa && <Etiqueta>Desativada</Etiqueta>}
                    </span>
                    <span className="mt-1 line-clamp-2 block text-sm text-suave">{e.texto}</span>
                  </span>
                  <span className="text-xs text-suave">
                    {e.disparos} {e.disparos === 1 ? "disparo" : "disparos"}
                  </span>
                </button>
              </li>
            ),
          )}
        </ul>
        <div className="mt-4">
          {editando === "nova" ? (
            <EditorEtapa etapa={null} variaveis={regua.variaveis} aoSalvar={atualizar} aoFechar={() => setEditando(null)} />
          ) : (
            <Botao tom="neutro" pequeno onClick={() => setEditando("nova")}>
              + Nova etapa
            </Botao>
          )}
        </div>
      </Cartao>

      <Cartao className="pad-cartao">
        <h2 className={TITULO_SECAO}>Horário da cobrança</h2>
        <p className="mb-5 mt-2 text-sm text-suave">
          Fora destes dias e horas (fuso do Piauí) nada é disparado; a etapa sai no próximo dia útil.
        </p>
        <Horario regua={regua} aoSalvar={atualizar} />
      </Cartao>

      {regua.simulacao_permitida && (
        <Cartao className="pad-cartao">
          <h2 className={TITULO_SECAO}>Simular a régua</h2>
          <p className="mb-5 mt-2 text-sm text-suave">
            Roda a régua dia a dia no período, como se as datas tivessem passado, e mostra o que seria enviado. Não
            grava nem envia nada (só existe fora de produção).
          </p>
          <Simulacao />
        </Cartao>
      )}
    </div>
  );
}
