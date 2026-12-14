"use client";

/**
 * Venda nova em três etapas: Comprador → Pagamento → Resumo.
 *
 * Caminho rápido (contrato, "baixa em dois toques"): "Vender" abre já preenchido (à vista, preço
 * anunciado, vendedor = quem está logado); escolhido o comprador, "Confirmar à vista" grava.
 * O resto (entradas, troca, financiamento, parcelado) fica na etapa Pagamento, com o "falta /
 * sobra" até as partes fecharem o valor. A API confere tudo de novo e o resumo vem dela
 * (`/vendas/previa`), com as mesmas regras da gravação.
 */
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import useSWR from "swr";
import { CamposComissao, type EstadoComissao, comissaoParaApi, erroComissao, estadoDe } from "@/components/comissoes/Comissao";
import { useEu, usePode } from "@/components/Sessao";
import {
  Aviso,
  Botao,
  CLASSE_CAMPO,
  Campo,
  CampoValor,
  Carregando,
  Cartao,
  Etiqueta,
  Selecao,
  Titulo,
  Vazio,
  classeBotao,
  useAcao,
} from "@/components/ui";
import { ErroApi, api, buscar, mensagemDe } from "@/lib/api";
import { STATUS_COBRANCA, data, hojeIso, moeda, percentual, placa, somarDias, telefone } from "@/lib/formato";
import type { Cliente, ConfigVenda, TipoPagamento, Veiculo, VeiculoDetalhe, Venda, VendedorOpcao } from "@/lib/tipos";
import { TIPO_PAGAMENTO, centavos, documentoValido, paraCampo } from "@/lib/venda";
import { DadosDoCliente, EscolherComprador, erroDocumento, erroEmail } from "./Comprador";
import { DocumentosDaVenda, PartesDaVenda } from "./Documentos";
import { EditorParte, Saldo } from "./Pagamento";
import { CLIENTE_VAZIO, type DadosCliente, type Parte, corpoDaVenda, novaParte, parcelaDe, somaPartes } from "./estado";

type Etapa = "comprador" | "pagamento" | "resumo";

interface Previa {
  comprador: string;
  veiculo: string;
  vendedor: string;
  data_venda: string;
  valor: string;
  preco_anunciado: string | null;
  pagamentos: {
    tipo: TipoPagamento;
    valor: string;
    descricao: string;
    numero_parcelas: number | null;
    valor_parcela: string | null;
    total_parcelado: string | null;
    primeiro_vencimento: string | null;
    taxa_mes: string | null;
  }[];
  lucro: string | null;
  imposto: string | null;
  lucro_liquido: string | null;
  comissao: string | null;
  acontece: string[];
  avisos: string[];
}

const ETAPAS: { chave: Etapa; rotulo: string }[] = [
  { chave: "comprador", rotulo: "Comprador" },
  { chave: "pagamento", rotulo: "Pagamento" },
  { chave: "resumo", rotulo: "Resumo" },
];

function Passos({ atual, aoIr }: { atual: Etapa; aoIr: (e: Etapa) => void }) {
  const indice = ETAPAS.findIndex((e) => e.chave === atual);
  return (
    <ol className="mb-6 grid grid-cols-3 gap-2" aria-label="Etapas da venda">
      {ETAPAS.map((e, i) => (
        <li key={e.chave}>
          <button
            type="button"
            disabled={i > indice}
            onClick={() => aoIr(e.chave)}
            aria-current={i === indice ? "step" : undefined}
            className={`flex min-h-11 w-full items-center justify-center gap-2 rounded-full border-[1.5px] px-2 text-sm font-medium transition-colors disabled:cursor-default sm:justify-start sm:px-2 sm:text-base ${
              i === indice
                ? "border-tinta bg-tinta text-white"
                : i < indice
                  ? "border-tinta/45 bg-white text-tinta hover:border-tinta"
                  : "border-borda bg-transparent text-suave"
            }`}
          >
            <span
              className={`hidden size-7 shrink-0 place-items-center rounded-full text-xs font-semibold sm:grid ${
                i === indice ? "bg-amarelo text-tinta" : i < indice ? "bg-gelo" : "bg-white"
              }`}
            >
              {i < indice ? "✓" : i + 1}
            </span>
            <span className="truncate">{e.rotulo}</span>
          </button>
        </li>
      ))}
    </ol>
  );
}

