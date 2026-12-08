"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { LinhaCobranca, telefoneAsaas } from "@/components/asaas/historico";
import { Exigir, usePode } from "@/components/Sessao";
import { Aviso, Carregando, Cartao, Etiqueta, Titulo, classeBotao } from "@/components/ui";
import { ErroApi, buscar, mensagemDe } from "@/lib/api";
import { cpfCnpj, data, moeda } from "@/lib/formato";
import type { AsaasCarne, AsaasClienteDetalhe } from "@/lib/tipos";

function Dado({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="sobre text-suave">{rotulo}</dt>
      <dd className="mt-1.5 break-words text-base">{children}</dd>
    </div>
  );
}

function Carne({ carne, linkVenda }: { carne: AsaasCarne; linkVenda: boolean }) {
  const ativas = carne.parcelas.filter((p) => !p.excluida).length;
  const titulo = carne.parcelamento_id
    ? `Carnê de ${ativas} ${ativas === 1 ? "parcela" : "parcelas"}`
    : carne.parcelas.length === 1
      ? "Cobrança avulsa"
      : "Cobranças avulsas";
  return (
    <Cartao className="pad-cartao">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <h2 className="titulo-display text-[26px] sm:text-[28px]">{titulo}</h2>
        {carne.venda_id ? (
          linkVenda ? (
            <Link href={`/vendas?venda=${carne.venda_id}`} className={classeBotao("fantasma", true)}>
              Venda nº {carne.venda_id} no sistema ›
            </Link>
          ) : (
            <Etiqueta cor="azul">Venda nº {carne.venda_id} no sistema</Etiqueta>
          )
        ) : (
          <Etiqueta cor="amarelo">Fora do sistema</Etiqueta>
        )}
      </div>
      {carne.descricao && <p className="mt-1 break-words text-sm text-suave">{carne.descricao}</p>}
      <p className="num mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm">
        <span>
          Total <b>{moeda(carne.valor_total)}</b>
        </span>
        <span className="text-verde">
          Recebido <b>{moeda(carne.recebido)}</b>
        </span>
        {Number(carne.em_aberto) > 0 && (
          <span>
            Em aberto <b>{moeda(carne.em_aberto)}</b>
          </span>
        )}
        {Number(carne.vencido) > 0 && (
          <span className="text-vermelho">
            Vencido <b>{moeda(carne.vencido)}</b>
          </span>
        )}
      </p>
      <div className="lista-pontilhada divisor mt-4">
        {carne.parcelas.map((p) => (
          <LinhaCobranca key={p.id} c={p} linkVenda={linkVenda} />
        ))}
      </div>
    </Cartao>
  );
}

function Ficha() {
  const { id } = useParams<{ id: string }>();
  const pode = usePode();
  const { data: c, error } = useSWR<AsaasClienteDetalhe>(`/asaas-historico/clientes/${encodeURIComponent(id)}`, buscar);
  const voltar = (
    <Link href="/historico-asaas" className={`${classeBotao("fantasma", true)} -ml-4 mb-3`}>
      ‹ Histórico do Asaas
    </Link>
  );
  if (error) {
    return (
      <>
        {voltar}
        <Aviso>
          {error instanceof ErroApi && error.status === 404 ? "Cliente não encontrado no histórico." : mensagemDe(error)}
        </Aviso>
      </>
    );
  }
  if (!c) return <Carregando />;

  return (
    <>
      {voltar}
      <Titulo sobre="Cliente no Asaas">
        <span className="break-words">{c.nome}</span>
      </Titulo>
      <div className="space-y-4 lg:space-y-6">
        <Cartao className="pad-cartao">
          <dl className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
            <Dado rotulo="CPF/CNPJ">{cpfCnpj(c.cpf_cnpj)}</Dado>
            <Dado rotulo="Celular">{telefoneAsaas(c.celular ?? c.telefone)}</Dado>
            <Dado rotulo="E-mail">{c.email ?? "—"}</Dado>
            <Dado rotulo="No Asaas desde">{data(c.cadastrado_em)}</Dado>
          </dl>
          <div className="divisor mt-5 flex flex-wrap items-center gap-2 pt-4 text-sm">
            {c.cliente_sistema_id ? (
              pode("clientes.ver") ? (
                <Link href={`/clientes/${c.cliente_sistema_id}`} className="font-medium text-azul hover:underline">
                  Ver a ficha deste cliente no sistema ›
                </Link>
              ) : (
                <span className="text-suave">Também cadastrado no sistema.</span>
              )
            ) : (
              <span className="text-suave">Não está cadastrado no sistema (só no Asaas).</span>
            )}
            {c.excluido && <Etiqueta cor="cinza">Excluído no Asaas</Etiqueta>}
          </div>
        </Cartao>
        {c.carnes.length === 0 ? (
          <Aviso tom="info">Nenhuma cobrança deste cliente no Asaas.</Aviso>
        ) : (
          c.carnes.map((carne) => (
            <Carne
              key={carne.parcelamento_id ?? "avulsas"}
              carne={carne}
              linkVenda={pode("vendas.ver_todas")}
            />
          ))
        )}
      </div>
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="asaas.historico">
      <Ficha />
    </Exigir>
  );
}
