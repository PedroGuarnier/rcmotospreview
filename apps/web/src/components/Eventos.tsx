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
  "baseado_em_id", "criado_por_id",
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
  if (e.entidade === "foto") return e.acao === "excluiu" ? "removeu uma foto" : "adicionou uma foto";
  const alvo = [ENTIDADE[e.entidade] ?? e.entidade, e.resumo].filter(Boolean).join(" ");
  return `${e.acao} ${alvo}`;
}

function detalhes(e: Evento): string[] {
  if (!e.alteracoes) return [];
  return Object.entries(e.alteracoes)
    .filter(([campo]) => !OCULTOS.has(campo))
    .map(([campo, valor]) => {
      const nome = CAMPO[campo] ?? campo;
      if (e.acao === "alterou" && valor && typeof valor === "object") {
        const { de, para } = valor as { de: unknown; para: unknown };
        return `${nome}: ${valorLegivel(campo, de)} → ${valorLegivel(campo, para)}`;
      }
      return `${nome}: ${valorLegivel(campo, valor)}`;
    });
}

/** Linha do tempo do audit log: quem, quando, o quê. */
export function ListaEventos({ eventos }: { eventos: Evento[] }) {
  return (
    <ol className="lista-pontilhada">
      {eventos.map((e) => {
        const linhas = detalhes(e);
        return (
          <li key={e.id} className="py-3.5 text-sm">
            <p>
              <span className="font-semibold">{e.usuario_nome ?? "Sistema"}</span> {frase(e)}
            </p>
            {linhas.length > 0 && (
              <p className="mt-1 break-words text-[13px] leading-relaxed text-suave">{linhas.join(" · ")}</p>
            )}
            <time className="num mt-1 block text-xs text-suave">{dataHora(e.criado_em)}</time>
          </li>
        );
      })}
    </ol>
  );
}
