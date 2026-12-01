"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Documentos } from "@/components/documentos/Documentos";
import { BotaoWhats } from "@/components/interessados/Retornos";
import { Exigir, usePode } from "@/components/Sessao";
import { Aviso, Carregando, Cartao, Etiqueta } from "@/components/ui";
import { ErroApi, buscar, mensagemDe } from "@/lib/api";
import { cpfCnpj, data, moeda, telefone } from "@/lib/formato";
import { COR_SITUACAO_INTERESSADO, SITUACAO_INTERESSADO, linkConversa } from "@/lib/relacionamento";
import type { ClienteFicha } from "@/lib/tipos";

function Dado({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs font-semibold uppercase tracking-wide text-suave">{rotulo}</dt>
      <dd className="mt-0.5 break-words text-[15px] font-medium">{children}</dd>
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
      <Link href="/clientes" className="mb-4 inline-block text-sm font-semibold text-azul hover:underline">
        ‹ Clientes
      </Link>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="mb-1 text-xs font-bold uppercase tracking-[0.2em] text-azul">Cliente</p>
          <h1 className="display break-words text-3xl leading-tight sm:text-4xl">{c.nome}</h1>
        </div>
        {c.telefone && <BotaoWhats href={linkConversa(c.telefone)}>Conversar</BotaoWhats>}
      </div>

      <div className="space-y-4">
        <Cartao className="p-5 sm:p-6">
          <h2 className="mb-4 text-lg font-bold">Dados</h2>
          <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Dado rotulo="WhatsApp">{c.telefone ? telefone(c.telefone) : "—"}</Dado>
            <Dado rotulo="CPF/CNPJ">{cpfCnpj(c.cpf_cnpj)}</Dado>
            <Dado rotulo="E-mail">{c.email ?? "—"}</Dado>
            <Dado rotulo="Endereço">{c.endereco ?? "—"}</Dado>
          </dl>
          {c.cobranca_optout && (
            <p className="mt-4 text-sm text-suave">Pediu para não receber cobrança automática.</p>
          )}
        </Cartao>

        <Cartao className="p-5 sm:p-6">
          <h2 className="mb-3 text-lg font-bold">Compras</h2>
          {f.compras.length === 0 ? (
            <p className="text-sm text-suave">
              {pode("vendas.ver_todas") ? "Nenhuma compra registrada." : "Nenhuma compra registrada por você."}
            </p>
          ) : (
            <ul className="divide-y divide-borda">
              {f.compras.map((v) => (
                <li key={v.venda_id}>
                  <Link
                    href={`/estoque/${v.veiculo.id}`}
                    className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5 hover:text-azul"
                  >
                    <span className="min-w-0">
                      <b className="block truncate">{v.veiculo.descricao}</b>
                      <span className="text-sm text-suave">
                        Venda nº {v.venda_id} · {data(v.data_venda)}
                      </span>
                    </span>
                    <span className="flex items-center gap-2">
                      {v.status === "cancelada" && <Etiqueta cor="cinza">Cancelada</Etiqueta>}
                      <b className="num">{moeda(v.valor)}</b>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Cartao>

        {pode("documentos.cliente_ver") && (
          <Documentos dono="clientes" id={c.id} podeEditar={pode("documentos.cliente_editar")} />
        )}

        {pode("interessados.ver") && f.interessados.length > 0 && (
          <Cartao className="p-5 sm:p-6">
            <h2 className="mb-3 text-lg font-bold">Antes de comprar</h2>
            <ul className="divide-y divide-borda">
              {f.interessados.map((i) => (
                <li key={i.id}>
                  <Link href={`/interessados/${i.id}`} className="flex flex-wrap items-center justify-between gap-2 py-2.5 hover:text-azul">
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
