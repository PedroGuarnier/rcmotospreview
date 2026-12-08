"use client";

/**
 * "Retornos de hoje e atrasados" e "chegou o que procuravam": no painel (dono e gerente veem a
 * equipe toda) e na tela inicial do vendedor (os dele e os sem responsável). Some quando não há
 * nada pendente. O WhatsApp abre no aparelho de quem clica, com a mensagem pronta: nada é
 * enviado sozinho.
 */

import Link from "next/link";
import useSWR from "swr";
import { usePode } from "@/components/Sessao";
import { Aviso, Botao, Cartao, Etiqueta, useAcao } from "@/components/ui";
import { LINK_CANTO } from "@/components/gestao/visual";
import { api, buscar, mensagemDe } from "@/lib/api";
import { moeda } from "@/lib/formato";
import { ORIGEM } from "@/lib/relacionamento";
import type { AvisoInteressado, InteressadoResumo, Retornos as RetornosApi } from "@/lib/tipos";

export function IconeWhats({ className = "size-4" }: { className?: string }) {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className={className} fill="currentColor">
      <path d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5.1-1.3A10 10 0 1 0 12 2Zm0 1.8a8.2 8.2 0 1 1-4.2 15.25l-.3-.18-3 .77.8-2.9-.2-.3A8.2 8.2 0 0 1 12 3.8Zm-3.1 3.9c-.2 0-.5.07-.75.35-.26.28-1 .97-1 2.37 0 1.4 1 2.75 1.16 2.94.14.19 2 3.05 4.84 4.27 2.36 1.01 2.84.81 3.35.76.51-.05 1.65-.67 1.88-1.32.23-.65.23-1.2.16-1.32-.07-.12-.26-.19-.54-.33-.28-.14-1.65-.81-1.9-.9-.26-.1-.44-.14-.63.14-.19.28-.72.9-.89 1.09-.16.19-.33.21-.6.07-.28-.14-1.19-.44-2.26-1.4-.84-.74-1.4-1.66-1.56-1.94-.16-.28-.02-.43.12-.57.13-.13.28-.33.42-.49.14-.16.19-.28.28-.47.09-.19.05-.35-.02-.49-.07-.14-.63-1.51-.86-2.07-.23-.54-.46-.47-.63-.48l-.54-.01Z" />
    </svg>
  );
}

/** Link do WhatsApp com visual de botão, nas cores da loja. Abre no aparelho de quem clica. */
export function BotaoWhats({
  href,
  children = "WhatsApp",
  className = "",
  leve,
  rotulo,
}: {
  href: string;
  children?: React.ReactNode;
  className?: string;
  /** contorno em vez de navy cheio (em listas, para não pesar) */
  leve?: boolean;
  /** nome acessível, quando o texto visível não diz com quem é */
  rotulo?: string;
}) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener"
      aria-label={rotulo}
      className={`inline-flex min-h-11 shrink-0 items-center justify-center gap-2 rounded-full px-4 text-sm font-medium transition-colors lg:min-h-9 ${
        leve
          ? "border-[1.5px] border-borda bg-white text-tinta hover:border-tinta"
          : "bg-tinta text-white hover:bg-azul"
      } ${className}`}
    >
      <IconeWhats />
      {children}
    </a>
  );
}

export function Atraso({ dias }: { dias: number | null }) {
  if (dias === null) return null;
  if (dias === 0) return <Etiqueta cor="amarelo">Hoje</Etiqueta>;
  return <Etiqueta cor="vermelho">{dias === 1 ? "Atrasado 1 dia" : `Atrasado ${dias} dias`}</Etiqueta>;
}

