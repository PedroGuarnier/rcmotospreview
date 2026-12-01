"use client";

import { useState } from "react";
import { usePode } from "@/components/Sessao";
import { AreaTexto, Aviso, Botao, Campo, CampoValor, Modal, RODAPE_MODAL, Selecao, useAcao } from "@/components/ui";
import { ErroApi, api, mensagemDe } from "@/lib/api";
import { FORMA_DESPESA, baixarArquivo } from "@/lib/gestao";
import { hojeIso, mesAtual, mesLongo, mesVizinho, valorParaApi, valorParaCampo } from "@/lib/formato";
import type { CategoriaDespesa, Despesa, DespesaRecorrente, FormaDespesa } from "@/lib/tipos";

const COMPROVANTE_MAX_MB = 10; // o mesmo limite da API (COMPROVANTE_TAMANHO_MAX_MB)

const FORMAS = [
  { valor: "", rotulo: "—" },
  ...(Object.keys(FORMA_DESPESA) as FormaDespesa[]).map((f) => ({ valor: f, rotulo: FORMA_DESPESA[f] })),
];

/** Meses de `de` a `ate` meses a partir de hoje, para escolher competência sem depender do
 * campo "month" (que o Safari e o Firefox no computador não têm). */
export function opcoesDeMes(de: number, ate: number, extra?: string | null) {
  const atual = mesAtual();
  const meses = new Set<string>();
  for (let i = ate; i >= de; i--) meses.add(mesVizinho(atual, i));
  if (extra) meses.add(extra);
  return [...meses]
    .sort()
    .reverse()
    .map((m) => ({ valor: m, rotulo: mesLongo(m).replace(/^./, (l) => l.toUpperCase()) }));
}

function opcoesCategoria(categorias: CategoriaDespesa[], atual?: number) {
  return categorias
    .filter((c) => c.ativa || c.id === atual)
    .map((c) => ({ valor: String(c.id), rotulo: c.ativa ? c.nome : `${c.nome} (desativada)` }));
}

