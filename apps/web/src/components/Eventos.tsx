import { PERFIL, SITUACAO, data, dataHora, moeda } from "@/lib/formato";
import type { Evento, Perfil, Situacao } from "@/lib/tipos";

const ENTIDADE: Record<string, string> = {
  veiculo: "veículo",
  custo: "custo",
  foto: "foto",
  cliente: "cliente",
  venda: "venda",
  comissao: "comissão",
  aporte: "aporte",
  laudo: "laudo de procedência",
  configuracao: "configuração",
  usuario: "usuário",
  sessao: "",
  // --- Segurança: o resumo já diz o que foi ("Ativou a verificação em duas etapas")
  seguranca: "",
  configuracao_seguranca: "configuração",
  // linha do veículo: o resumo já diz o que é ("débito: IPVA 2026", "pós-venda da venda nº 3")
  debito: "",
  pos_venda: "",
  etapa_transferencia: "",
  configuracao_linha: "configuração",
  // o resumo já diz o que é ("modelo de documento (contrato): Advogado — dez/2026",
  // "devolução da venda nº 3")
  modelo_documento: "",
  devolucao_venda: "",
  // "criou via impressa: contrato da venda nº 3 · modelo: Advogado — dez/2026"
  documento_emitido: "via impressa:",
  // Minha área (histórico pessoal): o resumo já diz o que é ("despesa: Escola (12/2026)")
  pessoal_lancamento: "",
  pessoal_recorrente: "",
  pessoal_veiculo: "",
  pessoal_categoria: "",
};

const CAMPO: Record<string, string> = {
  tipo: "tipo",
  marca: "marca",
  modelo: "modelo",
  ano_fabricacao: "ano de fabricação",
  ano_modelo: "ano do modelo",
  cor: "cor",
  km: "km",
  placa: "placa",
  chassi: "chassi",
  renavam: "RENAVAM",
  valor_compra: "valor de compra",
  data_compra: "data da compra",
  preco_venda: "preço de venda",
  situacao: "situação",
  observacoes: "observações",
  descricao: "descrição",
  valor: "valor",
  data: "data",
  nome: "nome",
  email: "e-mail",
  telefone: "telefone",
  cpf_cnpj: "CPF/CNPJ",
  endereco: "endereço",
  perfil: "perfil",
  ativo: "ativo",
  acesso_aportes: "acesso aos aportes",
  acesso_area_pessoal: "Minha área liberada",
  // Minha área
  competencia: "mês",
  vencimento: "vencimento",
  data_pagamento: "pago/recebido em",
  item_veiculo: "item do veículo",
  inicio: "começa em",
  fim: "termina em",
  comprovante_nome: "comprovante",
  dia: "dia do mês",
  observacao: "observação",
  comissao_regra: "regra de comissão",
  comissao_valor: "valor da regra de comissão",
  senha: "senha",
  status: "status",
  lucro: "lucro",
  imposto: "imposto estimado",
  imposto_aliquota: "alíquota do imposto (%)",
  imposto_margem_aliquota: "alíquota do imposto sobre a margem (%)",
  total_custos: "total de custos",
  forma: "forma de pagamento",
  data_venda: "data da venda",
  entrada: "entrada",
  numero_parcelas: "nº de parcelas",
  valor_parcela: "valor da parcela",
  primeiro_vencimento: "1º vencimento",
  banco: "banco",
  motivo_cancelamento: "motivo do cancelamento",
  paga_em: "paga em",
  ordem: "ordem",
  semaforo: "sinal",
  ilustrativo: "ilustrativo",
  prazo: "prazo",
  pago_em: "pago em",
  custo_automatico: "custo lançado junto",
  renave_entrada_em: "entrada no RENAVE",
  renave_entrada_protocolo: "protocolo da entrada no RENAVE",
  renave_saida_em: "saída no RENAVE",
  renave_saida_protocolo: "protocolo da saída no RENAVE",
  transferido_em: "transferido em",
  transferencia_obs: "observação da transferência",
  gravame_situacao: "gravame",
  gravame_plataforma: "gravame registrado na",
  gravame_credor: "credor do gravame",
  gravame_contrato: "contrato do gravame",
  gravame_registrado_em: "gravame registrado em",
  gravame_baixado_em: "baixa do gravame em",
  gravame_obs: "observação do gravame",
  gravame_baixa_avisada_em: "aviso de baixa do gravame",
  // eventos antigos (antes da biblioteca de modelos)
  notificacao_modelo: "modelo da notificação",
  // biblioteca de modelos de documentos
  padrao: "modelo em uso (padrão)",
  arquivado: "arquivado",
  origem: "origem",
  arquivo_nome: "arquivo importado",
  foi_padrao_em: "passou a ser o padrão em",
  // entrega (termo de responsabilidade) e devolução (termo de devolução)
  entregue_em: "entrega",
  km_entrega: "km na entrega",
  data_devolucao: "data da devolução",
  km_devolucao: "km na devolução",
  valor_devolvido: "valor devolvido",
  forma_devolucao: "forma da devolução",
  valor_retido: "valor retido",
  motivo_retencao: "motivo da retenção",
  hora_devolucao: "hora da devolução",
  financiamento_situacao: "como fica o financiamento",
  // via impressa de um documento da venda
  modelo_nome: "modelo",
  transferencia_etapas_criadas: "lembretes padrão criados",
  dias: "dia",
  texto: "texto",
  ativa: "ativa",
  // --- Segurança
  dois_fatores_perfis: "duas etapas exigidas para",
};

