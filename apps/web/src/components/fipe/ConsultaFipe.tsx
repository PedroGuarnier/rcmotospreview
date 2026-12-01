"use client";

/**
 * Consulta à tabela FIPE: tipo → marca → modelo → ano → valor do mês (com busca por texto em cada
 * lista). Reutilizável: cadastro/edição do veículo (FormVeiculo) e avaliação da troca na venda.
 *
 * Assinatura (para usar em outras telas):
 *
 *   import { ConsultaFipe, type ResultadoFipe } from "@/components/fipe/ConsultaFipe";
 *
 *   <ConsultaFipe
 *     tipo="moto"                       // tipo inicial (moto | carro)
 *     tipoFixo={false}                  // true: esconde a troca de tipo
 *     sugestao={{ marca: "Honda", modelo: "Biz 125", ano: 2021 }}  // pré-seleciona o que achar
 *     atual={{ chave, valor, referencia, descricao }}  // avaliação já guardada (ou null)
 *     comparar={[{ rotulo: "Preço de venda", valor: "14900.00" }]} // mostra a diferença
 *     aoEscolher={(r: ResultadoFipe | null) => ...}   // valor escolhido, ou null ao remover
 *   />
 *
 * `ResultadoFipe` = `ValorFipe` de `@/lib/tipos` (valor em texto "14729.00", `mes_referencia`
 * "dezembro de 2026", `codigo_fipe`, `chave` para refazer a consulta, `descricao`,
 * `desatualizado` quando a FIPE não respondeu e o valor veio do cache de outro mês).
 *
 * Nunca bloqueia: FIPE fora do ar ou limite de consultas viram um aviso e a tela segue.
 * Quem chama decide o que guardar (no veículo: fipe_codigo, fipe_valor, fipe_referencia,
 * fipe_descricao e fipe_chave). A consulta só começa quando o componente aparece na tela.
 */

import { useEffect, useId, useMemo, useRef, useState } from "react";
import useSWR from "swr";
import { Aviso, Botao, CLASSE_CAMPO, Rotulo } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { TIPO, moeda } from "@/lib/formato";
import { diferencaFipe } from "@/lib/relacionamento";
import type { ItemFipe, ListaFipe, TipoVeiculo, ValorFipe } from "@/lib/tipos";

export type ResultadoFipe = ValorFipe;

export interface AvaliacaoFipe {
  chave: string | null;
  valor: string | null;
  referencia: string | null;
  descricao: string | null;
}

/** minúsculas, sem acento, letras separadas dos números: "CG160" → ["cg", "160"] */
function palavras(texto: string): string[] {
  return texto
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/([a-z])(\d)|(\d)([a-z])/g, "$1$3 $2$4")
    .split(/[^a-z0-9]+/)
    .filter(Boolean);
}

function combina(item: ItemFipe, termos: string[]): boolean {
  const nome = palavras(item.nome);
  return termos.every((t) => nome.some((p) => p.startsWith(t)));
}