function CartaoVeiculo({ v }: { v: VeiculoDetalhe }) {
  return (
    <Cartao className="mb-4 flex items-center gap-4 p-4 sm:p-5">
      {v.foto_capa ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={v.foto_capa} alt="" className="size-16 shrink-0 rounded-bloco object-cover" />
      ) : (
        <div className="grid size-16 shrink-0 place-items-center rounded-bloco bg-gelo text-xs text-suave">Sem foto</div>
      )}
      <div className="min-w-0">
        <p className="truncate text-lg font-semibold leading-snug">
          {v.marca} {v.modelo} {v.ano_modelo ?? ""}
        </p>
        <p className="truncate text-sm text-suave">
          {placa(v.placa)}
          {v.cor ? ` · ${v.cor}` : ""}
        </p>
        <p className="num text-sm text-azul">
          {v.preco_venda ? `Anunciado por ${moeda(v.preco_venda)}` : "Sem preço anunciado"}
        </p>
      </div>
    </Cartao>
  );
}

/**
 * Rodapé com os botões da etapa: fica preso no fim da tela, acima da barra do celular. O erro da
 * API e o motivo de o botão estar desativado ficam AQUI, junto do botão: em formulário longo,
 * um aviso no fim da página ficava fora da tela e o toque parecia não fazer nada.
 */
function Rodape({ children, erro, motivo }: { children: React.ReactNode; erro?: string | null; motivo?: string | null }) {
  return (
    <div className="sticky bottom-[calc(4rem+env(safe-area-inset-bottom)+0.5rem)] z-20 mt-6 lg:bottom-4">
      <div className="space-y-2 rounded-cartao border-[1.5px] border-tinta/15 bg-white p-2 sm:space-y-3 sm:p-4 sm:pl-6">
        <Aviso>{erro}</Aviso>
        {!erro && motivo && (
          <p role="status" className="px-2 text-sm text-suave sm:px-0">
            {motivo}
          </p>
        )}
        <div className="flex flex-wrap items-center justify-end gap-2 [&>button]:flex-auto [&>button]:whitespace-nowrap max-sm:[&>button]:px-4 sm:[&>button]:flex-none">
          {children}
        </div>
      </div>
    </div>
  );
}

/** Título de bloco (display; o da página é o <Titulo>). */
function TituloBloco({ children, className = "mb-5" }: { children: React.ReactNode; className?: string }) {
  return <h2 className={`titulo-display text-[26px] sm:text-[28px] ${className}`}>{children}</h2>;
}

function Linha({ rotulo, children, forte }: { rotulo: string; children: React.ReactNode; forte?: boolean }) {
  return (
    <div className={`flex justify-between gap-4 py-2.5 ${forte ? "text-base font-semibold" : ""}`}>
      <dt className={forte ? "" : "text-suave"}>{rotulo}</dt>
      <dd className="num text-right">{children}</dd>
    </div>
  );
}

function Conteudo({ veiculoId }: { veiculoId: number }) {
  const { data: v, error } = useSWR<VeiculoDetalhe>(`/veiculos/${veiculoId}`, buscar, {
    revalidateOnFocus: false,
  });
  const [registrada, setRegistrada] = useState<Venda | null>(null);
  // Já vendido (ex.: voltou pelo navegador depois de confirmar): mostra a venda e os documentos.
  const { data: jaVendida } = useSWR<Venda>(
    !registrada && v?.venda ? `/vendas/${v.venda.id}` : null,
    buscar,
    { revalidateOnFocus: false, shouldRetryOnError: false },
  );
  if (registrada) return <VendaRegistrada venda={registrada} />;
  if (jaVendida?.status === "ativa") return <VendaRegistrada venda={jaVendida} />;
  if (error) {
    return <Aviso>{error instanceof ErroApi && error.status === 404 ? "Veículo não encontrado." : mensagemDe(error)}</Aviso>;
  }
  if (!v) return <Carregando />;
  if (v.situacao !== "a_venda" || v.venda) {
    // quem não acompanha vendas não recebe `v.venda`: a etapa diz que já foi vendido
    const vendido = v.venda || ["vendido", "pos_venda", "concluido"].includes(v.situacao);
    return (
      <Aviso>
        {vendido
          ? "Este veículo já foi vendido."
          : "Este veículo não está à venda. Mude a etapa para “à venda” na página dele antes de registrar a venda."}{" "}
        <Link href={`/estoque/${v.id}`} className="underline">
          Voltar ao veículo
        </Link>
      </Aviso>
    );
  }
  return <Formulario v={v} aoRegistrar={setRegistrada} />;
}