/** Lançar ou editar uma despesa da loja, com o comprovante (arquivo privado). */
export function FormDespesa({
  despesa,
  categorias,
  mesPadrao,
  aoFechar,
  aoSalvar,
}: {
  despesa?: Despesa;
  categorias: CategoriaDespesa[];
  mesPadrao: string;
  aoFechar: () => void;
  aoSalvar: () => Promise<unknown>;
}) {
  const pode = usePode();
  const editar = pode("despesas.editar");
  const ativas = opcoesCategoria(categorias, despesa?.categoria.id);
  const [categoria, setCategoria] = useState(String(despesa?.categoria.id ?? ativas[0]?.valor ?? ""));
  const [descricao, setDescricao] = useState(despesa?.descricao ?? "");
  const [valor, setValor] = useState(valorParaCampo(despesa?.valor));
  const [competencia, setCompetencia] = useState(despesa?.competencia ?? mesPadrao);
  const [vencimento, setVencimento] = useState(despesa?.vencimento ?? "");
  const [paga, setPaga] = useState(despesa ? despesa.paga : true);
  const [pagamento, setPagamento] = useState(despesa?.data_pagamento ?? hojeIso());
  const [forma, setForma] = useState<string>(despesa?.forma ?? "");
  const [observacao, setObservacao] = useState(despesa?.observacao ?? "");
  const [arquivo, setArquivo] = useState<File | null>(null);
  // Despesa nova já gravada quando o envio do comprovante falha: tentar de novo edita esta,
  // em vez de lançar a mesma despesa duas vezes.
  const [criadaId, setCriadaId] = useState<number | null>(null);
  const { ocupado, erro, executar } = useAcao();

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    const corpo = {
      categoria_id: Number(categoria),
      descricao,
      valor: valorParaApi(valor),
      competencia,
      vencimento: vencimento || null,
      data_pagamento: paga ? pagamento || null : null,
      forma: forma || null,
      observacao: observacao || null,
    };
    executar(async () => {
      if (arquivo && arquivo.size > COMPROVANTE_MAX_MB * 1024 * 1024)
        throw new ErroApi(413, `Comprovante muito grande (máx. ${COMPROVANTE_MAX_MB} MB).`);
      const id = despesa?.id ?? criadaId;
      const salva = id
        ? await api<Despesa>(`/despesas/${id}`, { metodo: "PATCH", corpo })
        : await api<Despesa>("/despesas", { corpo });
      if (!despesa) setCriadaId(salva.id);
      if (arquivo) {
        try {
          await api(`/despesas/${salva.id}/comprovante`, { arquivo });
        } catch (e) {
          await aoSalvar(); // a despesa foi lançada: aparece na lista mesmo sem o comprovante
          throw new ErroApi(
            e instanceof ErroApi ? e.status : 0,
            `A despesa foi salva, mas o comprovante não foi enviado: ${mensagemDe(e)}`,
          );
        }
      }
      await aoSalvar();
      aoFechar();
    });
  }

  function acao(fn: () => Promise<unknown>, fechar = false) {
    executar(async () => {
      await fn();
      await aoSalvar();
      if (fechar) aoFechar();
    });
  }

  return (
    <Modal titulo={despesa ? "Despesa" : "Lançar despesa"} aoFechar={aoFechar} largo>
      <form onSubmit={salvar} className="space-y-4">
        <fieldset disabled={!editar} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Selecao rotulo="Categoria" valor={categoria} aoMudar={setCategoria} opcoes={ativas} />
            <Selecao
              rotulo="Competência (mês da despesa)"
              valor={competencia}
              aoMudar={setCompetencia}
              opcoes={opcoesDeMes(-12, 2, competencia)}
            />
          </div>
          <Campo
            rotulo="Descrição"
            required
            maxLength={200}
            placeholder="Ex.: conta de energia de novembro"
            value={descricao}
            onChange={(e) => setDescricao(e.target.value)}
          />
          <div className="grid gap-3 sm:grid-cols-2">
            <CampoValor rotulo="Valor" valor={valor} aoMudar={setValor} required />
            <Campo
              rotulo="Vencimento"
              type="date"
              value={vencimento}
              onChange={(e) => setVencimento(e.target.value)}
            />
          </div>
          <label className="flex min-h-11 items-center gap-2.5 text-sm font-semibold">
            <input
              type="checkbox"
              checked={paga}
              onChange={(e) => setPaga(e.target.checked)}
              className="size-4 accent-azul"
            />
            Já foi paga
          </label>
          <div className="grid gap-3 sm:grid-cols-2">
            {paga && (
              <Campo
                rotulo="Data do pagamento"
                type="date"
                required
                max={hojeIso()}
                value={pagamento}
                onChange={(e) => setPagamento(e.target.value)}
              />
            )}
            <Selecao rotulo="Forma de pagamento" valor={forma} aoMudar={setForma} opcoes={FORMAS} />
          </div>
          <AreaTexto
            rotulo="Observação"
            maxLength={2000}
            value={observacao}
            onChange={(e) => setObservacao(e.target.value)}
          />
        </fieldset>

        <div className="rounded-bloco bg-gelo p-4 sm:p-5">
          <p className="mb-1.5 text-sm font-semibold">Comprovante</p>
          {despesa?.comprovante ? (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="min-w-0 flex-1 truncate text-suave">{despesa.comprovante_nome ?? "comprovante"}</span>
              <Botao
                tom="neutro"
                pequeno
                disabled={ocupado}
                onClick={() =>
                  executar(() => baixarArquivo(`/despesas/${despesa.id}/comprovante`, `comprovante-despesa-${despesa.id}`))
                }
              >
                Baixar
              </Botao>
              {editar && (
                <Botao
                  tom="perigo"
                  pequeno
                  disabled={ocupado}
                  onClick={() => {
                    if (confirm("Remover o comprovante desta despesa?"))
                      acao(() => api(`/despesas/${despesa.id}/comprovante`, { metodo: "DELETE" }), true);
                  }}
                >
                  Remover
                </Botao>
              )}
            </div>
          ) : (
            !editar && <p className="text-sm text-suave">Sem comprovante.</p>
          )}
          {editar && (
            <label className="mt-2 block text-sm">
              <span className="mb-1 block text-xs text-suave">
                {despesa?.comprovante ? "Trocar por outro" : "PDF ou foto (JPG, PNG, WebP), até 10 MB"} · só a equipe
                com acesso às despesas baixa
              </span>
              <input
                type="file"
                accept="application/pdf,image/jpeg,image/png,image/webp"
                onChange={(e) => setArquivo(e.target.files?.[0] ?? null)}
                className="block w-full text-sm file:mr-3 file:min-h-11 file:cursor-pointer file:rounded-full file:border-[1.5px] file:border-solid file:border-borda file:bg-white file:px-4 file:font-medium file:text-tinta hover:file:border-tinta lg:file:min-h-9"
              />
            </label>
          )}
        </div>

        {despesa && (
          <p className="text-xs text-suave">
            {despesa.recorrente_id ? "Gerada pela despesa recorrente. " : ""}
            {despesa.registrado_por ? `Lançada por ${despesa.registrado_por}.` : ""}
          </p>
        )}
        <Aviso>{erro}</Aviso>
        <div className={`${RODAPE_MODAL} flex flex-wrap items-center justify-between gap-2`}>
          <span className="empty:hidden">
            {despesa && editar && (
              <Botao
                tom="perigo"
                disabled={ocupado}
                onClick={() => {
                  if (confirm(`Excluir a despesa "${despesa.descricao}"?`))
                    acao(() => api(`/despesas/${despesa.id}`, { metodo: "DELETE" }), true);
                }}
              >
                Excluir
              </Botao>
            )}
          </span>
          <span className="ml-auto flex flex-wrap gap-2">
            <Botao tom="neutro" onClick={aoFechar}>
              {editar ? "Cancelar" : "Fechar"}
            </Botao>
            {editar && (
              <Botao type="submit" ocupado={ocupado} disabled={!categoria}>
                {despesa ? "Salvar" : "Lançar"}
              </Botao>
            )}
          </span>
        </div>
      </form>
    </Modal>
  );
}