/** Lista com busca por texto (combobox): digita para filtrar, setas e Enter para escolher. */
export function ListaBusca({
  rotulo,
  itens,
  escolhido,
  aoEscolher,
  carregando,
  desabilitado,
  textoInicial = "",
  placeholder,
}: {
  rotulo: string;
  itens: ItemFipe[];
  escolhido: ItemFipe | null;
  aoEscolher: (item: ItemFipe | null) => void;
  carregando?: boolean;
  desabilitado?: boolean;
  /** já abre filtrando por este texto (ex.: o modelo escrito no cadastro) */
  textoInicial?: string;
  placeholder?: string;
}) {
  const id = useId();
  const [texto, setTexto] = useState(textoInicial);
  const [aberta, setAberta] = useState(false);
  const [marcado, setMarcado] = useState(0);
  const lista = useRef<HTMLUListElement>(null);

  const termos = palavras(texto);
  const filtrados = useMemo(
    () => (termos.length ? itens.filter((i) => combina(i, termos)) : itens).slice(0, 80),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- termos deriva de texto
    [itens, texto],
  );

  useEffect(() => {
    lista.current?.querySelector<HTMLElement>(`[data-indice="${marcado}"]`)?.scrollIntoView({ block: "nearest" });
  }, [marcado]);

  function escolher(item: ItemFipe) {
    aoEscolher(item);
    setTexto("");
    setAberta(false);
  }

  const mostrar = aberta && !desabilitado;
  return (
    <Rotulo rotulo={rotulo}>
      <div className="relative">
        <input
          role="combobox"
          aria-expanded={mostrar}
          aria-controls={`${id}-lista`}
          aria-autocomplete="list"
          aria-activedescendant={mostrar && filtrados[marcado] ? `${id}-${marcado}` : undefined}
          autoComplete="off"
          disabled={desabilitado}
          className={CLASSE_CAMPO}
          placeholder={carregando ? "Carregando…" : escolhido ? escolhido.nome : (placeholder ?? "Digite para buscar")}
          value={mostrar ? texto : (escolhido?.nome ?? texto)}
          onFocus={() => {
            setAberta(true);
            setMarcado(0);
          }}
          onBlur={() => setAberta(false)}
          onChange={(e) => {
            setTexto(e.target.value);
            setAberta(true);
            setMarcado(0);
            if (escolhido) aoEscolher(null);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setAberta(true);
              setMarcado((m) => Math.min(m + 1, filtrados.length - 1));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setMarcado((m) => Math.max(m - 1, 0));
            } else if (e.key === "Enter" && mostrar && filtrados[marcado]) {
              e.preventDefault();
              escolher(filtrados[marcado]);
            } else if (e.key === "Escape") {
              setAberta(false);
            }
          }}
        />
        {mostrar && (
          <ul
            ref={lista}
            id={`${id}-lista`}
            role="listbox"
            aria-label={rotulo}
            className="absolute inset-x-0 top-full z-20 mt-1.5 max-h-64 overflow-y-auto rounded-bloco border-[1.5px] border-borda bg-white p-1.5 text-sm"
          >
            {carregando ? (
              <li className="px-4 py-2.5 text-suave">Carregando…</li>
            ) : filtrados.length === 0 ? (
              <li className="px-4 py-2.5 text-suave">Nada encontrado com “{texto}”.</li>
            ) : (
              filtrados.map((item, i) => (
                <li
                  key={item.codigo}
                  id={`${id}-${i}`}
                  data-indice={i}
                  role="option"
                  aria-selected={i === marcado}
                  onMouseDown={(e) => {
                    e.preventDefault(); // escolhe antes de o campo perder o foco
                    escolher(item);
                  }}
                  onMouseEnter={() => setMarcado(i)}
                  className={`cursor-pointer rounded-full px-4 py-2.5 ${i === marcado ? "bg-azul/10 text-azul" : ""}`}
                >
                  {item.nome}
                </li>
              ))
            )}
          </ul>
        )}
      </div>
    </Rotulo>
  );
}

function useLista(caminho: string | null) {
  return useSWR<ListaFipe>(caminho, buscar, { revalidateOnFocus: false, shouldRetryOnError: false });
}

/** "dezembro de 2026" → "Dezembro de 2026" */
const mesReferencia = (texto: string) => texto.charAt(0).toUpperCase() + texto.slice(1);

