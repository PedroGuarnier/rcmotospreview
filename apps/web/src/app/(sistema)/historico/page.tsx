"use client";

import { useState } from "react";
import useSWR from "swr";
import useSWRInfinite from "swr/infinite";
import { ListaEventos } from "@/components/Eventos";
import { Exigir, usePode } from "@/components/Sessao";
import { Aviso, Botao, Carregando, Cartao, Selecao, Titulo, Vazio } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { PERFIL } from "@/lib/formato";
import type { Evento, Usuario } from "@/lib/tipos";

const LIMITE = 50;
const ENTIDADES = [
  { valor: "", rotulo: "Tudo" },
  { valor: "veiculo", rotulo: "Veículos" },
  { valor: "custo", rotulo: "Custos" },
  { valor: "venda", rotulo: "Vendas" },
  { valor: "laudo", rotulo: "Procedência" },
  { valor: "configuracao", rotulo: "Configurações" },
  { valor: "comissao", rotulo: "Comissões" },
  { valor: "cliente", rotulo: "Clientes" },
  { valor: "aporte", rotulo: "Aportes" },
  { valor: "usuario", rotulo: "Equipe" },
  { valor: "sessao", rotulo: "Entradas no sistema" },
  { valor: "seguranca", rotulo: "Duas etapas" },
  // o que o vendedor abriu (fichas) e escreveu ao assistente
  { valor: "consulta", rotulo: "Consultas (fichas e assistente)" },
];

function Conteudo() {
  const pode = usePode();
  const [entidade, setEntidade] = useState("");
  const [pessoa, setPessoa] = useState("");
  const { data: equipe } = useSWR<Usuario[]>(pode("usuarios.gerir") ? "/usuarios" : null, buscar);
  const pessoas = [
    { valor: "", rotulo: "Todos" },
    ...(equipe ?? []).map((u) => ({ valor: String(u.id), rotulo: `${u.nome} (${PERFIL[u.perfil].toLowerCase()})` })),
  ];
  const { data, error, size, setSize, isValidating } = useSWRInfinite<Evento[]>(
    (indice, anterior: Evento[] | null) => {
      if (anterior && anterior.length < LIMITE) return null;
      const params = new URLSearchParams({ limite: String(LIMITE) });
      if (entidade) params.set("entidade", entidade);
      if (pessoa) params.set("usuario_id", pessoa);
      if (indice > 0 && anterior) params.set("antes_de", String(anterior[anterior.length - 1].id));
      return `/historico?${params}`;
    },
    buscar,
    { revalidateFirstPage: false },
  );
  const eventos = data?.flat() ?? [];
  const temMais = data !== undefined && data[data.length - 1]?.length === LIMITE;

  return (
    <>
      <Titulo sobre="Quem fez o quê, e quando">Histórico</Titulo>
      <div className="mb-4 grid gap-3 sm:max-w-xl sm:grid-cols-2 lg:mb-6">
        <Selecao rotulo="Mostrar" valor={entidade} aoMudar={setEntidade} opcoes={ENTIDADES} />
        {equipe && <Selecao rotulo="Pessoa" valor={pessoa} aoMudar={setPessoa} opcoes={pessoas} />}
      </div>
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

export default function Pagina() {
  return (
    <Exigir permissao="historico.ver">
      <Conteudo />
    </Exigir>
  );
}