/** Um aviso de "chegou o que procurava": abrir o WhatsApp com a mensagem e marcar como feito. */
export function LinhaAviso({ aviso, aoMudar }: { aviso: AvisoInteressado; aoMudar: () => void }) {
  const { ocupado, erro, executar } = useAcao();
  function resolver(status: "enviado" | "descartado") {
    executar(async () => {
      await api(`/interessados/avisos/${aviso.id}`, { corpo: { status } });
      aoMudar();
    });
  }
  return (
    <li className="py-4">
      <div className="flex gap-3">
        {aviso.veiculo.foto_capa ? (
          // eslint-disable-next-line @next/next/no-img-element -- miniatura já otimizada pela API
          <img src={aviso.veiculo.foto_capa} alt="" loading="lazy" className="size-14 shrink-0 rounded-xl object-cover" />
        ) : (
          <span aria-hidden className="grid size-14 shrink-0 place-items-center rounded-xl bg-gelo text-xs text-suave">
            {aviso.veiculo.tipo === "moto" ? "Moto" : "Carro"}
          </span>
        )}
        <div className="min-w-0 flex-1 text-sm">
          <p>
            <Link href={`/interessados/${aviso.interessado_id}`} className="font-semibold hover:text-azul hover:underline">
              {aviso.interessado_nome}
            </Link>{" "}
            <span className="text-suave">procurava algo assim. Chegou:</span>
          </p>
          <p>
            <Link href={`/estoque/${aviso.veiculo.id}`} className="font-semibold hover:text-azul">
              {aviso.veiculo.descricao}
            </Link>
            {aviso.veiculo.preco_venda && <span className="num text-suave"> · {moeda(aviso.veiculo.preco_venda)}</span>}
          </p>
          {aviso.responsavel && <p className="text-xs text-suave">Responsável: {aviso.responsavel.nome}</p>}
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2 sm:pl-[4.25rem]">
        <BotaoWhats href={aviso.link_whatsapp}>Enviar mensagem</BotaoWhats>
        <Botao tom="neutro" pequeno ocupado={ocupado} onClick={() => resolver("enviado")}>
          Já avisei
        </Botao>
        <Botao tom="fantasma" pequeno className="max-sm:-ml-4" disabled={ocupado} onClick={() => resolver("descartado")}>
          Descartar
        </Botao>
      </div>
      {erro && (
        <div className="mt-2">
          <Aviso>{erro}</Aviso>
        </div>
      )}
    </li>
  );
}

export function LinhaRetorno({ i }: { i: InteressadoResumo }) {
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-2 py-4">
      <Link href={`/interessados/${i.id}`} className="min-w-0 flex-1 basis-52 hover:text-azul">
        <span className="flex flex-wrap items-center gap-2">
          <span className="truncate font-semibold">{i.nome}</span>
          <Atraso dias={i.dias_atraso} />
          {i.origem === "site" && <Etiqueta cor="azul">{ORIGEM.site}</Etiqueta>}
        </span>
        <span className="mt-0.5 block truncate text-sm text-suave">
          {i.resumo || i.observacao || "Sem interesse anotado"}
          {i.responsavel ? ` · ${i.responsavel.nome}` : " · sem responsável"}
        </span>
      </Link>
      <BotaoWhats href={i.link_whatsapp} />
    </li>
  );
}

export function Retornos() {
  const pode = usePode();
  const ver = pode("interessados.ver");
  const { data, error, mutate } = useSWR<RetornosApi>(ver ? "/interessados/retornos" : null, buscar, {
    refreshInterval: 60_000,
  });
  if (!ver) return null;
  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!data || (data.retornos.length === 0 && data.avisos.length === 0)) return null;

  return (
    <Cartao className="pad-cartao">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h2 className="titulo-display text-[26px] sm:text-[28px]">Interessados para hoje</h2>
        <Link href="/interessados?retorno=1" className={LINK_CANTO}>
          Ver todos
        </Link>
      </div>
      <div className="grid grid-cols-1 gap-x-10 lg:grid-cols-2">
        {data.avisos.length > 0 && (
          <section aria-labelledby="titulo-chegou" className="min-w-0">
            <h3 id="titulo-chegou" className="sobre mt-3 text-suave">
              Chegou o que procuravam ({data.avisos.length})
            </h3>
            <ul className="lista-pontilhada">
              {data.avisos.slice(0, 6).map((a) => (
                <LinhaAviso key={a.id} aviso={a} aoMudar={() => mutate()} />
              ))}
            </ul>
          </section>
        )}
        {data.retornos.length > 0 && (
          <section aria-labelledby="titulo-retornos" className="min-w-0">
            <h3 id="titulo-retornos" className="sobre mt-3 text-suave">
              Retornos de hoje e atrasados ({data.retornos.length})
            </h3>
            <ul className="lista-pontilhada">
              {data.retornos.slice(0, 8).map((i) => (
                <LinhaRetorno key={i.id} i={i} />
              ))}
            </ul>
          </section>
        )}
      </div>
    </Cartao>
  );
}
