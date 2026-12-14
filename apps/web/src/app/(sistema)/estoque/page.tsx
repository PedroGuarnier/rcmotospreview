"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import useSWR from "swr";
import { Exigir, usePode } from "@/components/Sessao";
import { MinhaMeta } from "@/components/gestao/Metas";
import { IlustracaoVeiculo } from "@/components/site/ilustracao";
import { Retornos } from "@/components/interessados/Retornos";
import { Aviso, Botao, CLASSE_CAMPO, Carregando, Etiqueta, Titulo, Vazio, classeBotao, Chip } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { COR_SITUACAO, SITUACAO, moeda, numero, placa } from "@/lib/formato";
import type { BndvPendentes, Situacao, TipoVeiculo, Veiculo } from "@/lib/tipos";

type Filtro = "estoque" | "vendidos" | Situacao;

const FILTROS: { valor: Filtro; rotulo: string }[] = [
  { valor: "estoque", rotulo: "Em estoque" },
  { valor: "a_venda", rotulo: "À venda" },
  { valor: "preparacao", rotulo: "Preparação" },
  { valor: "documentacao", rotulo: "Documentação" },
  { valor: "compra", rotulo: "Compra" },
  { valor: "vendidos", rotulo: "Vendidos" },
];

function CartaoVeiculo({ v, aoVender }: { v: Veiculo; aoVender?: () => void }) {
  return (
    <article className="superficie flex flex-col overflow-hidden border-0">
      <Link href={`/estoque/${v.id}`} className="group block">
        <div className="relative aspect-[4/3] overflow-hidden bg-nevoa/25">
          {v.foto_capa ? (
            // eslint-disable-next-line @next/next/no-img-element -- miniatura já otimizada pela API
            <img src={v.foto_capa} alt="" loading="lazy" className="size-full object-cover" />
          ) : (
            // sem foto: o desenho enviado ou, sem ele, a silhueta do tipo (scooter, trail, sedã…)
            // na cor do cadastro, sobre o "chão" pontilhado; o aviso fica discreto no canto
            <>
              <span aria-hidden className="absolute inset-x-6 bottom-[14%] border-t-[1.5px] border-dotted border-divisor" />
              {v.ilustracao_url ? (
                // eslint-disable-next-line @next/next/no-img-element -- desenho já preparado pela API
                <img
                  src={v.ilustracao_url}
                  alt=""
                  loading="lazy"
                  className="relative size-full object-contain px-6 pb-[9%] pt-14 sm:pt-16"
                />
              ) : (
                <div className="relative flex size-full items-end justify-center px-8 pb-[11%] pt-14 sm:pt-16">
                  <IlustracaoVeiculo
                    tipo={v.tipo}
                    marca={v.marca}
                    modelo={v.modelo}
                    cor={v.cor}
                    className="max-h-full transition-transform duration-300 group-hover:-translate-y-1"
                  />
                </div>
              )}
              <span className="absolute bottom-3 right-4 rounded-full bg-white/80 px-2.5 py-0.5 text-xs text-suave sm:right-5">
                Sem foto
              </span>
            </>
          )}
          <span className="absolute left-4 top-4 flex flex-wrap gap-1.5 sm:left-5 sm:top-5">
            <Etiqueta sobreFoto cor={COR_SITUACAO[v.situacao]}>
              {SITUACAO[v.situacao]}
            </Etiqueta>
            {/* à venda sem laudo: vai para o site sem laudo (permitido, mas a equipe vê) */}
            {v.falta_valor_compra && (
              <Etiqueta sobreFoto cor="laranja">
                Falta valor de compra
              </Etiqueta>
            )}
            {v.situacao === "a_venda" && !v.laudo_valido && (
              <Etiqueta sobreFoto cor="laranja">
                Sem laudo
              </Etiqueta>
            )}
          </span>
        </div>
        <div className="px-5 pt-4 sm:px-6">
          <h2 className="text-[17px] font-semibold leading-snug group-hover:text-azul">
            {v.marca} {v.modelo}
          </h2>
          <p className="mt-1 text-sm text-suave">
            {[v.ano_modelo, v.cor, v.km !== null ? `${numero(v.km)} km` : null, placa(v.placa)]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
      </Link>
      {/* Preço e "Vender" na mesma linha; o custo em linha inteira embaixo (o preço fica na mesma
          altura nos cartões lado a lado, com ou sem botão) */}
      <div className="mt-auto px-5 pb-5 pt-3 sm:px-6 sm:pb-6">
        <div className="flex min-h-11 items-center justify-between gap-3 lg:min-h-9">
          <p className="num text-xl font-semibold">{v.preco_venda ? moeda(v.preco_venda) : "Sem preço"}</p>
          {aoVender && (
            <Botao tom="amarelo" pequeno onClick={aoVender}>
              Vender
            </Botao>
          )}
        </div>
        {v.custo_total !== null && (
          <p className="num mt-0.5 text-xs text-suave">
            Custo {moeda(v.custo_total)}
            {v.lucro_previsto !== null && (
              <>
                {" · "}
                <span className={Number(v.lucro_previsto) < 0 ? "text-vermelho" : "text-verde"}>
                  lucro previsto {moeda(v.lucro_previsto)}
                </span>
              </>
            )}
          </p>
        )}
      </div>
    </article>
  );
}

/** Veículos que vieram do BNDV (sistema antigo) esperando alguém conferir. */
function AvisoBndv() {
  const { data } = useSWR<BndvPendentes>("/bndv/estoque/pendentes", buscar);
  if (!data?.pendentes) return null;
  return (
    <Link
      href="/estoque/conferir"
      className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-bloco border-[1.5px] border-amarelo bg-amarelo/15 px-4 py-3 transition-colors hover:bg-amarelo/30 sm:px-5"
    >
      <span>
        <b className="font-semibold">
          {data.pendentes} {data.pendentes === 1 ? "veículo veio" : "veículos vieram"} do sistema antigo (BNDV)
        </b>
        <span className="block text-sm text-suave">Confira se já estão aqui, cadastre ou ignore.</span>
      </span>
      <span className={classeBotao("primario", true)}>Conferir</span>
    </Link>
  );
}

function Estoque() {
  const router = useRouter();
  const pode = usePode();
  const [filtro, setFiltro] = useState<Filtro>("estoque");
  const [tipo, setTipo] = useState<TipoVeiculo | "">("");
  const [texto, setTexto] = useState("");
  const [busca, setBusca] = useState("");

  useEffect(() => {
    const t = setTimeout(() => setBusca(texto.trim()), 300);
    return () => clearTimeout(t);
  }, [texto]);

  const params = new URLSearchParams();
  if (filtro === "estoque" || filtro === "vendidos") params.set("grupo", filtro);
  else params.set("situacao", filtro);
  if (tipo) params.set("tipo", tipo);
  if (busca) params.set("busca", busca);
  const { data: veiculos, error } = useSWR<Veiculo[]>(`/veiculos?${params}`, buscar, {
    keepPreviousData: true,
  });

  return (
    <>
      <Titulo
        sobre="Motos e carros"
        acoes={
          pode("estoque.editar") && (
            <>
              <Link
                href="/assistente"
                aria-label="Cadastrar por mensagem"
                className={`${classeBotao("fantasma")} order-last sm:order-none`}
              >
                {/* no celular o rótulo encurta e vem depois do botão: "+ Novo veículo · Por mensagem" */}
                <span className="hidden sm:inline">Cadastrar por mensagem</span>
                <span className="sm:hidden">Por mensagem</span>
              </Link>
              <Link href="/estoque/novo" className={classeBotao("primario")}>
                + Novo veículo
              </Link>
            </>
          )
        }
      >
        Estoque
      </Titulo>

      {pode("estoque.editar") && <AvisoBndv />}

      {/* Meta do mês em destaque para quem vende e não acompanha o painel (o vendedor) */}
      {!pode("painel.ver") && pode("vendas.acompanhar") && <MinhaMeta />}
      {/* Tela inicial de quem não vê o painel (vendedor): os retornos e avisos de interessados */}
      {!pode("painel.ver") && (
        <div className="mb-8 empty:hidden">
          <Retornos />
        </div>
      )}

      <div className="mb-6 space-y-3">
        <input
          type="search"
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
          placeholder="Buscar por modelo, marca, placa, cor…"
          aria-label="Buscar no estoque"
          className={CLASSE_CAMPO}
        />
        {/* Celular: uma linha que rola, com o pontilhado entre situação e tipo. Acima disso, os dois
            grupos quebram como blocos; o pontilhado só aparece quando cabem na mesma linha (xl). */}
        <div className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:flex-wrap sm:gap-x-4 sm:px-0">
          <div className="flex shrink-0 gap-2 sm:min-w-0 sm:shrink sm:flex-wrap">
            {FILTROS.map((f) => (
              <Chip key={f.valor} ativo={filtro === f.valor} onClick={() => setFiltro(f.valor)}>
                {f.rotulo}
              </Chip>
            ))}
          </div>
          <span className="mx-1 shrink-0 border-l-[1.5px] border-dotted border-divisor sm:max-xl:hidden" aria-hidden />
          <div className="flex shrink-0 gap-2">
            <Chip ativo={tipo === "moto"} onClick={() => setTipo(tipo === "moto" ? "" : "moto")}>
              Motos
            </Chip>
            <Chip ativo={tipo === "carro"} onClick={() => setTipo(tipo === "carro" ? "" : "carro")}>
              Carros
            </Chip>
          </div>
        </div>
      </div>

      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!veiculos && !error && <Carregando />}
      {veiculos && veiculos.length === 0 && (
        <Vazio>{busca || tipo ? "Nenhum veículo encontrado com esses filtros." : "Nenhum veículo aqui ainda."}</Vazio>
      )}
      {veiculos && veiculos.length > 0 && (
        <>
          <p className="mb-3 pl-1 text-sm text-suave">
            {veiculos.length} {veiculos.length === 1 ? "veículo" : "veículos"}
          </p>
          <div className="grid gap-4 sm:grid-cols-2 lg:gap-5 xl:grid-cols-3">
            {veiculos.map((v) => (
              <CartaoVeiculo
                key={v.id}
                v={v}
                aoVender={
                  v.situacao === "a_venda" && pode("vendas.registrar")
                    ? () => router.push(`/vendas/nova?veiculo=${v.id}`)
                    : undefined
                }
              />
            ))}
          </div>
        </>
      )}
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="estoque.ver">
      <Estoque />
    </Exigir>
  );
}
