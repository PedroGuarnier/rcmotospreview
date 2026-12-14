"use client";

import Link from "next/link";
import { useState } from "react";
import {
  Aviso,
  BOTOES_RODAPE,
  Botao,
  Carregando,
  Chip,
  Etiqueta,
  Modal,
  RODAPE_MODAL,
  Selecao,
  Vazio,
  useAcao,
} from "@/components/ui";
import { api } from "@/lib/api";
import { data, numero, placa } from "@/lib/formato";
import type { DecisaoEstoqueBndv, EstoqueBndvOut, ItemEstoqueBndv } from "@/lib/tipos";

/** Conferência do estoque que veio do BNDV (sistema anterior): dentro de Estoque. */
const DECISAO: Record<DecisaoEstoqueBndv, { rotulo: string; cor: "amarelo" | "verde" | "azul" | "cinza" }> = {
  pendente: { rotulo: "Para conferir", cor: "amarelo" },
  ligado: { rotulo: "Ligado ao estoque", cor: "verde" },
  cadastrado: { rotulo: "Cadastrado", cor: "azul" },
  ignorado: { rotulo: "Ignorado", cor: "cinza" },
};

type Filtro = "pendente" | "conferidos" | "todos";

function ItemConferir({
  item,
  lista,
  aoMudar,
}: {
  item: ItemEstoqueBndv;
  lista: EstoqueBndvOut;
  aoMudar: () => void;
}) {
  const sugestao = lista.candidatos.find((c) => c.id === item.sugestao_id);
  const opcoes = [
    { valor: "", rotulo: "Escolha o veículo do sistema…" },
    ...(sugestao ? [{ valor: String(sugestao.id), rotulo: `${sugestao.descricao} (parece ser)` }] : []),
    ...lista.candidatos
      .filter((c) => c.id !== item.sugestao_id)
      .map((c) => ({ valor: String(c.id), rotulo: c.descricao })),
  ];
  const [escolhido, setEscolhido] = useState(sugestao ? String(sugestao.id) : "");
  const [cadastrar, setCadastrar] = useState(false);
  const { ocupado, erro, executar } = useAcao();
  const decisao = DECISAO[item.decisao];

  async function fazer(acao: string, corpo?: unknown) {
    const ok = await executar(() => api(`/bndv/estoque/${item.id}/${acao}`, { metodo: "POST", corpo }));
    if (ok) {
      setCadastrar(false);
      aoMudar();
    }
  }

  return (
    <li className="superficie p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-semibold">{item.veiculo}</p>
          <p className="text-sm text-suave">
            Placa {placa(item.placa)} · {item.em_compra ? "em compra" : "em estoque"} no BNDV desde{" "}
            {data(item.data_entrada)}
          </p>
        </div>
        <Etiqueta cor={decisao.cor}>{decisao.rotulo}</Etiqueta>
      </div>

      {item.decisao === "pendente" ? (
        <div className="mt-4 space-y-3">
          {lista.candidatos.length > 0 && (
            <div className="flex flex-wrap items-end gap-2">
              <Selecao
                rotulo="É um destes do sistema?"
                valor={escolhido}
                aoMudar={setEscolhido}
                opcoes={opcoes}
                className="min-w-0 flex-1 basis-64"
              />
              <Botao
                disabled={!escolhido}
                ocupado={ocupado && !cadastrar}
                onClick={() => fazer("ligar", { veiculo_id: Number(escolhido) })}
              >
                É este
              </Botao>
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <Botao tom="secundario" pequeno disabled={ocupado} onClick={() => setCadastrar(true)}>
              Não está aqui: cadastrar
            </Botao>
            <Botao tom="secundario" pequeno disabled={ocupado} onClick={() => fazer("ignorar")}>
              Ignorar
            </Botao>
          </div>
        </div>
      ) : (
        <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
          {item.veiculo_id && (
            <Link href={`/estoque/${item.veiculo_id}`} className="font-medium text-azul underline">
              {item.veiculo_descricao ?? "Abrir o veículo"}
            </Link>
          )}
          {item.decisao === "ignorado" && (
            <Botao tom="secundario" pequeno ocupado={ocupado} onClick={() => fazer("reabrir")}>
              Voltar para conferir
            </Botao>
          )}
        </div>
      )}
      {erro && !cadastrar && (
        <div className="mt-3">
          <Aviso>{erro}</Aviso>
        </div>
      )}

      {cadastrar && (
        <Modal titulo="Cadastrar no estoque?" aoFechar={() => !ocupado && setCadastrar(false)}>
          <p className="mb-3">
            Entra como {item.tipo === "carro" ? "carro" : "moto"} <strong>{item.marca}</strong>{" "}
            <strong>{item.modelo}</strong>, placa {placa(item.placa)}, em “{item.em_compra ? "compra" : "preparação"}”.
          </p>
          <p className="mb-6 text-sm text-suave">
            Sem valores, ano, cor nem km: complete na ficha do veículo. Ele só aparece no site quando alguém passar para
            “à venda”.
          </p>
          {erro && (
            <div className="mb-4">
              <Aviso>{erro}</Aviso>
            </div>
          )}
          <div className={`${RODAPE_MODAL} ${BOTOES_RODAPE}`}>
            <Botao tom="secundario" disabled={ocupado} onClick={() => setCadastrar(false)}>
              Voltar
            </Botao>
            <Botao ocupado={ocupado} onClick={() => fazer("cadastrar")}>
              Cadastrar
            </Botao>
          </div>
        </Modal>
      )}
    </li>
  );
}

export function ConferirBndv({ lista, aoMudar }: { lista: EstoqueBndvOut | undefined; aoMudar: () => void }) {
  const [filtro, setFiltro] = useState<Filtro>("pendente");
  if (!lista) return <Carregando />;
  const pendentes = lista.itens.filter((i) => i.decisao === "pendente").length;
  const itens = lista.itens.filter((i) =>
    filtro === "todos" ? true : filtro === "pendente" ? i.decisao === "pendente" : i.decisao !== "pendente",
  );
  return (
    <section>
      {lista.itens.length > 0 && (
        <div className="mb-4 flex flex-wrap gap-2">
          <Chip ativo={filtro === "pendente"} onClick={() => setFiltro("pendente")}>
            Para conferir ({numero(pendentes)})
          </Chip>
          <Chip ativo={filtro === "conferidos"} onClick={() => setFiltro("conferidos")}>
            Conferidos ({numero(lista.itens.length - pendentes)})
          </Chip>
          <Chip ativo={filtro === "todos"} onClick={() => setFiltro("todos")}>
            Todos
          </Chip>
        </div>
      )}
      {lista.itens.length === 0 ? (
        <Vazio>Nenhum veículo do BNDV importado ainda.</Vazio>
      ) : itens.length === 0 ? (
        <Vazio>{filtro === "pendente" ? "Tudo conferido." : "Nada aqui."}</Vazio>
      ) : (
        <ul className="space-y-3">
          {itens.map((item) => (
            <ItemConferir key={`${item.id}-${item.decisao}`} item={item} lista={lista} aoMudar={aoMudar} />
          ))}
        </ul>
      )}
    </section>
  );
}

