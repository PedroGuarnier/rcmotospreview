"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { GRUPO, GraficoAsaas, LinhaCobranca, telefoneAsaas } from "@/components/asaas/historico";
import { TrazerParaOSistema } from "@/components/asaas/importacao";
import { LINHA_CLICAVEL, TITULO_SECAO } from "@/components/gestao/visual";
import { Exigir, usePode } from "@/components/Sessao";
import { Aviso, Botao, Campo, Carregando, Cartao, Chip, Etiqueta, Selecao, Titulo, Vazio, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { cpfCnpj, data, dataHora, mesAtual, moeda, numero } from "@/lib/formato";
import type {
  AsaasClientesPagina,
  AsaasMes,
  AsaasCobrancasPagina,
  AsaasHistoricoResumo,
  AsaasSincronizacao,
  GrupoAsaas,
} from "@/lib/tipos";

type Aba = "clientes" | "cobrancas";
type FiltroCliente = "" | "vencidos" | "a_vencer" | "quitados" | "fora_do_sistema";

const FILTROS_CLIENTE: { valor: FiltroCliente; rotulo: string }[] = [
  { valor: "", rotulo: "Todos" },
  { valor: "vencidos", rotulo: "Com parcela vencida" },
  { valor: "a_vencer", rotulo: "Com parcela a vencer" },
  { valor: "quitados", rotulo: "Quitados" },
  { valor: "fora_do_sistema", rotulo: "Com cobrança de fora do sistema" },
];

const GRUPOS: { valor: GrupoAsaas | ""; rotulo: string }[] = [
  { valor: "", rotulo: "Todas" },
  ...(Object.keys(GRUPO) as GrupoAsaas[]).map((g) => ({ valor: g, rotulo: GRUPO[g] })),
];

function quantas(n: number, uma: string, varias: string) {
  return `${numero(n)} ${n === 1 ? uma : varias}`;
}

function Situacao({ resumo }: { resumo: AsaasHistoricoResumo }) {
  const u = resumo.ultima;
  if (!resumo.configurado) {
    return <Aviso>O Asaas não está configurado no servidor (falta a chave). Sem ela não há o que puxar.</Aviso>;
  }
  if (!u) {
    return (
      <Aviso tom="info">
        Ainda não foi puxado nada. Toque em “Puxar do Asaas”: o sistema lê a conta inteira (clientes e todas as
        cobranças, de todas as datas). Pode levar alguns minutos se a conta for grande.
      </Aviso>
    );
  }
  if (u.situacao === "rodando") {
    return <Aviso tom="info">Puxando do Asaas desde {dataHora(u.iniciada_em)}… a tela atualiza sozinha.</Aviso>;
  }
  if (u.situacao === "erro") {
    return (
      <Aviso>
        A última tentativa ({dataHora(u.iniciada_em)}) falhou: {u.erro}
        {resumo.ultima_ok?.terminada_em && <> Os dados abaixo são de {dataHora(resumo.ultima_ok.terminada_em)}.</>}
      </Aviso>
    );
  }
  return (
    <p className="text-sm text-suave">
      Atualizado em {u.terminada_em ? dataHora(u.terminada_em) : "—"}
      {u.por_nome ? ` por ${u.por_nome}` : " (automático)"} · {quantas(u.clientes ?? 0, "cliente", "clientes")} ·{" "}
      {quantas(u.cobrancas ?? 0, "cobrança", "cobranças")}. Atualiza sozinho uma vez por dia.
    </p>
  );
}

/** Um número do topo. Os valores da conta passam de R$ 1 milhão: o cartão nunca quebra o número
 * em duas linhas (no celular ocupa a linha inteira; no computador, quatro lado a lado só na tela
 * larga). */
function Total({
  rotulo,
  valor,
  detalhe,
  destaque,
  cor = "",
}: {
  rotulo: string;
  valor: string;
  detalhe: string;
  destaque?: boolean;
  cor?: string;
}) {
  return (
    <div
      className={`flex min-w-0 flex-col rounded-cartao p-5 sm:p-6 ${
        destaque ? "superficie-destaque fundo-escuro" : "superficie"
      }`}
    >
      <p className={`sobre ${destaque ? "text-amarelo" : "text-suave"}`}>{rotulo}</p>
      <p
        className={`titulo-display num mt-3 whitespace-nowrap text-[28px] leading-none sm:text-[30px] xl:text-[26px] 2xl:text-[30px] ${cor}`}
      >
        {valor}
      </p>
      <p className={`mt-2 text-xs ${destaque ? "text-nevoa" : "text-suave"}`}>{detalhe}</p>
    </div>
  );
}

function Numeros({ resumo }: { resumo: AsaasHistoricoResumo }) {
  const g = resumo.por_grupo;
  const total = (k: GrupoAsaas) => g[k] ?? { quantidade: 0, valor: "0" };
  const fora = resumo.fora_do_sistema;
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:gap-4 xl:grid-cols-4">
      <Total
        destaque
        rotulo="Recebido"
        valor={moeda(total("recebida").valor)}
        detalhe={quantas(total("recebida").quantidade, "cobrança paga", "cobranças pagas")}
      />
      <Total
        rotulo="A vencer"
        valor={moeda(total("a_vencer").valor)}
        detalhe={quantas(total("a_vencer").quantidade, "cobrança", "cobranças")}
      />
      <Total
        rotulo="Vencido"
        cor={Number(total("vencida").valor) > 0 ? "text-vermelho" : ""}
        valor={moeda(total("vencida").valor)}
        detalhe={quantas(total("vencida").quantidade, "cobrança em atraso", "cobranças em atraso")}
      />
      <Total
        rotulo="Só no Asaas"
        valor={fora.quantidade ? quantas(fora.quantidade, "cobrança", "cobranças") : "Nenhuma"}
        detalhe={
          fora.quantidade
            ? `${moeda(fora.valor)} que ainda não ${fora.quantidade === 1 ? "está" : "estão"} no sistema`
            : "Tudo o que está no Asaas também está no sistema"
        }
      />
    </div>
  );
}