function Formulario({ v, aoRegistrar }: { v: VeiculoDetalhe; aoRegistrar: (venda: Venda) => void }) {
  const eu = useEu();
  const pode = usePode();
  const router = useRouter();
  const veiculoId = v.id;
  const { data: config } = useSWR<ConfigVenda>("/configuracoes/venda", buscar);
  const escolheVendedor = pode("vendas.ver_todas");
  const { data: vendedores } = useSWR<VendedorOpcao[]>(escolheVendedor ? "/usuarios/vendedores" : null, buscar);
  // Dono e gerente podem definir a comissão desta venda (vem com a regra do vendedor escolhido).
  const defineComissao = pode("comissoes.definir");

  const [etapa, setEtapa] = useState<Etapa>("comprador");
  const [cliente, setCliente] = useState<Cliente | null>(null);
  const [novo, setNovo] = useState(false);
  const [dados, setDados] = useState<DadosCliente>(CLIENTE_VAZIO);
  // Caminho rápido: à vista pelo preço anunciado
  const [valor, setValor] = useState(() =>
    v.preco_venda ? paraCampo(Math.round(Number(v.preco_venda) * 100)) : "",
  );
  const [partes, setPartes] = useState<Parte[]>(() => [novaParte("entrada", valor)]);
  const [vendedorId, setVendedorIdBruto] = useState(String(eu.id));
  // null = não mexeram: vale a regra do vendedor (a API aplica); trocar o vendedor volta a ela
  const [comissao, setComissao] = useState<EstadoComissao | null>(null);
  const setVendedorId = (id: string) => {
    setVendedorIdBruto(id);
    setComissao(null);
  };
  const vendedorEscolhido = vendedores?.find((x) => String(x.id) === vendedorId);
  const estadoComissao =
    comissao ?? estadoDe(vendedorEscolhido?.comissao_regra ?? null, vendedorEscolhido?.comissao_valor ?? null);
  const [dataVenda, setDataVenda] = useState(hojeIso());
  const [observacoes, setObservacoes] = useState("");
  const [previa, setPrevia] = useState<Previa | null>(null);
  const [pedirCpf, setPedirCpf] = useState(false);
  const acao = useAcao();

  const taxaMes = Number(config?.crediario_taxa_mes ?? 0);
  const valorCentavos = centavos(valor) ?? 0;
  const diferenca = valorCentavos - somaPartes(partes);
  const temParcelado = partes.some((p) => p.tipo === "parcelado_loja");
  const temFinanciamento = partes.some((p) => p.tipo === "financiamento");
  const cpfAtual = cliente?.cpf_cnpj || dados.cpf_cnpj;
  // Parcelado sem CPF: o campo aparece no próprio parcelado (e continua lá até sair da etapa)
  const faltaCpf = temParcelado && !cliente?.cpf_cnpj && !documentoValido(dados.cpf_cnpj);
  const precisaCpf = temParcelado && (pedirCpf || faltaCpf);
  const anunciado = v.preco_venda ? Math.round(Number(v.preco_venda) * 100) : null;
  const rapido =
    partes.length === 1 && partes[0].tipo === "entrada" && centavos(partes[0].valor) === valorCentavos && valorCentavos > 0;

  const compradorPronto = cliente !== null || (novo && dados.nome.trim().length > 1);
  const docInvalido = erroDocumento(dados.cpf_cnpj);
  const emailInvalido = !!erroEmail(dados.email);
  const motivoComprador = !compradorPronto
    ? novo
      ? "Falta o nome do comprador."
      : "Escolha o comprador ou cadastre um novo."
    : docInvalido
      ? "Confira o CPF/CNPJ do comprador."
      : emailInvalido
        ? "Confira o e-mail do comprador."
        : null;

  const corpo = useMemo(
    () =>
      corpoDaVenda({
        veiculoId,
        cliente,
        dados,
        valor,
        partes,
        vendedorId: Number(vendedorId),
        dataVenda,
        observacoes,
        comissao: comissao === null ? undefined : comissaoParaApi(comissao),
      }),
    [veiculoId, cliente, dados, valor, partes, vendedorId, dataVenda, observacoes, comissao],
  );


  // O erro da API vale para os dados enviados: mudou qualquer coisa, ele some (senão o erro de
  // uma troca já removida continuaria na tela).
  const chaveCorpo = useMemo(() => JSON.stringify(corpo), [corpo]);
  const [corpoDoErro, setCorpoDoErro] = useState<string | null>(null);
  const erro = acao.erro && corpoDoErro === chaveCorpo ? acao.erro : null;

  const mudarDados = (campo: keyof DadosCliente, valorCampo: string) => setDados((d) => ({ ...d, [campo]: valorCampo }));
  const mudarParte = (chave: number, mudanca: Partial<Parte>) =>
    setPartes((ps) => ps.map((p) => (p.chave === chave ? { ...p, ...mudanca } : p)));

  function adicionar(tipo: TipoPagamento) {
    const falta = Math.max(diferenca, 0);
    setPartes((ps) => [...ps, novaParte(tipo, falta > 0 ? paraCampo(falta) : "")]);
  }

  function ajustarUltima() {
    setPartes((ps) => {
      if (!ps.length) return ps;
      const ultima = ps[ps.length - 1];
      const novoValor = (centavos(ultima.valor) ?? 0) + diferenca;
      if (novoValor <= 0) return ps;
      return [...ps.slice(0, -1), { ...ultima, valor: paraCampo(novoValor), valorParcela: "" }];
    });
  }

  function escolherNovo(texto: string) {
    const digitos = texto.replace(/\D/g, "");
    const comDigitos = /^[\d\s().\-/]+$/.test(texto) && digitos.length > 0;
    setNovo(true);
    setCliente(null);
    setDados({
      ...CLIENTE_VAZIO,
      nome: comDigitos ? "" : texto,
      cpf_cnpj: comDigitos && documentoValido(digitos) ? texto : "",
      telefone: comDigitos && !documentoValido(digitos) ? texto : "",
    });
  }

  // Valor fechado mudou: no caminho rápido a única parte acompanha
  function mudarValor(novoValor: string) {
    setValor(novoValor);
    if (rapido) setPartes((ps) => [{ ...ps[0], valor: novoValor }]);
  }

  function confirmar() {
    setCorpoDoErro(chaveCorpo);
    acao.executar(async () => {
      const venda = await api<Venda>("/vendas", { corpo });
      aoRegistrar(venda);
      window.scrollTo({ top: 0 });
    });
  }

  function irParaResumo() {
    setCorpoDoErro(chaveCorpo);
    setPrevia(null);
    acao.executar(async () => {
      setPrevia(await api<Previa>("/vendas/previa", { corpo }));
      setEtapa("resumo");
      window.scrollTo({ top: 0 });
    });
  }

  function irPara(e: Etapa) {
    acao.limparErro();
    if (e === "pagamento") setPedirCpf(!cliente?.cpf_cnpj && !documentoValido(dados.cpf_cnpj));
    setEtapa(e);
    window.scrollTo({ top: 0 });
  }

  const desconto = anunciado !== null && valorCentavos > 0 ? valorCentavos - anunciado : 0;
  const tiposDisponiveis: TipoPagamento[] = ["entrada", "troca", "financiamento", "parcelado_loja"].filter(
    (t) =>
      (t !== "parcelado_loja" || (!temParcelado && !temFinanciamento)) &&
      (t !== "financiamento" || (!temParcelado && !temFinanciamento)),
  ) as TipoPagamento[];
  const parcelaCurta = partes.some((p) => {
    if (p.tipo !== "parcelado_loja") return false;
    const n = Number(p.parcelas) || 0;
    return n < 1 || parcelaDe(p, taxaMes).valor * n < (centavos(p.valor) ?? 0);
  });
  const trocaIncompleta = partes.some((p) => p.tipo === "troca" && (!p.troca.marca.trim() || !p.troca.modelo.trim()));
  const partesInvalidas = partes.some((p) => (centavos(p.valor) ?? 0) <= 0);
  const vencimentoPassado = partes.some(
    (p) => p.tipo === "parcelado_loja" && (p.vencimento || somarDias(dataVenda, 30)) < hojeIso(),
  );
  const motivoPagamento = trocaIncompleta
    ? "Falta a marca ou o modelo do veículo da troca."
    : parcelaCurta
      ? "Confira o parcelado: o número de parcelas e o valor da parcela."
      : faltaCpf
        ? "Falta o CPF/CNPJ do comprador para o carnê."
        : partesInvalidas
          ? "Toda parte precisa de um valor maior que zero."
          : vencimentoPassado
            ? "O 1º vencimento do carnê já passou: escolha uma data a partir de hoje."
            : !compradorPronto
              ? "Falta o comprador."
              : docInvalido
                ? "Confira o CPF/CNPJ do comprador."
                : emailInvalido
                  ? "Confira o e-mail do comprador."
                  : null;
  const podeResumo =
    compradorPronto &&
    !emailInvalido &&
    !vencimentoPassado &&
    !docInvalido &&
    partes.length > 0 &&
    diferenca === 0 &&
    !parcelaCurta &&
    !trocaIncompleta &&
    !partesInvalidas &&
    !faltaCpf;

  return (
    <>
      <Link href={`/estoque/${v.id}`} className={`${classeBotao("fantasma", true)} -ml-4 mb-3`}>
        ‹ {v.marca} {v.modelo}
      </Link>
      <Titulo sobre="Venda">Nova venda</Titulo>
      <Passos atual={etapa} aoIr={irPara} />
      <CartaoVeiculo v={v} />

      {etapa === "comprador" && (
        <>
          <Cartao className="pad-cartao">
            <TituloBloco>Quem comprou?</TituloBloco>
            <EscolherComprador
              cliente={cliente}
              novo={novo}
              dados={dados}
              aoEscolher={(c) => {
                setCliente(c);
                setNovo(false);
                setDados(CLIENTE_VAZIO);
              }}
              aoNovo={escolherNovo}
              mudar={mudarDados}
            />
          </Cartao>
          <Rodape erro={erro} motivo={motivoComprador}>
            {rapido && (
              <p className="w-full px-2 text-sm sm:mr-auto sm:w-auto sm:px-0">
                <b className="font-semibold">À vista</b> por <b className="num font-semibold">{moeda(valorCentavos / 100)}</b>
                {anunciado === valorCentavos && " (anunciado)"} · vendedor{" "}
                <b className="font-semibold">{vendedores?.find((x) => String(x.id) === vendedorId)?.nome ?? eu.nome}</b> ·{" "}
                {data(dataVenda)}
              </p>
            )}
            <Botao tom="neutro" disabled={!!motivoComprador} onClick={() => irPara("pagamento")}>
              {rapido ? (
                <>
                  <span className="sm:hidden">Outra forma</span>
                  <span className="hidden sm:inline">Outra forma de pagamento</span>
                </>
              ) : (
                "Continuar"
              )}
            </Botao>
            {rapido && (
              <Botao
                tom="amarelo"
                disabled={!!motivoComprador}
                ocupado={acao.ocupado}
                onClick={confirmar}
              >
                Confirmar à vista
              </Botao>
            )}
          </Rodape>
        </>
      )}

      {etapa === "pagamento" && (
        <>
          <Cartao className="pad-cartao">
            <TituloBloco>Valor fechado</TituloBloco>
            <div className="grid gap-4 sm:grid-cols-3">
              <CampoValor
                rotulo="Valor da venda"
                valor={valor}
                aoMudar={mudarValor}
                required
                dica={
                  anunciado === null
                    ? "Sem preço anunciado."
                    : desconto === 0
                      ? "Pelo preço anunciado."
                      : desconto < 0
                        ? `Desconto de ${moeda(-desconto / 100)} (${percentual(((-desconto / anunciado) * 100).toFixed(1))}) sobre ${moeda(anunciado / 100)}.`
                        : `Acréscimo de ${moeda(desconto / 100)} sobre ${moeda(anunciado / 100)}.`
                }
              />
              {escolheVendedor ? (
                <Selecao
                  rotulo="Vendedor"
                  valor={vendedorId}
                  aoMudar={setVendedorId}
                  opcoes={(vendedores ?? [{ id: eu.id, nome: eu.nome }]).map((x) => ({ valor: String(x.id), rotulo: x.nome }))}
                />
              ) : (
                <Campo rotulo="Vendedor" value={eu.nome} disabled />
              )}
              <Campo
                rotulo="Data da venda"
                type="date"
                required
                max={hojeIso()}
                value={dataVenda}
                onChange={(e) => setDataVenda(e.target.value)}
              />
            </div>
            {defineComissao && vendedores && (
              <div className="divisor mt-5 pt-5">
                <CamposComissao estado={estadoComissao} aoMudar={setComissao} className="grid gap-4 sm:grid-cols-3" />
                <p className="mt-2 pl-1 text-xs text-suave">
                  {comissao === null
                    ? vendedorEscolhido?.comissao_regra
                      ? `Pela regra de ${vendedorEscolhido.nome.split(" ")[0]} (Equipe). Mude aqui se nesta venda for diferente.`
                      : "Este vendedor não tem regra de comissão em Equipe. Defina aqui, se tiver."
                    : (erroComissao(comissao) ?? "Vale só para esta venda: a regra do vendedor não muda.")}
                </p>
              </div>
            )}
          </Cartao>

          <TituloBloco className="mb-4 mt-10">Como vai pagar</TituloBloco>
          <div className="space-y-4">
            {partes.map((p) => (
              <EditorParte
                key={p.chave}
                parte={p}
                mudar={(m) => mudarParte(p.chave, m)}
                aoRemover={partes.length > 1 ? () => setPartes((ps) => ps.filter((x) => x.chave !== p.chave)) : undefined}
                taxaMes={taxaMes}
                dataVenda={dataVenda}
                precisaCpf={precisaCpf}
                cpf={dados.cpf_cnpj}
                aoMudarCpf={(cpf) => mudarDados("cpf_cnpj", cpf)}
              />
            ))}
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            {tiposDisponiveis.map((t) =>
              t === "troca" && !pode("vendas.troca") ? (
                <Botao key={t} tom="neutro" pequeno disabled title="Troca: só gerente ou dono">
                  + Troca (gerente ou dono)
                </Botao>
              ) : (
                <Botao key={t} tom="neutro" pequeno onClick={() => adicionar(t)}>
                  + {TIPO_PAGAMENTO[t]}
                </Botao>
              ),
            )}
          </div>
          <Campo
            rotulo="Observações da venda (opcional)"
            className="mt-8"
            value={observacoes}
            onChange={(e) => setObservacoes(e.target.value)}
          />
          <Rodape erro={erro} motivo={podeResumo || diferenca !== 0 ? null : motivoPagamento}>
            <Saldo diferenca={diferenca} aoCompletar={partes.length ? ajustarUltima : undefined} />
            <Botao tom="neutro" onClick={() => irPara("comprador")}>
              Voltar
            </Botao>
            <Botao disabled={!podeResumo} ocupado={acao.ocupado} onClick={irParaResumo}>
              Ver resumo
            </Botao>
          </Rodape>
        </>
      )}

      {etapa === "resumo" && previa && (
        <>
          <Resumo previa={previa} cliente={cliente} dados={dados} cpf={cpfAtual} />
          <Rodape erro={erro}>
            <Botao tom="neutro" onClick={() => irPara("pagamento")}>
              Voltar e corrigir
            </Botao>
            <Botao tom="amarelo" ocupado={acao.ocupado} onClick={confirmar}>
              Confirmar venda<span className="hidden sm:inline"> · {moeda(previa.valor)}</span>
            </Botao>
          </Rodape>
        </>
      )}
      <p className="mt-6 text-center text-sm text-suave">
        <button
          type="button"
          className="inline-flex min-h-11 items-center rounded-full px-4 underline underline-offset-4 hover:text-tinta"
          onClick={() => router.push(`/estoque/${v.id}`)}
        >
          Desistir e voltar ao veículo
        </button>
      </p>
    </>
  );
}

