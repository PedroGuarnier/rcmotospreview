"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Documentos } from "@/components/documentos/Documentos";
import { BotaoWhats } from "@/components/interessados/Retornos";
import { Exigir, usePode } from "@/components/Sessao";
import { Aviso, Carregando, Cartao, Etiqueta, Titulo, classeBotao } from "@/components/ui";
import { ErroApi, buscar, mensagemDe } from "@/lib/api";
import { cpfCnpj, data, moeda, placa, telefone } from "@/lib/formato";
import { COR_SITUACAO_INTERESSADO, SITUACAO_INTERESSADO, linkConversa } from "@/lib/relacionamento";
import type { ClienteFicha } from "@/lib/tipos";

function Dado({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="sobre text-suave">{rotulo}</dt>
      <dd className="mt-1.5 break-words text-base">{children}</dd>
    </div>
  );
}

function Ficha() {
  const { id } = useParams<{ id: string }>();
  const pode = usePode();
  const { data: f, error } = useSWR<ClienteFicha>(`/clientes/${id}/ficha`, buscar);
  if (error) {
    return <Aviso>{error instanceof ErroApi && error.status === 404 ? "Cliente não encontrado." : mensagemDe(error)}</Aviso>;
  }
  if (!f) return <Carregando />;
  const c = f.cliente;

  return (
    <>
      <Link href="/clientes" className={`${classeBotao("fantasma", true)} -ml-4 mb-3`}>
        ‹ Clientes
      </Link>
      <Titulo sobre="Cliente" acoes={c.telefone && <BotaoWhats href={linkConversa(c.telefone)}>Conversar</BotaoWhats>}>
        <span className="break-words">{c.nome}</span>
      </Titulo>

      <div className="space-y-4">
        <Cartao className="pad-cartao">
          <h2 className="titulo-display mb-5 text-[26px] sm:text-[28px]">Dados</h2>
          <dl className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
            <Dado rotulo="WhatsApp">{c.telefone ? telefone(c.telefone) : "—"}</Dado>
            <Dado rotulo="CPF/CNPJ">{cpfCnpj(c.cpf_cnpj)}</Dado>
            <Dado rotulo="E-mail">{c.email ?? "—"}</Dado>
            <Dado rotulo="Endereço">{c.endereco_completo ?? c.endereco ?? "—"}</Dado>
            {c.telefone2 && <Dado rotulo="Outro telefone">{telefone(c.telefone2)}</Dado>}
            {c.rg && <Dado rotulo="RG">{c.rg}</Dado>}
            {c.data_nascimento && <Dado rotulo="Nascimento">{data(c.data_nascimento)}</Dado>}
            {c.como_conheceu && <Dado rotulo="Como conheceu a loja">{c.como_conheceu}</Dado>}
          </dl>
          {c.cobranca_optout && (
            <p className="divisor mt-5 pt-4 text-sm text-suave">Pediu para não receber cobrança automática.</p>
          )}
        </Cartao>

        <Cartao className="pad-cartao">
          <h2 className="titulo-display mb-3 text-[26px] sm:text-[28px]">Compras</h2>
          {f.compras.length === 0 ? (
            <p className="text-sm text-suave">
              {pode("vendas.ver_todas") ? "Nenhuma compra registrada." : "Nenhuma compra registrada por você."}
            </p>
          ) : (
            <ul className="lista-pontilhada">
              {f.compras.map((v) => (
                <li key={v.venda_id}>
                  <Link
                    href={`/estoque/${v.veiculo.id}`}
                    className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-3.5 transition-colors hover:text-azul"
                  >
                    <span className="min-w-0">
                      <span className="block truncate font-semibold">{v.veiculo.descricao}</span>
                      <span className="text-sm text-suave">
                        Venda nº {v.venda_id} · {data(v.data_venda)}
                      </span>
                    </span>
                    <span className="flex items-center gap-2">
                      {v.status === "cancelada" && <Etiqueta cor="cinza">Cancelada</Etiqueta>}
                      <b className="num font-semibold">{moeda(v.valor)}</b>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Cartao>

        {f.compras_anteriores.length > 0 && (
          <Cartao className="pad-cartao">
            <h2 className="titulo-display mb-1 text-[26px] sm:text-[28px]">Compras anteriores</h2>
            <p className="mb-3 text-sm text-suave">Do sistema antigo (BNDV), antes deste sistema. Sem valores.</p>
            <ul className="lista-pontilhada">
              {f.compras_anteriores.map((a) => (
                <li key={a.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-3.5">
                  <span className="min-w-0">
                    <span className="block font-semibold">{a.veiculo}</span>
                    <span className="text-sm text-suave">
                      {a.placa ? `Placa ${placa(a.placa)}` : "Sem placa"} · comprou em {data(a.data_venda)}
                    </span>
                  </span>
                  <span className="flex items-center gap-2">
                    {a.venda_id !== null && (
                      <Link href={`/vendas/${a.venda_id}`} className="text-sm font-semibold text-azul hover:underline">
                        Carnê no Asaas
                      </Link>
                    )}
                    <Etiqueta cor="cinza">BNDV</Etiqueta>
                  </span>
                </li>
              ))}
            </ul>
          </Cartao>
        )}

        {pode("documentos.cliente_ver") && (
          <Documentos dono="clientes" id={c.id} podeEditar={pode("documentos.cliente_editar")} />
        )}

        {pode("interessados.ver") && f.interessados.length > 0 && (
          <Cartao className="pad-cartao">
            <h2 className="titulo-display mb-3 text-[26px] sm:text-[28px]">Antes de comprar</h2>
            <ul className="lista-pontilhada">
              {f.interessados.map((i) => (
                <li key={i.id}>
                  <Link
                    href={`/interessados/${i.id}`}
                    className="flex min-h-11 flex-wrap items-center justify-between gap-2 py-3 transition-colors hover:text-azul"
                  >
                    <span className="min-w-0 truncate text-sm">{i.resumo || "Interesse sem critério"}</span>
                    <Etiqueta cor={COR_SITUACAO_INTERESSADO[i.situacao]}>{SITUACAO_INTERESSADO[i.situacao]}</Etiqueta>
                  </Link>
                </li>
              ))}
            </ul>
          </Cartao>
        )}
      </div>
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="clientes.ver">
      <Ficha />
    </Exigir>
  );
}
