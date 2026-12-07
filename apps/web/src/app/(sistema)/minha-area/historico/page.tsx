"use client";

import useSWRInfinite from "swr/infinite";
import { ListaEventos } from "@/components/Eventos";
import { Aviso, Botao, Carregando, Cartao, Vazio } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import type { Evento, EventoPessoal } from "@/lib/tipos";

const LIMITE = 50;

/** O histórico da Minha área: guardado à parte do Histórico da loja, só a própria pessoa vê. */
export default function HistoricoPessoal() {
  const { data, error, size, setSize, isValidating } = useSWRInfinite<EventoPessoal[]>(
    (indice, anterior: EventoPessoal[] | null) => {
      if (anterior && anterior.length < LIMITE) return null;
      const params = new URLSearchParams({ limite: String(LIMITE) });
      if (indice > 0 && anterior) params.set("antes_de", String(anterior[anterior.length - 1].id));
      return `/minha-area/historico?${params}`;
    },
    buscar,
    { revalidateFirstPage: false },
  );
  const eventos: Evento[] = (data?.flat() ?? []).map((e) => ({
    ...e,
    entidade: `pessoal_${e.entidade}`,
    usuario_id: null,
    usuario_nome: "Você",
    veiculo_id: null,
  }));
  const temMais = data !== undefined && data[data.length - 1]?.length === LIMITE;

  return (
    <>
      <p className="mb-4 max-w-2xl text-sm text-suave lg:mb-6">
        Tudo o que foi lançado, mudado ou excluído na sua área, com data e hora. Fica separado do Histórico da loja: os
        donos não veem estas linhas.
      </p>
      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!data && !error && <Carregando />}
      {data && eventos.length === 0 && <Vazio>Nada registrado ainda.</Vazio>}
      {eventos.length > 0 && (
        <Cartao className="pad-cartao py-2 lg:py-4">
          <ListaEventos eventos={eventos} />
        </Cartao>
      )}
      {temMais && (
        <div className="mt-6 text-center">
          <Botao tom="neutro" ocupado={isValidating} onClick={() => setSize(size + 1)}>
            Carregar mais
          </Botao>
        </div>
      )}
    </>
  );
}
