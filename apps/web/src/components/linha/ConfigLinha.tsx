"use client";

import { useState } from "react";
import useSWR from "swr";
import { AreaTexto, Aviso, Botao, Campo, Carregando, Cartao, Etiqueta, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import type { ConfigLinha, EtapaTransferencia } from "@/lib/tipos";

/** Prefixo que marca o modelo provisório da notificação (o mesmo da API). */
export const MARCA_PROVISORIO = "MODELO PROVISÓRIO — substituir pelo modelo do advogado";

// Só para a prévia do texto na tela: valores de exemplo, não são dados da loja.
const EXEMPLO: Record<string, string> = {
  nome: "Maria da Silva",
  primeiro_nome: "Maria",
  veiculo: "Honda CG 160 Fan",
  placa: "ABC1D23",
  data_venda: "01/12/2026",
  prazo: "31/12/2026",
  dias_restantes: "20",
  situacao_prazo: "vence em 20 dias",
};

function previa(texto: string) {
  return texto.replace(/\{(\w+)\}/g, (inteiro, nome: string) => EXEMPLO[nome] ?? inteiro);
}

function Variaveis({ variaveis, aoEscolher }: { variaveis: Record<string, string>; aoEscolher: (v: string) => void }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {Object.entries(variaveis).map(([nome, descricao]) => (
        <button
          key={nome}
          type="button"
          title={descricao}
          onClick={() => aoEscolher(`{${nome}}`)}
          className="min-h-9 rounded-full border-[1.5px] border-borda bg-white px-3 font-mono text-xs text-azul hover:border-azul lg:min-h-7 lg:px-2.5"
        >
          {`{${nome}}`}
        </button>
      ))}
    </div>
  );
}

function EditorLembrete({
  etapa,
  variaveis,
  aoSalvar,
  aoFechar,
}: {
  etapa: EtapaTransferencia;
  variaveis: Record<string, string>;
  aoSalvar: (c: ConfigLinha) => void;
  aoFechar: () => void;
}) {
  const [dias, setDias] = useState(String(etapa.dias));
  const [nome, setNome] = useState(etapa.nome);
  const [texto, setTexto] = useState(etapa.texto);
  const [ativa, setAtiva] = useState(etapa.ativa);
  const acao = useAcao();

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    acao.executar(async () => {
      aoSalvar(
        await api<ConfigLinha>(`/linha/transferencia/etapas/${etapa.id}`, {
          metodo: "PATCH",
          corpo: { dias: Number(dias), nome, texto, ativa },
        }),
      );
      aoFechar();
    });
  }

  return (
    <form onSubmit={salvar} className="space-y-4 rounded-bloco border-[1.5px] border-azul/40 bg-azul/5 p-4 sm:p-5">
      <div className="grid gap-4 sm:grid-cols-[9rem_1fr]">
        <Campo
          rotulo="Dia da venda"
          inputMode="numeric"
          required
          value={dias}
          onChange={(e) => setDias(e.target.value.replace(/\D/g, ""))}
          dica="dias depois da venda"
        />
        <Campo rotulo="Nome" required maxLength={60} value={nome} onChange={(e) => setNome(e.target.value)} />
      </div>
      <AreaTexto
        rotulo={etapa.acao === "mensagem" ? "Texto da mensagem ao comprador" : "Texto do aviso para a equipe"}
        required
        rows={5}
        maxLength={1500}
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
      />
      <Variaveis variaveis={variaveis} aoEscolher={(v) => setTexto((t) => `${t}${v}`)} />
      {texto && (
        <div className="rounded-bloco bg-white px-4 py-3 text-sm">
          <p className="sobre mb-1.5 text-suave">Prévia (exemplo ilustrativo)</p>
          <p className="whitespace-pre-line break-words">{previa(texto)}</p>
        </div>
      )}
      <label className="flex min-h-11 items-center gap-2.5 text-sm">
        <input type="checkbox" className="size-4 accent-azul" checked={ativa} onChange={(e) => setAtiva(e.target.checked)} />
        Lembrete ativo
      </label>
      <Aviso>{acao.erro}</Aviso>
      <div className="flex flex-wrap gap-2">
        <Botao type="submit" ocupado={acao.ocupado}>
          Salvar
        </Botao>
        <Botao tom="fantasma" onClick={aoFechar}>
          Cancelar
        </Botao>
      </div>
    </form>
  );
}