const DINHEIRO = new Set([
  "valor", "valor_compra", "preco_venda", "lucro", "imposto", "total_custos", "entrada", "valor_parcela",
  "valor_devolvido", "valor_retido",
]);
const OCULTOS = new Set([
  "veiculo_id", "cliente_id", "vendedor_id", "venda_id", "registrada_por_id", "registrado_por_id",
  "cancelada_por_id", "cancelada_em", "consultado_por_id", "custo_id", "provedor", "arquivo", "miniatura", "regra", "regra_valor", "ordem",
  "baseado_em_id", "criado_por_id", "texto_alterado_em", "modelo_id", "emitido_por_id", "emitido_em",
  "categoria_id", "recorrente_id", "comprovante_tipo",
]);

const VALOR: Record<string, string> = {
  moto: "moto",
  carro: "carro",
  manutencao: "manutenção",
  documentacao: "documentação",
  debito: "débito pago",
  outro: "outro",
  a_vista: "à vista",
  financiado_banco: "financiado (banco)",
  parcelado_loja: "parcelado na loja",
  ativa: "ativa",
  cancelada: "cancelada",
  pendente: "pendente",
  paga: "paga",
  percentual_lucro: "% do lucro",
  percentual_venda: "% da venda",
  valor_fixo: "valor fixo",
  ipva: "IPVA",
  licenciamento: "licenciamento",
  multa: "multa",
  aberto: "em aberto",
  pago: "pago",
  sem_gravame: "sem gravame",
  registrado: "registrado",
  baixa_pendente: "baixa pendente",
  baixado: "baixado",
  // tipos e origem dos modelos de documentos
  contrato: "contrato",
  recibo: "recibo",
  garantia: "termo de garantia",
  responsabilidade: "termo de responsabilidade",
  devolucao: "termo de devolução",
  notificacao: "notificação extrajudicial",
  escrito: "escrito no sistema",
  word: "Word (.docx)",
  // forma da devolução
  pix: "Pix",
  dinheiro: "dinheiro",
  transferencia: "transferência",
  estorno_cartao: "estorno no cartão",
  // Minha área
  despesa: "despesa",
  receita: "receita",
  seguro: "seguro",
  revisao: "revisão",
  financiamento: "financiamento",
  combustivel: "combustível",
};

/** Texto longo (o texto inteiro de um modelo de documento) fica curto na linha do tempo. */
const LIMITE_TEXTO = 140;

function valorLegivel(campo: string, valor: unknown): string {
  if (valor === null || valor === undefined || valor === "") return "vazio";
  if (typeof valor === "boolean") return valor ? "sim" : "não";
  if (Array.isArray(valor))
    return valor.length
      ? valor.map((v) => VALOR[String(v)] ?? PERFIL[v as Perfil] ?? String(v)).join(", ")
      : "ninguém";
  if (DINHEIRO.has(campo)) return moeda(String(valor));
  if (campo === "situacao") return SITUACAO[valor as Situacao] ?? String(valor);
  if (campo === "origem" && valor === "texto") return "arquivo de texto (.txt)";
  if (typeof valor === "string" && /^\d{4}-\d{2}-\d{2}T/.test(valor)) return dataHora(valor);
  if (typeof valor === "string" && /^\d{4}-\d{2}-\d{2}$/.test(valor)) return data(valor);
  const texto = VALOR[String(valor)] ?? String(valor);
  return texto.length > LIMITE_TEXTO ? `${texto.slice(0, LIMITE_TEXTO).trimEnd()}… (${texto.length} caracteres)` : texto;
}

