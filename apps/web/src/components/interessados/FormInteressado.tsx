"use client";

import { useState } from "react";
import useSWR from "swr";
import { useEu } from "@/components/Sessao";
import { AreaTexto, Aviso, BOTOES_RODAPE, Botao, Campo, CampoValor, RODAPE_MODAL, Selecao, useAcao } from "@/components/ui";
import { api, buscar } from "@/lib/api";
import { TIPO, hojeIso, somarDias, telefone as formatarTelefone, valorParaApi, valorParaCampo } from "@/lib/formato";
import { ORIGEM, SITUACAO_INTERESSADO, SITUACOES_INTERESSADO } from "@/lib/relacionamento";
import type {
  InteressadoDetalhe,
  OrigemInteressado,
  PessoaRef,
  SituacaoInteressado,
  TipoVeiculo,
} from "@/lib/tipos";

const lista = (texto: string) =>
  texto
    .split(/[,;\n]/)
    .map((t) => t.trim())
    .filter(Boolean);
const numeroOuNulo = (texto: string) => (texto.trim() ? Number(texto) : null);

/** Atalhos do próximo contato: hoje, amanhã, em 3 e em 7 dias. */
export function AtalhosRetorno({ aoEscolher }: { aoEscolher: (iso: string) => void }) {
  const opcoes: [string, number][] = [
    ["Hoje", 0],
    ["Amanhã", 1],
    ["3 dias", 3],
    ["1 semana", 7],
  ];
  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {opcoes.map(([rotulo, dias]) => (
        <button
          key={rotulo}
          type="button"
          onClick={() => aoEscolher(somarDias(hojeIso(), dias))}
          className="min-h-11 rounded-full border-[1.5px] border-borda bg-white px-3.5 text-sm transition-colors hover:border-tinta lg:min-h-8 lg:text-xs"
        >
          {rotulo}
        </button>
      ))}
    </div>
  );
}

