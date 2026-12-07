"use client";

import { useState } from "react";
import { opcoesDeMes } from "@/components/gestao/FormDespesa";
import {
  AreaTexto,
  Aviso,
  Botao,
  Campo,
  CampoValor,
  Chip,
  Modal,
  RODAPE_MODAL,
  Selecao,
  useAcao,
} from "@/components/ui";
import { ErroApi, api, mensagemDe } from "@/lib/api";
import { baixarArquivo } from "@/lib/gestao";
import { hojeIso, mesAtual, valorParaApi, valorParaCampo } from "@/lib/formato";
import type {
  CategoriaPessoal,
  ItemVeiculoPessoal,
  LancamentoPessoal,
  RecorrentePessoal,
  TipoPessoal,
  TipoVeiculoPessoal,
  VeiculoPessoal,
  VeiculoPessoalRef,
} from "@/lib/tipos";
import { ITEM_VEICULO, SoVoce, TIPO_VEICULO_PESSOAL } from "./comum";

const COMPROVANTE_MAX_MB = 10; // o mesmo limite da API

function opcoesCategoria(categorias: CategoriaPessoal[], tipo: TipoPessoal, atual?: number) {
  return categorias
    .filter((c) => c.tipo === tipo && (c.ativa || c.id === atual))
    .map((c) => ({ valor: String(c.id), rotulo: c.ativa ? c.nome : `${c.nome} (desativada)` }));
}

/** A categoria "Veículos" (padrão do gasto com veículo), se a pessoa ainda tiver. */
function categoriaVeiculos(categorias: CategoriaPessoal[]): string | undefined {
  const c = categorias.find((x) => x.tipo === "despesa" && x.ativa && x.nome.toLowerCase() === "veículos");
  return c ? String(c.id) : undefined;
}

const ITENS = [
  { valor: "", rotulo: "—" },
  ...(Object.keys(ITEM_VEICULO) as ItemVeiculoPessoal[]).map((i) => ({ valor: i, rotulo: ITEM_VEICULO[i] })),
];

function opcoesVeiculo(veiculos: (VeiculoPessoal | VeiculoPessoalRef)[], atual?: number | null) {
  return [
    { valor: "", rotulo: "Nenhum" },
    ...veiculos
      .filter((v) => !("ativo" in v) || v.ativo || v.id === atual)
      .map((v) => ({ valor: String(v.id), rotulo: v.descricao })),
  ];
}