function Meses() {
  const { data: meses } = useSWR<AsaasMes[]>("/asaas-historico/meses", buscar);
  if (!meses) return null;
  if (!meses.some((m) => Number(m.recebido) || Number(m.a_receber))) return null;
  return (
    <Cartao className="pad-cartao">
      <h2 className={`${TITULO_SECAO} mb-4`}>Mês a mês</h2>
      <GraficoAsaas meses={meses} mesAtual={mesAtual()} />
    </Cartao>
  );
}

function Clientes() {
  const [busca, setBusca] = useState("");
  const [filtro, setFiltro] = useState<FiltroCliente>("");
  const params = new URLSearchParams();
  if (busca.trim()) params.set("busca", busca.trim());
  if (filtro) params.set("filtro", filtro);
  const { data: pagina, error } = useSWR<AsaasClientesPagina>(`/asaas-historico/clientes?${params}`, buscar, {
    keepPreviousData: true,
  });
  return (
    <>
      <div className="grid gap-3 pb-5 sm:grid-cols-2 sm:gap-4">
        <Campo rotulo="Buscar" placeholder="Nome ou CPF/CNPJ" value={busca} onChange={(e) => setBusca(e.target.value)} />
        <Selecao rotulo="Situação" valor={filtro} aoMudar={setFiltro} opcoes={FILTROS_CLIENTE} />
      </div>
      {error ? (
        <Aviso>{mensagemDe(error)}</Aviso>
      ) : !pagina ? (
        <Carregando />
      ) : pagina.itens.length === 0 ? (
        <Vazio>Nenhum cliente {busca || filtro ? "com esses filtros" : "no histórico ainda"}.</Vazio>
      ) : (
        <>
          <p className="num divisor py-4 text-sm">
            <b>{quantas(pagina.total, "cliente", "clientes")}</b>
            {pagina.total > pagina.itens.length && ` (mostrando ${pagina.itens.length}; use a busca)`}
          </p>
          <div className="lista-pontilhada divisor">
            {pagina.itens.map((c) => (
              <Link
                key={c.id || "sem-codigo"}
                href={`/historico-asaas/cliente/${encodeURIComponent(c.id)}`}
                className={`grid gap-1.5 py-3.5 sm:grid-cols-[1fr_auto] sm:gap-4 ${LINHA_CLICAVEL}`}
              >
                <span className="min-w-0">
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="min-w-0 max-w-full truncate font-semibold">{c.nome}</span>
                    {c.cliente_sistema_id && <Etiqueta cor="azul">Também no sistema</Etiqueta>}
                    {c.excluido && <Etiqueta cor="cinza">Excluído no Asaas</Etiqueta>}
                  </span>
                  <span className="mt-0.5 block truncate text-sm text-suave">
                    {c.cpf_cnpj ? cpfCnpj(c.cpf_cnpj) : "Sem CPF/CNPJ"}
                    {c.telefone && <> · {telefoneAsaas(c.telefone)}</>} ·{" "}
                    {quantas(c.cobrancas, "cobrança", "cobranças")}
                  </span>
                </span>
                <span className="num flex flex-wrap items-baseline gap-x-3 text-sm sm:block sm:text-right">
                  {Number(c.vencido) > 0 && (
                    <b className="block font-semibold text-vermelho">
                      {moeda(c.vencido)} vencido{c.vencidas > 1 ? ` (${c.vencidas})` : ""}
                    </b>
                  )}
                  {Number(c.a_vencer) > 0 && <span className="block">{moeda(c.a_vencer)} a vencer</span>}
                  <span className="block text-suave">{moeda(c.recebido)} recebido</span>
                </span>
              </Link>
            ))}
          </div>
        </>
      )}
    </>
  );
}