function ModeloNotificacao({ c, aoSalvar }: { c: ConfigLinha; aoSalvar: (c: ConfigLinha) => void }) {
  const [modelo, setModelo] = useState(c.notificacao_modelo);
  const [salvo, setSalvo] = useState(false);
  const acao = useAcao();

  function salvar(texto: string | null) {
    setSalvo(false);
    acao.executar(async () => {
      const nova = await api<ConfigLinha>("/linha/configuracao/notificacao", { metodo: "PUT", corpo: { modelo: texto } });
      aoSalvar(nova);
      setModelo(nova.notificacao_modelo);
      setSalvo(true);
    });
  }

  return (
    <div className="space-y-4">
      {c.notificacao_provisoria && (
        <p className="rounded-bloco bg-amarelo/30 px-5 py-3.5 text-sm">
          {MARCA_PROVISORIO}. O advogado da loja ainda não mandou o modelo oficial: troque o texto abaixo pelo dele (as
          variáveis entre chaves são preenchidas com a venda) e tire a linha do “modelo provisório”.
        </p>
      )}
      <AreaTexto
        rotulo="Texto da notificação"
        rows={16}
        value={modelo}
        onChange={(e) => {
          setSalvo(false);
          setModelo(e.target.value);
        }}
        className="[&_textarea]:font-mono [&_textarea]:text-[13px]"
      />
      <Variaveis variaveis={c.variaveis_notificacao} aoEscolher={(v) => setModelo((t) => `${t}${v}`)} />
      <p className="text-xs text-suave">
        Razão social, CNPJ, endereço e cidade da loja vêm da configuração do site (LOJA_RAZAO_SOCIAL, LOJA_CNPJ,
        LOJA_ENDERECO, LOJA_CIDADE). O que faltar aparece marcado para preencher na hora de imprimir.
      </p>
      <Aviso>{acao.erro}</Aviso>
      {salvo && <Aviso tom="info">Modelo salvo.</Aviso>}
      <div className="flex flex-wrap gap-2">
        <Botao ocupado={acao.ocupado} onClick={() => salvar(modelo)}>
          Salvar modelo
        </Botao>
        {!c.notificacao_provisoria && (
          <Botao
            tom="fantasma"
            ocupado={acao.ocupado}
            onClick={() => {
              if (confirm("Voltar ao modelo provisório do sistema?")) salvar(null);
            }}
          >
            Voltar ao provisório
          </Botao>
        )}
      </div>
    </div>
  );
}

/** Configurações da linha do veículo (só o dono): lembretes da transferência e notificação. */
export function ConfigLinha() {
  const { data: c, error, mutate } = useSWR<ConfigLinha>("/linha/configuracao", buscar);
  const [editando, setEditando] = useState<number | null>(null);
  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!c) return <Carregando />;
  const atualizar = (nova: ConfigLinha) => mutate(nova, { revalidate: false });

  return (
    <Cartao className="pad-cartao">
      <h2 className="titulo-display text-[26px] sm:text-[28px]">Transferência pelo comprador</h2>
      <p className="mt-2 text-sm text-suave">
        Prazo de 30 dias a partir da venda. Lembretes ao comprador e alerta para a equipe quando o prazo vence. Cada
        lembrete sai uma vez só por venda, e nada mais sai depois que a transferência é marcada como feita.
      </p>
      {c.canal === "registro" && (
        <p className="mt-4 rounded-bloco bg-azul/10 px-5 py-3.5 text-sm text-azul">
          O WhatsApp oficial ainda não está ligado: as mensagens ficam só registradas na linha do veículo.
        </p>
      )}
      <ul className="mt-5 space-y-3">
        {c.etapas.map((e) =>
          editando === e.id ? (
            <li key={e.id}>
              <EditorLembrete
                etapa={e}
                variaveis={c.variaveis_transferencia}
                aoSalvar={atualizar}
                aoFechar={() => setEditando(null)}
              />
            </li>
          ) : (
            <li key={e.id} className="rounded-bloco border-[1.5px] border-borda p-4 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-semibold">
                  Dia {e.dias} · {e.nome}
                </p>
                <span className="flex items-center gap-2">
                  <Etiqueta cor={e.acao === "mensagem" ? "azul" : "laranja"}>
                    {e.acao === "mensagem" ? "Ao comprador" : "Equipe"}
                  </Etiqueta>
                  {!e.ativa && <Etiqueta>Desativado</Etiqueta>}
                  <Botao pequeno tom="fantasma" onClick={() => setEditando(e.id)}>
                    Editar
                  </Botao>
                </span>
              </div>
              <p className="mt-2 whitespace-pre-line break-words text-sm text-suave">{e.texto}</p>
              {e.avisos > 0 && (
                <p className="mt-1 text-xs text-suave">
                  {e.avisos} {e.avisos === 1 ? "vez" : "vezes"} até agora
                </p>
              )}
            </li>
          ),
        )}
      </ul>

      <h2 className="titulo-display text-[26px] sm:text-[28px] divisor mt-10 pt-8">Notificação extrajudicial</h2>
      <p className="mb-4 mt-2 text-sm text-suave">
        Gerada na venda com a transferência atrasada (botão “Notificação extrajudicial” no veículo), preenchida com os dados
        da venda e pronta para imprimir ou salvar em PDF. O texto precisa da revisão do advogado da loja.
      </p>
      <ModeloNotificacao c={c} aoSalvar={atualizar} />
    </Cartao>
  );
}