/** Despesa ou receita: lançar, editar, pagar/receber, comprovante, excluir. */
export function FormLancamento({
  lancamento,
  tipoInicial = "despesa",
  categorias,
  veiculos,
  veiculoInicial,
  itemInicial,
  aoFechar,
  aoSalvar,
}: {
  lancamento?: LancamentoPessoal;
  tipoInicial?: TipoPessoal;
  categorias: CategoriaPessoal[];
  veiculos: VeiculoPessoal[];
  /** abrindo da tela do veículo: já vem com ele */
  veiculoInicial?: number;
  itemInicial?: ItemVeiculoPessoal;
  aoFechar: () => void;
  aoSalvar: () => Promise<unknown>;
}) {
  const [tipo, setTipo] = useState<TipoPessoal>(lancamento?.tipo ?? tipoInicial);
  const [veiculo, setVeiculo] = useState(String(lancamento?.veiculo?.id ?? veiculoInicial ?? ""));
  const [item, setItem] = useState<string>(lancamento?.item_veiculo ?? itemInicial ?? "");
  const padrao = (t: TipoPessoal, comVeiculo: boolean) =>
    (comVeiculo && t === "despesa" ? categoriaVeiculos(categorias) : undefined) ??
    opcoesCategoria(categorias, t)[0]?.valor ??
    "";
  const [categoria, setCategoria] = useState(String(lancamento?.categoria.id ?? padrao(tipo, Boolean(veiculo))));
  const [descricao, setDescricao] = useState(
    lancamento?.descricao ?? (itemInicial && itemInicial !== "outro" ? ITEM_VEICULO[itemInicial] : ""),
  );
  const [valor, setValor] = useState(valorParaCampo(lancamento?.valor));
  const [vencimento, setVencimento] = useState(lancamento?.vencimento ?? "");
  const [quitado, setQuitado] = useState(lancamento ? lancamento.quitado : false);
  const [quitadoEm, setQuitadoEm] = useState(lancamento?.data_pagamento ?? hojeIso());
  const [observacao, setObservacao] = useState(lancamento?.observacao ?? "");
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [criadoId, setCriadoId] = useState<number | null>(null);
  const { ocupado, erro, executar } = useAcao();
  const receita = tipo === "receita";

  function trocarTipo(novo: TipoPessoal) {
    setTipo(novo);
    setCategoria(padrao(novo, Boolean(veiculo)));
    if (novo === "receita") setItem("");
  }

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    const corpo: Record<string, unknown> = {
      categoria_id: Number(categoria),
      veiculo_id: veiculo ? Number(veiculo) : null,
      item_veiculo: veiculo && !receita && item ? item : null,
      descricao,
      valor: valorParaApi(valor),
      vencimento: vencimento || null,
      data_pagamento: quitado ? quitadoEm || null : null,
      observacao: observacao || null,
    };
    executar(async () => {
      if (arquivo && arquivo.size > COMPROVANTE_MAX_MB * 1024 * 1024)
        throw new ErroApi(413, `Comprovante muito grande (máx. ${COMPROVANTE_MAX_MB} MB).`);
      if (!quitado && !vencimento)
        throw new ErroApi(422, receita ? "Informe quando vai receber (ou marque que já recebeu)." : "Informe o vencimento (ou marque que já pagou).");
      const id = lancamento?.id ?? criadoId;
      const salvo = id
        ? await api<LancamentoPessoal>(`/minha-area/lancamentos/${id}`, { metodo: "PATCH", corpo })
        : await api<LancamentoPessoal>("/minha-area/lancamentos", { corpo: { ...corpo, tipo } });
      if (!lancamento) setCriadoId(salvo.id);
      if (arquivo) {
        try {
          await api(`/minha-area/lancamentos/${salvo.id}/comprovante`, { arquivo });
        } catch (e) {
          await aoSalvar();
          throw new ErroApi(0, `Foi salvo, mas o comprovante não foi enviado: ${mensagemDe(e)}`);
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

  const titulo = lancamento ? (receita ? "Receita" : "Despesa") : receita ? "Lançar receita" : "Lançar despesa";
  return (
    <Modal titulo={titulo} aoFechar={aoFechar} largo>
      <form onSubmit={salvar} className="space-y-4">
        {!lancamento && (
          <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Tipo">
            <Chip ativo={!receita} onClick={() => trocarTipo("despesa")}>
              Despesa (saída)
            </Chip>
            <Chip ativo={receita} onClick={() => trocarTipo("receita")}>
              Receita (entrada)
            </Chip>
            <SoVoce className="ml-auto" />
          </div>
        )}
        <Campo
          rotulo="Descrição"
          required
          maxLength={200}
          placeholder={receita ? "Ex.: salário de dezembro, aluguel da casa da praia" : "Ex.: conta de luz, escola, plano de saúde"}
          value={descricao}
          onChange={(e) => setDescricao(e.target.value)}
        />
        <div className="grid gap-3 sm:grid-cols-2">
          <CampoValor rotulo="Valor" valor={valor} aoMudar={setValor} required />
          <Selecao
            rotulo="Categoria"
            valor={categoria}
            aoMudar={setCategoria}
            opcoes={opcoesCategoria(categorias, tipo, lancamento?.categoria.id)}
          />
          <Campo
            rotulo={receita ? "Previsto para" : "Vencimento"}
            type="date"
            value={vencimento}
            dica={receita ? "Se passar da data sem receber, aparece nos avisos" : "Avisamos 7 dias antes e no dia (veículo: 15 dias antes)"}
            onChange={(e) => setVencimento(e.target.value)}
          />
          {veiculos.length > 0 && (
            <Selecao
              rotulo="Veículo"
              valor={veiculo}
              aoMudar={(v) => {
                setVeiculo(v);
                if (!v) setItem("");
                else if (!lancamento && !receita) setCategoria(padrao("despesa", true));
              }}
              opcoes={opcoesVeiculo(veiculos, lancamento?.veiculo?.id)}
            />
          )}
          {veiculo && !receita && (
            <Selecao rotulo="Item do veículo" valor={item} aoMudar={setItem} opcoes={ITENS} />
          )}
        </div>
        <label className="flex min-h-11 items-center gap-2.5 text-sm font-semibold">
          <input type="checkbox" checked={quitado} onChange={(e) => setQuitado(e.target.checked)} className="size-4 accent-azul" />
          {receita ? "Já recebi" : "Já paguei"}
        </label>
        {quitado && (
          <Campo
            rotulo={receita ? "Recebido em" : "Pago em"}
            type="date"
            required
            max={hojeIso()}
            className="sm:max-w-[calc(50%-0.375rem)]"
            value={quitadoEm}
            onChange={(e) => setQuitadoEm(e.target.value)}
          />
        )}
        <AreaTexto rotulo="Observação" maxLength={2000} value={observacao} onChange={(e) => setObservacao(e.target.value)} />

        <div className="rounded-bloco bg-gelo p-4 sm:p-5">
          <p className="mb-1.5 text-sm font-semibold">Comprovante</p>
          {lancamento?.comprovante && (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="min-w-0 flex-1 truncate text-suave">{lancamento.comprovante_nome ?? "comprovante"}</span>
              <Botao
                tom="neutro"
                pequeno
                disabled={ocupado}
                onClick={() =>
                  executar(() =>
                    baixarArquivo(`/minha-area/lancamentos/${lancamento.id}/comprovante`, `comprovante-${lancamento.id}`),
                  )
                }
              >
                Baixar
              </Botao>
              <Botao
                tom="perigo"
                pequeno
                disabled={ocupado}
                onClick={() => {
                  if (confirm("Remover o comprovante?"))
                    acao(() => api(`/minha-area/lancamentos/${lancamento.id}/comprovante`, { metodo: "DELETE" }), true);
                }}
              >
                Remover
              </Botao>
            </div>
          )}
          <label className="mt-2 block text-sm">
            <span className="mb-1 block text-xs text-suave">
              {lancamento?.comprovante ? "Trocar por outro" : "PDF ou foto (JPG, PNG, WebP), até 10 MB"} · só você baixa
            </span>
            <input
              type="file"
              accept="application/pdf,image/jpeg,image/png,image/webp"
              onChange={(e) => setArquivo(e.target.files?.[0] ?? null)}
              className="block w-full text-sm file:mr-3 file:min-h-11 file:cursor-pointer file:rounded-full file:border-[1.5px] file:border-solid file:border-borda file:bg-white file:px-4 file:font-medium file:text-tinta hover:file:border-tinta lg:file:min-h-9"
            />
          </label>
        </div>

        {lancamento?.recorrente_id && (
          <p className="text-xs text-suave">Lançado sozinho por uma conta de todo mês. Mudar aqui vale só para este mês.</p>
        )}
        <Aviso>{erro}</Aviso>
        <div className={`${RODAPE_MODAL} flex flex-wrap items-center justify-between gap-2`}>
          <span className="empty:hidden">
            {lancamento && (
              <Botao
                tom="perigo"
                disabled={ocupado}
                onClick={() => {
                  if (confirm(`Excluir "${lancamento.descricao}"?`))
                    acao(() => api(`/minha-area/lancamentos/${lancamento.id}`, { metodo: "DELETE" }), true);
                }}
              >
                Excluir
              </Botao>
            )}
          </span>
          <span className="ml-auto flex flex-wrap gap-2">
            <Botao tom="neutro" onClick={aoFechar}>
              Cancelar
            </Botao>
            <Botao type="submit" ocupado={ocupado} disabled={!categoria}>
              {lancamento ? "Salvar" : "Lançar"}
            </Botao>
          </span>
        </div>
      </form>
    </Modal>
  );
}

/** Conta ou receita de todo mês (aluguel, salário, escola): lançada sozinha no começo do mês. */
export function FormRecorrentePessoal({
  recorrente,
  tipoInicial = "despesa",
  categorias,
  veiculos,
  aoFechar,
  aoSalvar,
}: {
  recorrente?: RecorrentePessoal;
  tipoInicial?: TipoPessoal;
  categorias: CategoriaPessoal[];
  veiculos: VeiculoPessoal[];
  aoFechar: () => void;
  aoSalvar: () => Promise<unknown>;
}) {
  const [tipo, setTipo] = useState<TipoPessoal>(recorrente?.tipo ?? tipoInicial);
  const [categoria, setCategoria] = useState(
    String(recorrente?.categoria.id ?? opcoesCategoria(categorias, tipo)[0]?.valor ?? ""),
  );
  const [descricao, setDescricao] = useState(recorrente?.descricao ?? "");
  const [valor, setValor] = useState(valorParaCampo(recorrente?.valor));
  const [dia, setDia] = useState(String(recorrente?.dia ?? 10));
  const [veiculo, setVeiculo] = useState(String(recorrente?.veiculo?.id ?? ""));
  const [item, setItem] = useState<string>(recorrente?.item_veiculo ?? "");
  const [inicio, setInicio] = useState(recorrente?.inicio ?? mesAtual());
  const [fim, setFim] = useState(recorrente?.fim ?? "");
  const [observacao, setObservacao] = useState(recorrente?.observacao ?? "");
  const { ocupado, erro, executar } = useAcao();
  const receita = tipo === "receita";

  function enviar(corpo: Record<string, unknown>) {
    executar(async () => {
      if (recorrente) await api(`/minha-area/recorrentes/${recorrente.id}`, { metodo: "PATCH", corpo });
      else await api("/minha-area/recorrentes", { corpo });
      await aoSalvar();
      aoFechar();
    });
  }

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    const corpo: Record<string, unknown> = {
      categoria_id: Number(categoria),
      descricao,
      valor: valorParaApi(valor),
      dia: Number(dia),
      veiculo_id: veiculo ? Number(veiculo) : null,
      item_veiculo: veiculo && !receita && item ? item : null,
      fim: fim || null,
      observacao: observacao || null,
    };
    if (!recorrente) Object.assign(corpo, { tipo, inicio });
    enviar(corpo);
  }

  return (
    <Modal titulo={recorrente ? (receita ? "Receita de todo mês" : "Conta de todo mês") : "Novo lançamento de todo mês"} aoFechar={aoFechar} largo>
      <form onSubmit={salvar} className="space-y-4">
        <p className="text-sm text-suave">
          Todo mês o sistema lança {receita ? "esta receita “a receber”" : "esta conta “a pagar”"} sozinho, no começo do
          mês, e avisa perto do dia.
          {recorrente && " Mudanças valem a partir do próximo mês; a deste mês você muda em Lançamentos."}
        </p>
        {!recorrente && (
          <div className="flex flex-wrap gap-2" role="group" aria-label="Tipo">
            <Chip
              ativo={!receita}
              onClick={() => {
                setTipo("despesa");
                setCategoria(opcoesCategoria(categorias, "despesa")[0]?.valor ?? "");
              }}
            >
              Conta (saída)
            </Chip>
            <Chip
              ativo={receita}
              onClick={() => {
                setTipo("receita");
                setItem("");
                setCategoria(opcoesCategoria(categorias, "receita")[0]?.valor ?? "");
              }}
            >
              Receita (entrada)
            </Chip>
          </div>
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          <Campo
            rotulo="Descrição"
            required
            maxLength={200}
            placeholder={receita ? "Ex.: salário, aluguel recebido" : "Ex.: aluguel da casa, escola, internet"}
            value={descricao}
            onChange={(e) => setDescricao(e.target.value)}
          />
          <Selecao rotulo="Categoria" valor={categoria} aoMudar={setCategoria} opcoes={opcoesCategoria(categorias, tipo, recorrente?.categoria.id)} />
          <CampoValor rotulo="Valor" valor={valor} aoMudar={setValor} required />
          <Campo
            rotulo={receita ? "Dia em que entra" : "Dia do vencimento"}
            type="number"
            inputMode="numeric"
            min={1}
            max={31}
            required
            dica="31 = último dia do mês"
            value={dia}
            onChange={(e) => setDia(e.target.value)}
          />
          {veiculos.length > 0 && (
            <Selecao
              rotulo="Veículo (opcional)"
              valor={veiculo}
              aoMudar={(v) => {
                setVeiculo(v);
                if (!v) setItem("");
              }}
              opcoes={opcoesVeiculo(veiculos, recorrente?.veiculo?.id)}
            />
          )}
          {veiculo && !receita && <Selecao rotulo="Item do veículo" valor={item} aoMudar={setItem} opcoes={ITENS} />}
          {!recorrente && <Selecao rotulo="Começa em" valor={inicio} aoMudar={setInicio} opcoes={opcoesDeMes(-12, 2)} />}
          <Selecao
            rotulo="Termina em"
            valor={fim}
            aoMudar={setFim}
            opcoes={[{ valor: "", rotulo: "Sem data para acabar" }, ...opcoesDeMes(-12, 36, fim || null)]}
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
                    if (!confirm(`Excluir "${recorrente.descricao}"? O que já foi lançado continua.`)) return;
                    executar(async () => {
                      await api(`/minha-area/recorrentes/${recorrente.id}`, { metodo: "DELETE" });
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

const TIPOS_VEICULO = (Object.keys(TIPO_VEICULO_PESSOAL) as TipoVeiculoPessoal[]).map((t) => ({
  valor: t,
  rotulo: TIPO_VEICULO_PESSOAL[t],
}));

/** Cadastrar ou editar um veículo da pessoa (não é do estoque da loja). */
export function FormVeiculoPessoal({
  veiculo,
  aoFechar,
  aoSalvar,
}: {
  veiculo?: VeiculoPessoal;
  aoFechar: () => void;
  aoSalvar: (salvo: VeiculoPessoal) => Promise<unknown> | void;
}) {
  const [tipo, setTipo] = useState<TipoVeiculoPessoal>(veiculo?.tipo ?? "carro");
  const [descricao, setDescricao] = useState(veiculo?.descricao ?? "");
  const [placa, setPlaca] = useState(veiculo?.placa ?? "");
  const [ano, setAno] = useState(veiculo?.ano ? String(veiculo.ano) : "");
  const [cor, setCor] = useState(veiculo?.cor ?? "");
  const [observacao, setObservacao] = useState(veiculo?.observacao ?? "");
  const { ocupado, erro, executar } = useAcao();

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    const corpo = {
      tipo,
      descricao,
      placa: placa || null,
      ano: ano ? Number(ano) : null,
      cor: cor || null,
      observacao: observacao || null,
    };
    executar(async () => {
      const salvo = veiculo
        ? await api<VeiculoPessoal>(`/minha-area/veiculos/${veiculo.id}`, { metodo: "PATCH", corpo })
        : await api<VeiculoPessoal>("/minha-area/veiculos", { corpo });
      await aoSalvar(salvo);
      aoFechar();
    });
  }

  return (
    <Modal titulo={veiculo ? "Editar veículo" : "Cadastrar veículo"} aoFechar={aoFechar}>
      <form onSubmit={salvar} className="space-y-4">
        <p className="text-sm text-suave">
          Um veículo seu, fora do estoque da loja. IPVA, licenciamento, seguro e revisão ficam guardados nele, com aviso 15
          dias antes, 7 dias antes e no dia.
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Selecao rotulo="Tipo" valor={tipo} aoMudar={setTipo} opcoes={TIPOS_VEICULO} />
          <Campo
            rotulo="Nome"
            required
            maxLength={120}
            placeholder="Ex.: Hilux prata, CG da Ana"
            value={descricao}
            onChange={(e) => setDescricao(e.target.value)}
          />
          <Campo
            rotulo="Placa (opcional)"
            maxLength={8}
            autoCapitalize="characters"
            value={placa}
            onChange={(e) => setPlaca(e.target.value.toUpperCase())}
          />
          <Campo
            rotulo="Ano (opcional)"
            type="number"
            inputMode="numeric"
            min={1900}
            max={2100}
            value={ano}
            onChange={(e) => setAno(e.target.value)}
          />
          <Campo rotulo="Cor (opcional)" maxLength={40} value={cor} onChange={(e) => setCor(e.target.value)} />
        </div>
        <AreaTexto rotulo="Observação" maxLength={2000} value={observacao} onChange={(e) => setObservacao(e.target.value)} />
        <Aviso>{erro}</Aviso>
        <div className="flex justify-end gap-2">
          <Botao tom="neutro" onClick={aoFechar}>
            Cancelar
          </Botao>
          <Botao type="submit" ocupado={ocupado}>
            Salvar
          </Botao>
        </div>
      </form>
    </Modal>
  );
}