function Cobrancas() {
  const pode = usePode();
  const [busca, setBusca] = useState("");
  const [grupo, setGrupo] = useState<GrupoAsaas | "">("");
  const [por, setPor] = useState<"vencimento" | "pagamento">("vencimento");
  const [de, setDe] = useState("");
  const [ate, setAte] = useState("");
  const [fora, setFora] = useState(false);
  const params = new URLSearchParams({ por });
  if (busca.trim()) params.set("busca", busca.trim());
  if (grupo) params.set("grupo", grupo);
  if (de) params.set("de", de);
  if (ate) params.set("ate", ate);
  if (fora) params.set("fora_do_sistema", "true");
  const { data: pagina, error } = useSWR<AsaasCobrancasPagina>(`/asaas-historico/cobrancas?${params}`, buscar, {
    keepPreviousData: true,
  });
  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2 sm:gap-4 lg:grid-cols-3">
        <Campo
          rotulo="Buscar"
          placeholder="Cliente, CPF ou descrição"
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
        />
        <Selecao rotulo="Situação" valor={grupo} aoMudar={setGrupo} opcoes={GRUPOS} />
        <Selecao
          rotulo="Período pela data de"
          valor={por}
          aoMudar={setPor}
          opcoes={[
            { valor: "vencimento", rotulo: "Vencimento" },
            { valor: "pagamento", rotulo: "Pagamento" },
          ]}
        />
        <Campo rotulo="De" type="date" value={de} onChange={(e) => setDe(e.target.value)} />
        <Campo rotulo="Até" type="date" value={ate} onChange={(e) => setAte(e.target.value)} />
        <label className="flex min-h-11 items-center gap-2.5 self-end pb-1 text-sm">
          <input
            type="checkbox"
            checked={fora}
            onChange={(e) => setFora(e.target.checked)}
            className="size-4 accent-azul"
          />
          <span>Só as de fora do sistema</span>
        </label>
      </div>
      {error ? (
        <div className="pt-5">
          <Aviso>{mensagemDe(error)}</Aviso>
        </div>
      ) : !pagina ? (
        <Carregando />
      ) : (
        <>
          <p className="num divisor mt-5 py-4 text-sm">
            <b>{quantas(pagina.total, "cobrança", "cobranças")}</b> · <b>{moeda(pagina.soma)}</b>
            {pagina.total > pagina.itens.length &&
              ` (mostrando as ${pagina.itens.length} mais recentes; use os filtros para achar as outras)`}
          </p>
          {pagina.itens.length === 0 ? (
            <Vazio>Nenhuma cobrança com esses filtros.</Vazio>
          ) : (
            <div className="lista-pontilhada divisor">
              {pagina.itens.map((c) => (
                <LinhaCobranca key={c.id} c={c} comCliente linkVenda={pode("vendas.ver_todas")} />
              ))}
            </div>
          )}
        </>
      )}
    </>
  );
}