function frase(e: Evento): string {
  if (e.entidade === "sessao" || e.entidade === "seguranca") return e.resumo ?? e.acao;
  // consultas de quem é rastreado (o vendedor): fichas abertas e o que escreveu ao assistente
  if (e.entidade === "consulta" && e.resumo) return e.resumo.charAt(0).toLowerCase() + e.resumo.slice(1);
  if (e.entidade === "foto") return e.acao === "excluiu" ? "removeu uma foto" : "adicionou uma foto";
  const alvo = [ENTIDADE[e.entidade] ?? e.entidade, e.resumo].filter(Boolean).join(" ");
  return `${e.acao} ${alvo}`;
}

/** Texto longo no histórico (o texto inteiro de um modelo de documento): mostrado à parte, com o
 * que mudou linha a linha e o texto completo daquela versão. */
interface TextoLongo {
  nome: string;
  de: string | null;
  para: string | null;
}

function longo(valor: unknown): valor is string {
  return typeof valor === "string" && (valor.length > LIMITE_TEXTO || valor.includes("\n"));
}

function detalhes(e: Evento): { linhas: string[]; textos: TextoLongo[] } {
  const linhas: string[] = [];
  const textos: TextoLongo[] = [];
  if (!e.alteracoes) return { linhas, textos };
  for (const [campo, valor] of Object.entries(e.alteracoes)) {
    if (OCULTOS.has(campo)) continue;
    const nome = CAMPO[campo] ?? campo;
    if (e.acao === "alterou" && valor && typeof valor === "object" && !Array.isArray(valor)) {
      const { de, para } = valor as { de: unknown; para: unknown };
      if (longo(de) || longo(para)) {
        textos.push({ nome, de: typeof de === "string" ? de : null, para: typeof para === "string" ? para : null });
        continue;
      }
      linhas.push(`${nome}: ${valorLegivel(campo, de)} → ${valorLegivel(campo, para)}`);
      continue;
    }
    if (longo(valor)) {
      textos.push({ nome, de: null, para: e.acao === "excluiu" ? null : valor });
      if (e.acao === "excluiu") textos[textos.length - 1].de = valor;
      continue;
    }
    linhas.push(`${nome}: ${valorLegivel(campo, valor)}`);
  }
  return { linhas, textos };
}

type Mudanca = { tipo: "igual" | "saiu" | "entrou"; linha: string };

/** Diferença linha a linha (maior subsequência comum). Texto grande demais: só "saiu tudo /
 * entrou tudo" das linhas diferentes no começo e no fim. */
function diferencaPorLinha(de: string, para: string): Mudanca[] {
  const a = de.split("\n");
  const b = para.split("\n");
  let inicio = 0;
  while (inicio < a.length && inicio < b.length && a[inicio] === b[inicio]) inicio++;
  let fimA = a.length;
  let fimB = b.length;
  while (fimA > inicio && fimB > inicio && a[fimA - 1] === b[fimB - 1]) {
    fimA--;
    fimB--;
  }
  const meioA = a.slice(inicio, fimA);
  const meioB = b.slice(inicio, fimB);
  const meio: Mudanca[] = [];
  if (meioA.length * meioB.length > 400_000) {
    meio.push(...meioA.map((linha) => ({ tipo: "saiu" as const, linha })));
    meio.push(...meioB.map((linha) => ({ tipo: "entrou" as const, linha })));
  } else {
    const n = meioA.length;
    const m = meioB.length;
    const t = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
    for (let i = n - 1; i >= 0; i--)
      for (let j = m - 1; j >= 0; j--)
        t[i][j] = meioA[i] === meioB[j] ? t[i + 1][j + 1] + 1 : Math.max(t[i + 1][j], t[i][j + 1]);
    let i = 0;
    let j = 0;
    while (i < n || j < m) {
      if (i < n && j < m && meioA[i] === meioB[j]) {
        meio.push({ tipo: "igual", linha: meioA[i] });
        i++;
        j++;
      } else if (i < n && (j === m || t[i + 1][j] >= t[i][j + 1])) {
        meio.push({ tipo: "saiu", linha: meioA[i++] });
      } else {
        meio.push({ tipo: "entrou", linha: meioB[j++] });
      }
    }
  }
  return [
    ...a.slice(Math.max(0, inicio - 1), inicio).map((linha) => ({ tipo: "igual" as const, linha })),
    ...meio,
    ...a.slice(fimA, fimA + 1).map((linha) => ({ tipo: "igual" as const, linha })),
  ];
}