function Resumo({ previa, cliente, dados, cpf }: { previa: Previa; cliente: Cliente | null; dados: DadosCliente; cpf: string }) {
  const endereco =
    cliente?.endereco_completo ||
    cliente?.endereco ||
    [dados.logradouro, dados.numero, dados.complemento, dados.bairro, [dados.cidade, dados.uf].filter(Boolean).join("/")]
      .filter(Boolean)
      .join(", ");
  const fone = cliente?.telefone || dados.telefone.replace(/\D/g, "");
  const desconto = previa.preco_anunciado ? Number(previa.valor) - Number(previa.preco_anunciado) : 0;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2">
        <Cartao className="pad-cartao">
          <TituloBloco className="mb-3">Comprador</TituloBloco>
          <dl className="lista-pontilhada text-sm">
            <Linha rotulo="Nome">{previa.comprador}</Linha>
            <Linha rotulo="CPF/CNPJ">{cpf || <Etiqueta cor="amarelo">não informado</Etiqueta>}</Linha>
            <Linha rotulo="WhatsApp">{fone.length >= 10 ? telefone(fone.replace(/^55(?=\d{10,11}$)/, "")) : fone || "—"}</Linha>
            <Linha rotulo="Endereço">{endereco || <Etiqueta cor="amarelo">não informado</Etiqueta>}</Linha>
          </dl>
        </Cartao>
        <Cartao className="pad-cartao">
          <TituloBloco className="mb-3">Venda</TituloBloco>
          <dl className="lista-pontilhada text-sm">
            <Linha rotulo="Veículo">{previa.veiculo}</Linha>
            <Linha rotulo="Data">{data(previa.data_venda)}</Linha>
            <Linha rotulo="Vendedor">{previa.vendedor}</Linha>
            {previa.preco_anunciado && <Linha rotulo="Anunciado">{moeda(previa.preco_anunciado)}</Linha>}
            <Linha rotulo="Valor fechado" forte>
              {moeda(previa.valor)}
            </Linha>
            {desconto !== 0 && (
              <Linha rotulo={desconto < 0 ? "Desconto" : "Acréscimo"}>{moeda(Math.abs(desconto))}</Linha>
            )}
          </dl>
        </Cartao>
      </div>

      <Cartao className="pad-cartao">
        <TituloBloco className="mb-3">Pagamento</TituloBloco>
        <ul className="lista-pontilhada text-sm">
          {previa.pagamentos.map((p, i) => (
            <li key={i} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-2.5">
              <span className="min-w-0 break-words">{p.descricao}</span>
              {p.total_parcelado && (
                <span className="num text-xs text-suave">
                  total do carnê {moeda(p.total_parcelado)}
                  {p.taxa_mes && Number(p.taxa_mes) > 0 ? ` · ${percentual(p.taxa_mes)} ao mês` : " · sem juros"}
                </span>
              )}
            </li>
          ))}
        </ul>
      </Cartao>

      {(previa.lucro !== null || previa.comissao !== null) && (
        <Cartao className="pad-cartao">
          <TituloBloco className="mb-3">Números</TituloBloco>
          <dl className="lista-pontilhada text-sm">
            {previa.lucro !== null && (
              <Linha rotulo="Lucro (venda − compra − custos)">
                <span className={Number(previa.lucro) < 0 ? "text-vermelho" : "text-verde"}>{moeda(previa.lucro)}</span>
              </Linha>
            )}
            {previa.imposto !== null && Number(previa.imposto) > 0 && (
              <>
                <Linha rotulo="Imposto estimado">{moeda(previa.imposto)}</Linha>
                <Linha rotulo="Lucro líquido">{moeda(previa.lucro_liquido)}</Linha>
              </>
            )}
            {previa.comissao !== null && <Linha rotulo={`Comissão prevista (${previa.vendedor})`}>{moeda(previa.comissao)}</Linha>}
          </dl>
          {previa.pagamentos.some((p) => p.tipo === "troca") && (
            <p className="mt-3 text-xs text-suave">A troca é forma de receber: não muda o lucro nem a comissão desta venda.</p>
          )}
        </Cartao>
      )}

      <Cartao className="pad-cartao border-azul/30 bg-azul/5">
        <TituloBloco className="mb-3">Ao confirmar</TituloBloco>
        <ul className="list-disc space-y-1.5 pl-5 text-sm marker:text-azul">
          {previa.acontece.map((a) => (
            <li key={a}>{a}</li>
          ))}
        </ul>
      </Cartao>
      {previa.avisos.length > 0 && (
        <ul className="space-y-2">
          {previa.avisos.map((a) => (
            <li key={a} className="rounded-bloco bg-amarelo/30 px-5 py-3.5 text-sm">
              {a}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function VendaRegistrada({ venda }: { venda: Venda }) {
  const pode = usePode();
  // o vendedor registra e não acompanha: depois desta confirmação, a venda fica com a gerência
  const acompanha = pode("vendas.ver_todas") || pode("vendas.acompanhar");
  const trocas = (venda.pagamentos ?? []).filter((p) => p.tipo === "troca" && p.veiculo_troca_id);
  return (
    <div className="space-y-4">
      <Titulo sobre={`Venda nº ${venda.id}`}>Venda registrada</Titulo>
      <Cartao className="pad-cartao border-verde/30 bg-verde/5">
        <p className="text-base leading-relaxed">
          <b className="font-semibold">{venda.veiculo.descricao}</b> para <b className="font-semibold">{venda.cliente.nome}</b>{" "}
          por <b className="num font-semibold">{moeda(venda.valor)}</b> em {data(venda.data_venda)}.
        </p>
        {venda.pagamentos && venda.pagamentos.length > 0 && (
          <div className="divisor mt-4 pt-4">
            <PartesDaVenda pagamentos={venda.pagamentos} />
          </div>
        )}
        {venda.comissao && (
          <p className="mt-3 text-sm">
            Comissão de {venda.vendedor.nome}: <b className="num font-semibold">{moeda(venda.comissao.valor)}</b> (pendente)
          </p>
        )}
      </Cartao>

      {venda.cobranca && (
        <Aviso tom={venda.cobranca.status === "criada" ? "info" : "erro"}>
          {venda.cobranca.status === "criada"
            ? `Carnê criado no Asaas: ${venda.cobranca.parcelas} parcelas`
            : `Carnê: ${STATUS_COBRANCA[venda.cobranca.status]}`}
          {venda.cobranca.ultimo_erro && ` — ${venda.cobranca.ultimo_erro}`}.
          {acompanha && " Acompanhe em Parcelas, na página do veículo."}
        </Aviso>
      )}
      {trocas.map((p) => (
        <Aviso key={p.id} tom="info">
          O veículo da troca entrou no estoque, na etapa Compra:{" "}
          <Link href={`/estoque/${p.veiculo_troca_id}`} className="font-semibold underline underline-offset-4">
            {p.troca?.marca} {p.troca?.modelo}
          </Link>
          .
        </Aviso>
      ))}

      {acompanha ? (
        <Cartao className="pad-cartao">
          <TituloBloco className="mb-2">Documentos para imprimir</TituloBloco>
          <p className="mb-4 text-sm text-suave">Contrato, recibo, termo de garantia e termo de responsabilidade, prontos para imprimir, salvar em PDF ou baixar em Word.</p>
          <DocumentosDaVenda vendaId={venda.id} pagamentos={venda.pagamentos} temGarantia={venda.tem_garantia} />
        </Cartao>
      ) : (
        <Aviso tom="info">
          A partir daqui, o acompanhamento da venda e os documentos (contrato, recibo e termos) ficam com a gerência.
        </Aviso>
      )}

      <div className="flex flex-col gap-2 pt-2 sm:flex-row">
        {acompanha ? (
          <>
            <Link href={`/estoque/${venda.veiculo.id}`} className={classeBotao("primario")}>
              Ver o veículo vendido
            </Link>
            <Link href="/vendas" className={classeBotao("secundario")}>
              Ir para Vendas
            </Link>
          </>
        ) : (
          <Link href="/estoque" className={classeBotao("primario")}>
            Voltar ao estoque
          </Link>
        )}
      </div>
    </div>
  );
}

/**
 * Sem veículo escolhido (menu "Registrar venda" do vendedor, ou link direto): lista o que está
 * à venda, com busca. Sem valor de compra o veículo aparece, mas não abre a venda (a API recusa).
 */
function EscolherVeiculo() {
  const [texto, setTexto] = useState("");
  const [busca, setBusca] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setBusca(texto.trim()), 300);
    return () => clearTimeout(t);
  }, [texto]);
  const params = new URLSearchParams({ situacao: "a_venda" });
  if (busca) params.set("busca", busca);
  const { data: veiculos, error } = useSWR<Veiculo[]>(`/veiculos?${params}`, buscar, { keepPreviousData: true });

  return (
    <>
      <Titulo sobre="Venda nova">Qual veículo?</Titulo>
      <input
        type="search"
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
        placeholder="Buscar por modelo, marca, placa, cor…"
        aria-label="Buscar veículo à venda"
        className={`${CLASSE_CAMPO} mb-4`}
      />
      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!veiculos && !error && <Carregando />}
      {veiculos && veiculos.length === 0 && (
        <Vazio>{busca ? "Nenhum veículo à venda com essa busca." : "Nenhum veículo à venda agora."}</Vazio>
      )}
      {veiculos && veiculos.length > 0 && (
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {veiculos.map((v) => {
            const imagem = v.foto_capa ?? v.ilustracao_url;
            const conteudo = (
              <>
                {imagem ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={imagem}
                    alt=""
                    loading="lazy"
                    className={`size-16 shrink-0 rounded-bloco ${v.foto_capa ? "object-cover" : "bg-gelo object-contain p-1"}`}
                  />
                ) : (
                  <div className="grid size-16 shrink-0 place-items-center rounded-bloco bg-gelo text-xs text-suave">
                    Sem foto
                  </div>
                )}
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold leading-snug">
                    {v.marca} {v.modelo} {v.ano_modelo ?? ""}
                  </p>
                  <p className="truncate text-sm text-suave">
                    {placa(v.placa)}
                    {v.cor ? ` · ${v.cor}` : ""}
                  </p>
                  {v.falta_valor_compra ? (
                    <p className="text-sm text-laranja">Falta valor de compra</p>
                  ) : (
                    <p className="num text-sm text-azul">{v.preco_venda ? moeda(v.preco_venda) : "Sem preço anunciado"}</p>
                  )}
                </div>
              </>
            );
            return (
              <li key={v.id}>
                {v.falta_valor_compra ? (
                  <div
                    className="flex items-center gap-3 rounded-cartao border-[1.5px] border-tinta/10 bg-white p-3 opacity-70"
                    title="Peça a quem cadastra para informar o valor de compra"
                  >
                    {conteudo}
                  </div>
                ) : (
                  <Link
                    href={`/vendas/nova?veiculo=${v.id}`}
                    className="flex items-center gap-3 rounded-cartao border-[1.5px] border-tinta/10 bg-white p-3 transition hover:border-azul focus-visible:border-azul"
                  >
                    {conteudo}
                    <span aria-hidden className="text-xl text-suave">
                      ›
                    </span>
                  </Link>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}

export function NovaVenda({ veiculoId }: { veiculoId: number | null }) {
  if (!veiculoId) return <EscolherVeiculo />;
  return <Conteudo veiculoId={veiculoId} />;
}

export { DadosDoCliente };