function Conteudo() {
  const [aba, setAba] = useState<Aba>("clientes");
  const { data: resumo, error, mutate } = useSWR<AsaasHistoricoResumo>("/asaas-historico/resumo", buscar, {
    // enquanto puxa, confere a cada 3 segundos
    refreshInterval: (r) => (r?.ultima?.situacao === "rodando" ? 3000 : 0),
  });
  const puxar = useAcao();
  const rodando = resumo?.ultima?.situacao === "rodando";

  return (
    <>
      <Titulo
        sobre="Asaas · só leitura"
        acoes={
          resumo?.configurado && (
            <Botao
              ocupado={puxar.ocupado || rodando}
              onClick={() =>
                puxar.executar(async () => {
                  await api<AsaasSincronizacao>("/asaas-historico/sincronizar", { metodo: "POST" });
                  await mutate();
                })
              }
            >
              {rodando ? "Puxando…" : resumo.ultima ? "Atualizar do Asaas" : "Puxar do Asaas"}
            </Botao>
          )
        }
      >
        Histórico do Asaas
      </Titulo>
      {error ? (
        <Aviso>{mensagemDe(error)}</Aviso>
      ) : !resumo ? (
        <Carregando />
      ) : (
        <div className="space-y-4 lg:space-y-6">
          <div className="space-y-3">
            <Aviso>{puxar.erro}</Aviso>
            <Situacao resumo={resumo} />
            {resumo.sandbox && (
              <Aviso tom="info">Conectado ao sandbox do Asaas (dinheiro fictício), não à conta de produção.</Aviso>
            )}
          </div>
          {resumo.cobrancas > 0 && (
            <>
              <Numeros resumo={resumo} />
              <p className="text-xs text-suave">
                Tudo o que está na conta do Asaas, de {data(resumo.primeira_cobranca)} a {data(resumo.ultima_cobranca)}{" "}
                (vencimentos), inclusive o que é de antes do sistema. Nada aqui muda o Asaas.
                {(resumo.por_grupo.estornada || resumo.por_grupo.excluida) && (
                  <>
                    {" "}
                    Também há{" "}
                    {[
                      resumo.por_grupo.estornada &&
                        quantas(resumo.por_grupo.estornada.quantidade, "estornada", "estornadas"),
                      resumo.por_grupo.excluida &&
                        quantas(resumo.por_grupo.excluida.quantidade, "excluída no Asaas", "excluídas no Asaas"),
                    ]
                      .filter(Boolean)
                      .join(" e ")}
                    .
                  </>
                )}
              </p>
              <TrazerParaOSistema />
              <Meses />
              <Cartao className="pad-cartao">
                <div role="tablist" className="-mx-1 mb-5 flex gap-2 overflow-x-auto px-1 pb-1">
                  {(
                    [
                      ["clientes", "Clientes"],
                      ["cobrancas", "Cobranças"],
                    ] as const
                  ).map(([valor, rotulo]) => (
                    <Chip
                      key={valor}
                      role="tab"
                      ativo={aba === valor}
                      aria-selected={aba === valor}
                      aria-pressed={undefined}
                      onClick={() => setAba(valor)}
                    >
                      {rotulo}
                    </Chip>
                  ))}
                </div>
                {aba === "clientes" ? <Clientes /> : <Cobrancas />}
              </Cartao>
            </>
          )}
        </div>
      )}
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="asaas.historico">
      <Conteudo />
    </Exigir>
  );
}
