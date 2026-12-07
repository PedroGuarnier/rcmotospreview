/** Estado da tela de venda e o corpo que vai para a API (POST /vendas e /vendas/previa). */
import { centavos, paraApi, parcelaPrice } from "@/lib/venda";
import type { Cliente, ComissaoDefinir, MeioPagamento, TipoPagamento, TipoVeiculo, ValorFipe } from "@/lib/tipos";

export interface DadosCliente {
  nome: string;
  telefone: string;
  cpf_cnpj: string;
  email: string;
  cep: string;
  logradouro: string;
  numero: string;
  complemento: string;
  bairro: string;
  cidade: string;
  uf: string;
}

export const CLIENTE_VAZIO: DadosCliente = {
  nome: "",
  telefone: "",
  cpf_cnpj: "",
  email: "",
  cep: "",
  logradouro: "",
  numero: "",
  complemento: "",
  bairro: "",
  cidade: "",
  uf: "",
};

export interface VeiculoTroca {
  tipo: TipoVeiculo;
  marca: string;
  modelo: string;
  ano_fabricacao: string;
  ano_modelo: string;
  cor: string;
  km: string;
  placa: string;
  chassi: string;
  renavam: string;
  /** avaliação pela tabela FIPE (opcional): vai para o veículo que entra no estoque */
  fipe: ValorFipe | null;
}

export interface Parte {
  chave: number;
  tipo: TipoPagamento;
  /** quanto a parte cobre do valor da venda (no parcelado: o principal) */
  valor: string;
  // entrada
  meio: MeioPagamento | "";
  recebidoEm: string;
  // troca
  troca: VeiculoTroca;
  observacao: string;
  // financiamento
  banco: string;
  contrato: string;
  parcelasBanco: string;
  valorParcelaBanco: string;
  // parcelado na loja
  parcelas: string;
  /** vazio = calculada (Tabela Price) */
  valorParcela: string;
  vencimento: string;
}

let proxima = 1;

export function novaParte(tipo: TipoPagamento, valor: string, meio: MeioPagamento | "" = ""): Parte {
  return {
    chave: proxima++,
    tipo,
    valor,
    meio,
    recebidoEm: "",
    troca: {
      tipo: "moto",
      marca: "",
      modelo: "",
      ano_fabricacao: "",
      ano_modelo: "",
      cor: "",
      km: "",
      placa: "",
      chassi: "",
      renavam: "",
      fipe: null,
    },
    observacao: "",
    banco: "",
    contrato: "",
    parcelasBanco: "",
    valorParcelaBanco: "",
    parcelas: "",
    valorParcela: "",
    vencimento: "",
  };
}

/** Soma das partes em centavos (parte com valor inválido conta 0). */
export function somaPartes(partes: Parte[]): number {
  return partes.reduce((soma, p) => soma + (centavos(p.valor) ?? 0), 0);
}

/** Parcela do parcelado em centavos: a digitada ou a calculada pela Tabela Price. */
export function parcelaDe(parte: Parte, taxaMes: number): { valor: number; calculada: number } {
  const n = Number(parte.parcelas) || 0;
  const calculada = parcelaPrice(centavos(parte.valor) ?? 0, taxaMes, n);
  const digitada = parte.valorParcela ? centavos(parte.valorParcela) : null;
  return { valor: digitada ?? calculada, calculada };
}

const texto = (v: string) => v.trim() || null;
const numeroOuNulo = (v: string) => (v.trim() ? Number(v) : null);

export function clienteParaApi(d: DadosCliente, comNome = true): Record<string, unknown> {
  const corpo: Record<string, unknown> = {
    telefone: texto(d.telefone),
    cpf_cnpj: texto(d.cpf_cnpj),
    email: texto(d.email),
    cep: texto(d.cep),
    logradouro: texto(d.logradouro),
    numero: texto(d.numero),
    complemento: texto(d.complemento),
    bairro: texto(d.bairro),
    cidade: texto(d.cidade),
    uf: texto(d.uf),
  };
  if (comNome) corpo.nome = d.nome.trim();
  return corpo;
}

export function parteParaApi(p: Parte): Record<string, unknown> {
  const valor = centavos(p.valor);
  const base: Record<string, unknown> = { tipo: p.tipo, valor: valor === null ? null : paraApi(valor) };
  if (p.tipo === "entrada") {
    return { ...base, meio: p.meio || null, recebido_em: p.recebidoEm || null };
  }
  if (p.tipo === "troca") {
    const t = p.troca;
    return {
      ...base,
      observacao: texto(p.observacao),
      troca: {
        tipo: t.tipo,
        marca: t.marca.trim(),
        modelo: t.modelo.trim(),
        ano_fabricacao: numeroOuNulo(t.ano_fabricacao),
        ano_modelo: numeroOuNulo(t.ano_modelo),
        cor: texto(t.cor),
        km: numeroOuNulo(t.km.replace(/\D/g, "")),
        placa: texto(t.placa),
        chassi: texto(t.chassi),
        renavam: texto(t.renavam),
        ...(t.fipe
          ? {
              fipe_codigo: t.fipe.codigo_fipe,
              fipe_valor: t.fipe.valor,
              fipe_referencia: t.fipe.mes_referencia,
              fipe_descricao: t.fipe.descricao,
              fipe_chave: t.fipe.chave,
            }
          : {}),
      },
    };
  }
  if (p.tipo === "financiamento") {
    const parcela = centavos(p.valorParcelaBanco);
    return {
      ...base,
      banco: texto(p.banco),
      contrato: texto(p.contrato),
      numero_parcelas: numeroOuNulo(p.parcelasBanco),
      valor_parcela: parcela === null ? null : paraApi(parcela),
    };
  }
  const parcela = p.valorParcela ? centavos(p.valorParcela) : null;
  return {
    ...base,
    numero_parcelas: numeroOuNulo(p.parcelas),
    // vazio: a API calcula (Tabela Price, com a taxa configurada)
    valor_parcela: parcela === null ? null : paraApi(parcela),
    primeiro_vencimento: p.vencimento || null,
  };
}

export function corpoDaVenda(args: {
  veiculoId: number;
  cliente: Cliente | null;
  dados: DadosCliente;
  valor: string;
  partes: Parte[];
  vendedorId: number;
  dataVenda: string;
  observacoes: string;
  /** só quem define comissão: undefined = regra do vendedor; null = sem comissão */
  comissao?: ComissaoDefinir | null;
}): Record<string, unknown> {
  const valor = centavos(args.valor);
  const corpo: Record<string, unknown> = {
    veiculo_id: args.veiculoId,
    valor: valor === null ? null : paraApi(valor),
    vendedor_id: args.vendedorId,
    data_venda: args.dataVenda,
    observacoes: texto(args.observacoes),
    pagamentos: args.partes.map(parteParaApi),
  };
  if (args.comissao !== undefined) corpo.comissao = args.comissao;
  if (args.cliente) {
    // Cliente já cadastrado: só completa o que faltava (a API não troca o que já tem)
    const completar = clienteParaApi(args.dados, false);
    const algum = Object.values(completar).some((v) => v !== null);
    corpo.cliente_id = args.cliente.id;
    if (algum) corpo.cliente_completar = completar;
  } else {
    corpo.cliente_novo = clienteParaApi(args.dados);
  }
  return corpo;
}