function ValorEscolhido({
  valor,
  referencia,
  descricao,
  desatualizado,
  codigo,
  comparar,
}: {
  valor: string;
  referencia: string | null;
  descricao: string | null;
  desatualizado?: boolean;
  codigo?: string | null;
  comparar?: { rotulo: string; valor: string | null }[];
}) {
  const diferencas = (comparar ?? [])
    .map((c) => ({ ...c, dif: diferencaFipe(c.valor, valor) }))
    .filter((c) => c.dif !== null);
  return (
    <div className="rounded-bloco bg-white px-5 py-4" role="status">
      <p className="sobre text-suave">
        Valor FIPE{referencia ? ` · ${mesReferencia(referencia)}` : ""}
      </p>
      <p className="num mt-1 text-2xl font-semibold">{moeda(valor)}</p>
      {descricao && (
        <p className="mt-0.5 text-sm text-suave">
          {descricao}
          {codigo ? ` · código ${codigo}` : ""}
        </p>
      )}
      {desatualizado && (
        <p className="mt-1 text-xs font-semibold text-laranja">
          A FIPE não respondeu agora: este é o último valor guardado.
        </p>
      )}
      {diferencas.length > 0 && (
        <ul className="num divisor mt-3 space-y-1 pt-3 text-sm">
          {diferencas.map((c) => (
            <li key={c.rotulo} className="flex flex-wrap justify-between gap-x-3">
              <span className="text-suave">{c.rotulo}</span>
              <b className="font-semibold">{c.dif!.texto}</b>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function ConsultaFipe({
  tipo: tipoInicial = "moto",
  tipoFixo = false,
  sugestao,
  atual,
  comparar,
  aoEscolher,
}: {
  tipo?: TipoVeiculo;
  tipoFixo?: boolean;
  sugestao?: { marca?: string; modelo?: string; ano?: number | null };
  atual?: AvaliacaoFipe | null;
  comparar?: { rotulo: string; valor: string | null }[];
  aoEscolher: (resultado: ResultadoFipe | null) => void;
}) {
  const guardado = atual?.valor ? atual : null;
  const sugestaoMarca = sugestao?.marca;
  const sugestaoAno = sugestao?.ano;
  const [escolhendo, setEscolhendo] = useState(!guardado);
  const [tipo, setTipo] = useState<TipoVeiculo>(tipoInicial);
  // undefined = ninguém escolheu ainda: vale a sugestão (o que foi escrito no cadastro)
  const [marcaEscolhida, setMarca] = useState<ItemFipe | null | undefined>(undefined);
  const [modelo, setModelo] = useState<ItemFipe | null>(null);
  const [anoEscolhido, setAno] = useState<ItemFipe | null | undefined>(undefined);
  const [erro, setErro] = useState("");
  const [buscando, setBuscando] = useState(false);
  const avisado = useRef<string | null>(null);

  function trocarTipo(novo: TipoVeiculo) {
    setTipo(novo);
    setMarca(undefined);
    setModelo(null);
    setAno(undefined);
  }

  // O tipo do cadastro mudou (moto ↔ carro): a consulta acompanha.
  const [tipoAnterior, setTipoAnterior] = useState(tipoInicial);
  if (tipoInicial !== tipoAnterior) {
    setTipoAnterior(tipoInicial);
    trocarTipo(tipoInicial);
  }

  const base = `/fipe/${tipo}/marcas`;
  const escolha = escolhendo || !guardado; // sem avaliação guardada, é sempre escolha
  const marcas = useLista(escolha ? base : null);
  const marcaSugerida = useMemo(() => {
    if (!marcas.data || !sugestaoMarca) return null;
    const alvo = palavras(sugestaoMarca);
    if (!alvo.length) return null;
    const exata = marcas.data.itens.find((i) => palavras(i.nome).join(" ") === alvo.join(" "));
    const parecidas = marcas.data.itens.filter((i) => alvo.every((t) => palavras(i.nome).includes(t)));
    return exata ?? (parecidas.length === 1 ? parecidas[0] : null);
  }, [marcas.data, sugestaoMarca]);
  const marca = marcaEscolhida === undefined ? marcaSugerida : marcaEscolhida;

  const modelos = useLista(escolha && marca ? `${base}/${marca.codigo}/modelos` : null);
  const anos = useLista(escolha && marca && modelo ? `${base}/${marca.codigo}/modelos/${modelo.codigo}/anos` : null);
  const anoSugerido = useMemo(() => {
    if (!anos.data || !sugestaoAno) return null;
    const doAno = anos.data.itens.filter((i) => i.codigo.startsWith(`${sugestaoAno}-`));
    return doAno.length === 1 ? doAno[0] : null;
  }, [anos.data, sugestaoAno]);
  const ano = anoEscolhido === undefined ? anoSugerido : anoEscolhido;

  const consulta = useSWR<ResultadoFipe>(
    escolha && marca && modelo && ano ? `${base}/${marca.codigo}/modelos/${modelo.codigo}/anos/${ano.codigo}` : null,
    buscar,
    { revalidateOnFocus: false, shouldRetryOnError: false },
  );
  const resultado = consulta.data ?? null;
  const falha = marcas.error ?? modelos.error ?? anos.error ?? consulta.error;
  const desatualizada = marcas.data?.desatualizado || modelos.data?.desatualizado || anos.data?.desatualizado;

  // Valor novo na tela: avisa quem usa o componente (uma vez por consulta).
  useEffect(() => {
    if (resultado && avisado.current !== resultado.chave) {
      avisado.current = resultado.chave;
      aoEscolher(resultado);
    }
  }, [resultado, aoEscolher]);

  // Mudou marca, modelo ou ano depois de um valor aparecer: o valor antigo não vale mais (quem
  // usa o componente não pode guardar a avaliação de outro veículo).
  useEffect(() => {
    if (escolha && !resultado && avisado.current !== null) {
      avisado.current = null;
      aoEscolher(null);
    }
  }, [escolha, resultado, aoEscolher]);

  /** "Atualizar para o mês atual": a mesma consulta guardada no veículo, com o valor de hoje. */
  async function atualizarGuardado(chave: string) {
    setBuscando(true);
    setErro("");
    try {
      const r = await api<ResultadoFipe>(`/fipe/valor?chave=${encodeURIComponent(chave)}`);
      avisado.current = r.chave;
      aoEscolher(r);
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setBuscando(false);
    }
  }

  if (!escolha && guardado) {
    return (
      <div className="space-y-3">
        <ValorEscolhido
          valor={guardado.valor!}
          referencia={guardado.referencia}
          descricao={guardado.descricao}
          comparar={comparar}
        />
        <Aviso tom="info">{erro}</Aviso>
        <div className="flex flex-wrap gap-2">
          {guardado.chave && (
            <Botao tom="neutro" pequeno ocupado={buscando} onClick={() => atualizarGuardado(guardado.chave!)}>
              Atualizar para o mês atual
            </Botao>
          )}
          <Botao tom="neutro" pequeno onClick={() => setEscolhendo(true)}>
            Consultar outro
          </Botao>
          <Botao tom="fantasma" pequeno onClick={() => aoEscolher(null)}>
            Tirar avaliação
          </Botao>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {!tipoFixo && (
        <div className="flex gap-2" role="group" aria-label="Tipo na tabela FIPE">
          {(["moto", "carro"] as TipoVeiculo[]).map((t) => (
            <button
              key={t}
              type="button"
              aria-pressed={tipo === t}
              onClick={() => trocarTipo(t)}
              className={`min-h-11 rounded-full border-[1.5px] px-4 text-sm font-medium transition-colors lg:min-h-9 ${
                tipo === t ? "border-tinta bg-tinta text-white" : "border-tinta/45 bg-white hover:border-tinta"
              }`}
            >
              {TIPO[t]}
            </button>
          ))}
        </div>
      )}
      <div className="grid gap-4 sm:grid-cols-3">
        <ListaBusca
          key={`marca-${tipo}`}
          rotulo="Marca"
          itens={marcas.data?.itens ?? []}
          carregando={marcas.isLoading}
          escolhido={marca}
          aoEscolher={(item) => {
            setMarca(item);
            setModelo(null);
            setAno(undefined);
          }}
        />
        <ListaBusca
          key={`modelo-${marca?.codigo ?? ""}`}
          rotulo="Modelo"
          itens={modelos.data?.itens ?? []}
          carregando={modelos.isLoading}
          desabilitado={!marca}
          escolhido={modelo}
          textoInicial={marca && sugestao?.modelo ? sugestao.modelo : ""}
          placeholder={marca ? "Digite o modelo" : "Escolha a marca"}
          aoEscolher={(item) => {
            setModelo(item);
            setAno(undefined);
          }}
        />
        <ListaBusca
          key={`ano-${modelo?.codigo ?? ""}`}
          rotulo="Ano do modelo"
          itens={anos.data?.itens ?? []}
          carregando={anos.isLoading}
          desabilitado={!modelo}
          escolhido={ano}
          placeholder={modelo ? "Escolha o ano" : "Escolha o modelo"}
          aoEscolher={setAno}
        />
      </div>
      {falha && (
        <Aviso tom="info">
          {mensagemDe(falha)} A consulta FIPE é só uma referência: dá para salvar sem ela.
        </Aviso>
      )}
      {desatualizada && !falha && (
        <p className="text-xs text-laranja">A FIPE não respondeu agora: listas do último mês guardado.</p>
      )}
      <Aviso tom="info">{erro}</Aviso>
      {consulta.isLoading && <p className="text-sm text-suave">Consultando a FIPE…</p>}
      {resultado && (
        <ValorEscolhido
          valor={resultado.valor}
          referencia={resultado.mes_referencia}
          descricao={resultado.descricao}
          codigo={resultado.codigo_fipe}
          desatualizado={resultado.desatualizado}
          comparar={comparar}
        />
      )}
      {guardado && (
        <Botao tom="fantasma" pequeno onClick={() => setEscolhendo(false)}>
          Voltar para a avaliação guardada
        </Botao>
      )}
    </div>
  );
}