/** Cadastro e edição do interessado (nome, WhatsApp, interesse, responsável e retorno). */
export function FormInteressado({
  interessado,
  veiculoId,
  aoSalvar,
  aoCancelar,
}: {
  interessado?: InteressadoDetalhe;
  /** cadastro a partir de um veículo: já entra na lista de veículos de interesse */
  veiculoId?: number;
  aoSalvar: (i: InteressadoDetalhe) => void;
  aoCancelar: () => void;
}) {
  const eu = useEu();
  const { data: equipe } = useSWR<PessoaRef[]>("/interessados/responsaveis", buscar);
  const [f, setF] = useState({
    nome: interessado?.nome ?? "",
    telefone: interessado ? formatarTelefone(interessado.telefone) : "",
    marcas: interessado?.marcas.join(", ") ?? "",
    modelos: interessado?.modelos.join(", ") ?? "",
    ano_min: interessado?.ano_min?.toString() ?? "",
    ano_max: interessado?.ano_max?.toString() ?? "",
    observacao: interessado?.observacao ?? "",
    proximo_contato: interessado?.proximo_contato ?? (interessado ? "" : hojeIso()),
    anotacao: "",
  });
  const [tipo, setTipo] = useState<TipoVeiculo | "">(interessado?.tipo ?? "");
  const [origem, setOrigem] = useState<OrigemInteressado>(interessado?.origem ?? "loja");
  const [situacao, setSituacao] = useState<SituacaoInteressado>(interessado?.situacao ?? "novo");
  const [responsavel, setResponsavel] = useState<string>(
    interessado ? (interessado.responsavel?.id.toString() ?? "") : eu.id.toString(),
  );
  const [precoMin, setPrecoMin] = useState(valorParaCampo(interessado?.preco_min));
  const [precoMax, setPrecoMax] = useState(valorParaCampo(interessado?.preco_max));
  const { ocupado, erro, executar } = useAcao();

  const campo = (nome: keyof typeof f) => ({
    value: f[nome],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setF((atual) => ({ ...atual, [nome]: e.target.value })),
  });

  // o responsável atual entra na lista mesmo que hoje não possa mais atender
  const pessoas = [...(equipe ?? [])];
  if (interessado?.responsavel && !pessoas.some((p) => p.id === interessado.responsavel!.id)) {
    pessoas.push(interessado.responsavel);
  }
  if (!pessoas.some((p) => p.id === eu.id) && !interessado) pessoas.unshift({ id: eu.id, nome: eu.nome });

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    executar(async () => {
      const corpo: Record<string, unknown> = {
        nome: f.nome,
        telefone: f.telefone,
        tipo: tipo || null,
        marcas: lista(f.marcas),
        modelos: lista(f.modelos),
        ano_min: numeroOuNulo(f.ano_min),
        ano_max: numeroOuNulo(f.ano_max),
        preco_min: valorParaApi(precoMin),
        preco_max: valorParaApi(precoMax),
        observacao: f.observacao || null,
        origem,
        situacao,
        responsavel_id: responsavel ? Number(responsavel) : null,
        proximo_contato: f.proximo_contato || null,
      };
      let salvo: InteressadoDetalhe;
      if (interessado) {
        salvo = await api<InteressadoDetalhe>(`/interessados/${interessado.id}`, { metodo: "PATCH", corpo });
      } else {
        if (f.anotacao.trim()) corpo.anotacao = f.anotacao;
        if (veiculoId) corpo.veiculo_ids = [veiculoId];
        salvo = await api<InteressadoDetalhe>("/interessados", { corpo });
      }
      aoSalvar(salvo);
    });
  }

  return (
    <form onSubmit={salvar} className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-2">
        <Campo rotulo="Nome" required maxLength={160} autoComplete="off" {...campo("nome")} />
        <Campo
          rotulo="WhatsApp"
          required
          type="tel"
          inputMode="tel"
          placeholder="(86) 99999-0000"
          autoComplete="off"
          {...campo("telefone")}
        />
      </div>

      <fieldset className="space-y-4 min-w-0 rounded-bloco bg-gelo p-4 sm:p-5 [&>legend+*]:clear-both">
        <legend className="sobre float-left mb-3 w-full text-suave">O que procura</legend>
        <div className="grid gap-4 sm:grid-cols-3">
          <Selecao
            rotulo="Tipo"
            valor={tipo}
            aoMudar={setTipo}
            opcoes={[
              { valor: "", rotulo: "Moto ou carro" },
              { valor: "moto", rotulo: TIPO.moto },
              { valor: "carro", rotulo: TIPO.carro },
            ]}
          />
          <Campo rotulo="Marcas" placeholder="Honda, Yamaha" dica="Separe por vírgula" {...campo("marcas")} />
          <Campo rotulo="Modelos" placeholder="Biz, CG 160" dica="Separe por vírgula" {...campo("modelos")} />
        </div>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <Campo rotulo="Ano de" inputMode="numeric" maxLength={4} placeholder="2019" {...campo("ano_min")} />
          <Campo rotulo="Ano até" inputMode="numeric" maxLength={4} {...campo("ano_max")} />
          <CampoValor rotulo="Preço de" valor={precoMin} aoMudar={setPrecoMin} />
          <CampoValor rotulo="Preço até" valor={precoMax} aoMudar={setPrecoMax} />
        </div>
        <AreaTexto
          rotulo="Observação"
          maxLength={2000}
          placeholder="Ex.: quer entrada de R$ 3 mil e parcelar o resto; prefere cor escura."
          {...campo("observacao")}
        />
        <p className="text-xs text-suave">
          Quando chegar um veículo à venda que combine com tudo o que estiver preenchido aqui, o responsável recebe
          um aviso com a mensagem pronta para o WhatsApp.
        </p>
      </fieldset>

      <div className="grid gap-4 sm:grid-cols-2">
        <Selecao
          rotulo="Origem"
          valor={origem}
          aoMudar={setOrigem}
          opcoes={(Object.keys(ORIGEM) as OrigemInteressado[]).map((o) => ({ valor: o, rotulo: ORIGEM[o] }))}
        />
        <Selecao
          rotulo="Situação"
          valor={situacao}
          aoMudar={setSituacao}
          opcoes={SITUACOES_INTERESSADO.filter((s) => interessado || s !== "comprou").map((s) => ({
            valor: s,
            rotulo: SITUACAO_INTERESSADO[s],
          }))}
        />
        <Selecao
          rotulo="Responsável"
          valor={responsavel}
          aoMudar={setResponsavel}
          opcoes={[
            { valor: "", rotulo: "Sem responsável (todos veem)" },
            ...pessoas.map((p) => ({ valor: p.id.toString(), rotulo: p.nome })),
          ]}
        />
        <div>
          <Campo rotulo="Próximo contato" type="date" {...campo("proximo_contato")} />
          <AtalhosRetorno aoEscolher={(iso) => setF((atual) => ({ ...atual, proximo_contato: iso }))} />
        </div>
      </div>

      {!interessado && (
        <AreaTexto
          rotulo="Primeira anotação (opcional)"
          maxLength={2000}
          placeholder="Ex.: veio na loja, gostou da Biz vermelha, volta no sábado."
          {...campo("anotacao")}
        />
      )}

      <Aviso>{erro}</Aviso>
      <div className={`${RODAPE_MODAL} ${BOTOES_RODAPE}`}>
        <Botao tom="neutro" onClick={aoCancelar}>
          Cancelar
        </Botao>
        <Botao type="submit" ocupado={ocupado}>
          {interessado ? "Salvar alterações" : "Cadastrar interessado"}
        </Botao>
      </div>
    </form>
  );
}