/** Criar ou editar uma despesa recorrente (gerada todo mês pelo agendador). */
export function FormRecorrente({
  recorrente,
  categorias,
  aoFechar,
  aoSalvar,
}: {
  recorrente?: DespesaRecorrente;
  categorias: CategoriaDespesa[];
  aoFechar: () => void;
  aoSalvar: () => Promise<unknown>;
}) {
  const ativas = opcoesCategoria(categorias, recorrente?.categoria.id);
  const [categoria, setCategoria] = useState(String(recorrente?.categoria.id ?? ativas[0]?.valor ?? ""));
  const [descricao, setDescricao] = useState(recorrente?.descricao ?? "");
  const [valor, setValor] = useState(valorParaCampo(recorrente?.valor));
  const [dia, setDia] = useState(String(recorrente?.dia ?? 5));
  const [forma, setForma] = useState<string>(recorrente?.forma ?? "");
  const [inicio, setInicio] = useState(recorrente?.inicio ?? mesAtual());
  const [fim, setFim] = useState(recorrente?.fim ?? "");
  const [observacao, setObservacao] = useState(recorrente?.observacao ?? "");
  const { ocupado, erro, executar } = useAcao();

  function enviar(corpo: Record<string, unknown>, fechar = true) {
    executar(async () => {
      if (recorrente) await api(`/despesas/recorrentes/${recorrente.id}`, { metodo: "PATCH", corpo });
      else await api("/despesas/recorrentes", { corpo });
      await aoSalvar();
      if (fechar) aoFechar();
    });
  }

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    const corpo: Record<string, unknown> = {
      categoria_id: Number(categoria),
      descricao,
      valor: valorParaApi(valor),
      dia: Number(dia),
      forma: forma || null,
      observacao: observacao || null,
      fim: fim || null,
    };
    if (!recorrente) corpo.inicio = inicio;
    enviar(corpo);
  }

  const meses = opcoesDeMes(-12, 24, fim || null);
  return (
    <Modal titulo={recorrente ? "Despesa recorrente" : "Nova despesa recorrente"} aoFechar={aoFechar} largo>
      <form onSubmit={salvar} className="space-y-4">
        <p className="text-sm text-suave">
          Todo mês o sistema lança esta despesa “a pagar” sozinho, no começo do mês.
          {recorrente && " Mudanças valem a partir do próximo mês; a deste mês você edita na lista."}
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Selecao rotulo="Categoria" valor={categoria} aoMudar={setCategoria} opcoes={ativas} />
          <Campo
            rotulo="Descrição"
            required
            maxLength={200}
            placeholder="Ex.: aluguel da loja"
            value={descricao}
            onChange={(e) => setDescricao(e.target.value)}
          />
          <CampoValor rotulo="Valor" valor={valor} aoMudar={setValor} required />
          <Campo
            rotulo="Dia do vencimento"
            type="number"
            inputMode="numeric"
            min={1}
            max={31}
            required
            dica="31 = último dia do mês"
            value={dia}
            onChange={(e) => setDia(e.target.value)}
          />
          <Selecao rotulo="Forma de pagamento" valor={forma} aoMudar={setForma} opcoes={FORMAS} />
          {!recorrente && (
            <Selecao rotulo="Começa em" valor={inicio} aoMudar={setInicio} opcoes={opcoesDeMes(-12, 2)} />
          )}
          <Selecao
            rotulo="Termina em"
            valor={fim}
            aoMudar={setFim}
            opcoes={[{ valor: "", rotulo: "Sem data para acabar" }, ...meses]}
          />
        </div>
        <AreaTexto rotulo="Observação" maxLength={2000} value={observacao} onChange={(e) => setObservacao(e.target.value)} />
        <Aviso>{erro}</Aviso>
        <div className={`${RODAPE_MODAL} flex flex-wrap items-center justify-between gap-2`}>
          <span className="flex flex-wrap gap-2 empty:hidden">
            {recorrente && (
              <>
                <Botao tom="neutro" disabled={ocupado} onClick={() => enviar({ ativa: !recorrente.ativa })}>
                  {recorrente.ativa ? "Pausar" : "Retomar"}
                </Botao>
                <Botao
                  tom="perigo"
                  disabled={ocupado}
                  onClick={() => {
                    if (!confirm(`Excluir a recorrente "${recorrente.descricao}"? As despesas já lançadas continuam.`)) return;
                    executar(async () => {
                      await api(`/despesas/recorrentes/${recorrente.id}`, { metodo: "DELETE" });
                      await aoSalvar();
                      aoFechar();
                    });
                  }}
                >
                  Excluir
                </Botao>
              </>
            )}
          </span>
          <span className="ml-auto flex flex-wrap gap-2">
            <Botao tom="neutro" onClick={aoFechar}>
              Cancelar
            </Botao>
            <Botao type="submit" ocupado={ocupado} disabled={!categoria}>
              Salvar
            </Botao>
          </span>
        </div>
      </form>
    </Modal>
  );
}