function TextoCompleto({ rotulo, texto }: { rotulo: string; texto: string }) {
  return (
    <details className="group mt-1">
      <summary className="inline-flex min-h-11 cursor-pointer items-center text-xs font-semibold text-azul lg:min-h-0">
        {rotulo}
      </summary>
      <div className="mt-1 rounded-bloco bg-gelo p-3">
        <button
          type="button"
          className="mb-2 min-h-11 text-xs font-semibold text-azul underline underline-offset-4 lg:min-h-0"
          onClick={() => void navigator.clipboard?.writeText(texto)}
        >
          Copiar o texto
        </button>
        <pre className="max-h-96 overflow-y-auto whitespace-pre-wrap break-words font-sans text-[13px] leading-relaxed text-tinta">
          {texto}
        </pre>
      </div>
    </details>
  );
}

function MudancaDeTexto({ t }: { t: TextoLongo }) {
  if (t.de !== null && t.para !== null) {
    const mudancas = diferencaPorLinha(t.de, t.para);
    // linha trocada = uma que saiu e outra que entrou: conta uma vez só
    const conta = (tipo: Mudanca["tipo"]) => mudancas.filter((x) => x.tipo === tipo && x.linha.trim()).length;
    const mudou = Math.max(conta("saiu"), conta("entrou"));
    return (
      <div className="mt-1.5 text-[13px]">
        <p className="text-suave">
          {t.nome}: {mudou === 1 ? "1 linha mudou" : `${mudou} linhas mudaram`}
        </p>
        <ul className="mt-1 space-y-0.5 rounded-bloco bg-gelo p-3 font-sans">
          {mudancas.map((x, i) => (
            <li
              key={i}
              className={`whitespace-pre-wrap break-words ${
                x.tipo === "saiu"
                  ? "bg-vermelho/10 text-vermelho line-through decoration-vermelho/50"
                  : x.tipo === "entrou"
                    ? "bg-verde/10 text-verde"
                    : "text-suave"
              }`}
            >
              <span aria-hidden className="mr-1.5 inline-block w-3 font-bold">
                {x.tipo === "saiu" ? "−" : x.tipo === "entrou" ? "+" : " "}
              </span>
              <span className="sr-only">{x.tipo === "saiu" ? "saiu: " : x.tipo === "entrou" ? "entrou: " : ""}</span>
              {x.linha || " "}
            </li>
          ))}
        </ul>
        <TextoCompleto rotulo="Ver o texto completo de antes" texto={t.de} />
        <TextoCompleto rotulo="Ver o texto completo de depois" texto={t.para} />
      </div>
    );
  }
  const texto = t.para ?? t.de ?? "";
  return (
    <div className="mt-1.5 text-[13px]">
      <p className="text-suave">
        {t.nome}: {texto.length.toLocaleString("pt-BR")} caracteres
      </p>
      <TextoCompleto rotulo="Ver o texto completo" texto={texto} />
    </div>
  );
}

/** Linha do tempo do audit log: quem, quando, o quê. */
export function ListaEventos({ eventos }: { eventos: Evento[] }) {
  return (
    <ol className="lista-pontilhada">
      {eventos.map((e) => {
        const { linhas, textos } = detalhes(e);
        return (
          <li key={e.id} className="py-3.5 text-sm">
            <p>
              <span className="font-semibold">{e.usuario_nome ?? "Sistema"}</span> {frase(e)}
            </p>
            {linhas.length > 0 && (
              <p className="mt-1 break-words text-[13px] leading-relaxed text-suave">{linhas.join(" · ")}</p>
            )}
            {textos.map((t) => (
              <MudancaDeTexto key={t.nome} t={t} />
            ))}
            <time className="num mt-1 block text-xs text-suave">{dataHora(e.criado_em)}</time>
          </li>
        );
      })}
    </ol>
  );
}
