"use client";

/*
 * Sistema visual (cores da RC Motos; plano, sem sombra; três raios; display condensado).
 * Use sempre estes componentes/classes, em vez de montar o estilo à mão em cada tela:
 *
 * - Página: <Titulo sobre="Seção" acoes={…}>Nome</Titulo> no alto (Anton, maiúsculas).
 *   Título de seção dentro da página: <h2 className="titulo-display text-[28px]"> (display só
 *   a partir de ~26px); abaixo disso, <h2 className="text-lg font-semibold"> (DM Sans).
 *   Sobretítulo pequeno em maiúsculas: className="sobre text-azul" (ou text-suave).
 * - Cartão: <Cartao className="pad-cartao"> (branco, 40px/28px no celular, sem borda nem sombra;
 *   pad-cartao = 20/28/40px). Estatística ou bloco de destaque: <Cartao destaque className="pad-cartao">
 *   (navy, texto branco; número em titulo-display). Para um <div>/<section> próprio: "superficie"
 *   ou "superficie-destaque" (+ pad-cartao). Bloco interno / item de lista: rounded-bloco (20px).
 * - Separar itens ou seções: "lista-pontilhada" no pai (no lugar de divide-y) ou "divisor" /
 *   "divisor-baixo" (pontilhado 1.5px, navy com opacidade baixa). Detalhe discreto: não em todo lugar.
 * - Botões: <Botao> (primário: amarelo pílula, texto navy) para a ação principal (uma por bloco);
 *   tom="secundario" (contorno navy) para a alternativa; tom="neutro" (branco, borda fina) para ações
 *   comuns; tom="fantasma" (só texto) para ação leve/em linha; tom="perigo" para excluir/cancelar.
 *   pequeno = versão compacta (continua com 44px de alvo no celular). Link com cara de botão:
 *   className={classeBotao("secundario")}.
 * - Formulário: <Campo>, <CampoValor> (R$), <Selecao>, <AreaTexto>, todos com <Rotulo>.
 *   Controle próprio com a mesma aparência: CLASSE_CAMPO (pílula) ou CLASSE_AREA (textarea, 20px).
 * - Filtro que liga/desliga, abas e seletores de opção: <Chip ativo={…} onClick={…}> (pílula,
 *   aria-pressed, 44px no celular; selecionado em navy). Link com cara de chip: classeChip(ativo).
 *   O amarelo fica reservado para a ação principal (nunca para "selecionado").
 * - Abrir/fechar: <details className="group"><Resumo>Ver em tabela</Resumo>…</details>.
 * - Situação/categoria: <Etiqueta cor="…"> (pílula). Mensagem: <Aviso tom="erro"|"info">.
 *   Lista vazia: <Vazio>. Carregando: <Carregando>. Janela: <Modal> (40px; folha de baixo no celular);
 *   formulário longo nela: botões em <div className={`${RODAPE_MODAL} ${BOTOES_RODAPE}`}>.
 * - Largura da página: max-w-pagina (1280px). Raios: rounded-cartao, rounded-bloco, rounded-full.
 * - Sem shadow-* (o tema não tem mais sombras): menu suspenso usa "border border-borda".
 * - Negrito (600/700) só onde carrega significado: valor principal, cabeçalho de tabela, nome do
 *   veículo. O corpo já é DM Sans 500. Números de dinheiro em coluna: className="num".
 * - Sobre fundo navy (menu, destaque, login), o foco fica amarelo: classe "fundo-escuro" no bloco.
 */

import { useEffect, useId, useRef, useState } from "react";
import { normalizarValor, valorParaCampo } from "@/lib/formato";

type Tom = "primario" | "amarelo" | "secundario" | "neutro" | "perigo" | "fantasma";

const TONS: Record<Tom, string> = {
  primario: "bg-amarelo text-tinta hover:bg-amarelo-escuro",
  amarelo: "bg-amarelo text-tinta hover:bg-amarelo-escuro",
  secundario: "border-[1.5px] border-tinta text-tinta hover:bg-tinta hover:text-white",
  neutro: "bg-white text-tinta border-[1.5px] border-borda hover:border-tinta",
  perigo: "bg-white text-vermelho border-[1.5px] border-vermelho/50 hover:bg-vermelho hover:text-white",
  fantasma: "text-azul hover:bg-azul/10",
};

/** As classes do <Botao>, para um <Link> ou <a> com cara de botão. */
export function classeBotao(tom: Tom = "primario", pequeno?: boolean): string {
  return `inline-flex items-center justify-center gap-2 rounded-full font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
    pequeno ? "min-h-11 px-4 text-sm lg:min-h-9" : "min-h-11 px-6 text-base"
  } ${TONS[tom]}`;
}

export function Botao({
  tom = "primario",
  pequeno,
  ocupado,
  className = "",
  children,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { tom?: Tom; pequeno?: boolean; ocupado?: boolean }) {
  return (
    <button
      type="button"
      {...props}
      disabled={props.disabled || ocupado}
      className={`${classeBotao(tom, pequeno)} ${className}`}
    >
      {ocupado ? "Aguarde…" : children}
    </button>
  );
}

/** Motivo da logo: as três barras de velocidade do "R". */
export function Barras({ className = "bg-amarelo" }: { className?: string }) {
  return (
    <span aria-hidden className="inline-flex flex-col gap-[3px]">
      <i className={`block h-[3px] w-6 rounded ${className}`} />
      <i className={`ml-2 block h-[3px] w-4 rounded ${className}`} />
      <i className={`ml-4 block h-[3px] w-2 rounded ${className}`} />
    </span>
  );
}

export function Titulo({
  sobre,
  children,
  acoes,
}: {
  sobre?: string;
  children: React.ReactNode;
  acoes?: React.ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-x-4 gap-y-3 sm:mb-8 lg:mb-10">
      <div className="min-w-0">
        {sobre && (
          <p className="sobre mb-2 flex items-center gap-2 text-azul">
            <Barras className="bg-azul" /> {sobre}
          </p>
        )}
        <h1 className="titulo-display text-[30px] leading-[1.05] sm:text-[40px] lg:text-5xl">{children}</h1>
      </div>
      {acoes && <div className="flex flex-wrap gap-2">{acoes}</div>}
    </div>
  );
}

export function Cartao({
  className = "",
  destaque,
  children,
}: {
  className?: string;
  /** navy com texto branco: estatística ou bloco que precisa se destacar */
  destaque?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className={`${destaque ? "superficie-destaque fundo-escuro" : "superficie"} ${className}`}>{children}</div>
  );
}

const ETIQUETAS = {
  azul: "bg-azul/10 text-azul",
  verde: "bg-verde/10 text-verde",
  amarelo: "bg-amarelo/40 text-tinta",
  cinza: "bg-gelo text-suave",
  vermelho: "bg-vermelho/10 text-vermelho",
  laranja: "bg-laranja/10 text-laranja",
};

export function Etiqueta({
  cor = "cinza",
  sobreFoto,
  children,
}: {
  cor?: keyof typeof ETIQUETAS;
  /** fundo branco por baixo, para ficar legível em cima de foto */
  sobreFoto?: boolean;
  children: React.ReactNode;
}) {
  const etiqueta = (
    <span
      className={`inline-flex items-center whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold ${ETIQUETAS[cor]}`}
    >
      {children}
    </span>
  );
  return sobreFoto ? <span className="inline-flex rounded-full bg-white">{etiqueta}</span> : etiqueta;
}

/** As classes do <Chip>, para um <Link> ou aba com a mesma cara (selecionado = navy cheio). */
export function classeChip(ativo: boolean): string {
  return `inline-flex min-h-11 shrink-0 items-center justify-center whitespace-nowrap rounded-full border-[1.5px] px-4 text-sm font-medium transition-colors lg:min-h-9 ${
    ativo ? "border-tinta bg-tinta text-white" : "border-tinta/45 bg-white text-tinta hover:border-tinta"
  }`;
}

/** Filtro em pílula que liga/desliga (aria-pressed); 44px de alvo no celular.
 * Em grupo de abas (role="tab"), passe aria-selected e aria-pressed={undefined}. */
export function Chip({
  ativo,
  className = "",
  children,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { ativo: boolean }) {
  return (
    <button
      type="button"
      aria-pressed={ativo}
      {...props}
      className={`${classeChip(ativo)} ${className}`}
    >
      {children}
    </button>
  );
}

/** Cabeçalho de "abrir/fechar": use dentro de <details className="group">. Pílula de 44px com
 * realce no hover e a seta ▾ própria (gira ao abrir), no lugar do triângulo nativo. */
export function Resumo({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <summary
      className={`-mx-3 flex min-h-11 cursor-pointer list-none items-center gap-2 rounded-full px-3 text-sm font-semibold hover:bg-gelo [&::-webkit-details-marker]:hidden ${className}`}
    >
      <span className="min-w-0">{children}</span>
      <span aria-hidden className="shrink-0 text-suave transition-transform group-open:rotate-180">
        ▾
      </span>
    </summary>
  );
}

export function Aviso({ children, tom = "erro" }: { children: React.ReactNode; tom?: "erro" | "info" }) {
  if (!children) return null;
  return (
    <p
      role={tom === "erro" ? "alert" : "status"}
      className={`rounded-bloco px-5 py-3.5 text-sm ${
        tom === "erro" ? "bg-vermelho/10 text-vermelho" : "bg-azul/10 text-azul"
      }`}
    >
      {children}
    </p>
  );
}

export function Carregando({ texto = "Carregando…" }: { texto?: string }) {
  return <p className="py-12 text-center text-sm text-suave">{texto}</p>;
}

export function Vazio({ children }: { children: React.ReactNode }) {
  return (
    <div className="rounded-cartao border-[1.5px] border-dotted border-divisor bg-white/60 px-6 py-12 text-center text-sm text-suave">
      {children}
    </div>
  );
}

const CAMPO =
  "w-full min-h-12 rounded-full border-[1.5px] border-tinta/45 bg-white px-5 text-base text-tinta placeholder:text-suave/70 focus:border-azul focus:outline-none focus:ring-3 focus:ring-azul/20 disabled:bg-gelo disabled:text-suave";

/** A mesma aparência dos campos, para controles próprios (ex.: lista com busca da FIPE). */
export const CLASSE_CAMPO = CAMPO;

/** Campo de várias linhas (textarea): mesmo traço, raio de bloco (20px). */
export const CLASSE_AREA = CAMPO.replace("rounded-full", "rounded-bloco") + " py-3 leading-relaxed";

export function Rotulo({
  rotulo,
  dica,
  children,
  className = "",
}: {
  rotulo: string;
  dica?: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <label className={`block ${className}`}>
      <span className="mb-2 block pl-1 text-sm font-semibold">{rotulo}</span>
      {children}
      {dica && <span className="mt-1.5 block pl-1 text-xs text-suave">{dica}</span>}
    </label>
  );
}

export function Campo({
  rotulo,
  dica,
  className,
  ...props
}: React.InputHTMLAttributes<HTMLInputElement> & { rotulo: string; dica?: string }) {
  return (
    <Rotulo rotulo={rotulo} dica={dica} className={className}>
      <input {...props} className={CAMPO} />
    </Rotulo>
  );
}

export function AreaTexto({
  rotulo,
  className,
  ...props
}: React.TextareaHTMLAttributes<HTMLTextAreaElement> & { rotulo: string }) {
  return (
    <Rotulo rotulo={rotulo} className={className}>
      <textarea rows={3} {...props} className={CLASSE_AREA} />
    </Rotulo>
  );
}

export function Selecao<T extends string>({
  rotulo,
  valor,
  aoMudar,
  opcoes,
  className,
  disabled,
}: {
  rotulo: string;
  valor: T;
  aoMudar: (valor: T) => void;
  opcoes: { valor: T; rotulo: string }[];
  className?: string;
  disabled?: boolean;
}) {
  return (
    <Rotulo rotulo={rotulo} className={className}>
      <select
        value={valor}
        disabled={disabled}
        onChange={(e) => aoMudar(e.target.value as T)}
        className={`${CAMPO} seta-selecao pr-11`}
      >
        {opcoes.map((o) => (
          <option key={o.valor} value={o.valor}>
            {o.rotulo}
          </option>
        ))}
      </select>
    </Rotulo>
  );
}

/** Campo de dinheiro: aceita "14900", "14.900,00"… e formata ao sair. */
export function CampoValor({
  rotulo,
  valor,
  aoMudar,
  dica,
  className,
  required,
  autoFocus,
}: {
  rotulo: string;
  valor: string;
  aoMudar: (valor: string) => void;
  dica?: string;
  className?: string;
  required?: boolean;
  autoFocus?: boolean;
}) {
  return (
    <Rotulo rotulo={rotulo} dica={dica} className={className}>
      <div className="relative">
        <span aria-hidden className="pointer-events-none absolute left-5 top-1/2 -translate-y-1/2 text-sm text-suave">
          R$
        </span>
        <input
          inputMode="decimal"
          autoComplete="off"
          required={required}
          autoFocus={autoFocus}
          value={valor}
          placeholder="0,00"
          onChange={(e) => aoMudar(e.target.value.replace(/[^\d.,]/g, ""))}
          onBlur={() => {
            const limpo = normalizarValor(valor);
            if (limpo && Number.isFinite(Number(limpo))) aoMudar(valorParaCampo(limpo));
          }}
          className={`${CAMPO} num pl-12`}
        />
      </div>
    </Rotulo>
  );
}

/** Rodapé de ações de formulário longo dentro do <Modal>: fica preso no pé da janela enquanto o
 * conteúdo rola (pontilhado em cima), para o botão de salvar estar sempre à vista. O "bottom" e a
 * margem negativos descontam o respiro de baixo do <Modal> (o sticky conta a partir dele). */
export const RODAPE_MODAL =
  "sticky -bottom-[max(1.5rem,env(safe-area-inset-bottom))] z-10 -mx-5 -mb-[max(1.5rem,env(safe-area-inset-bottom))] divisor bg-white px-5 pt-3 pb-[max(1rem,env(safe-area-inset-bottom))] sm:-bottom-10 sm:-mx-10 sm:-mb-10 sm:px-10 sm:pb-8";

/** Botões do rodapé: lado a lado ocupando a linha; se não couberem, a ação principal (a última) sobe. */
export const BOTOES_RODAPE = "flex flex-wrap-reverse gap-2 [&>*]:flex-auto sm:justify-end sm:[&>*]:flex-none";

/** Janela modal: folha que sobe no celular, caixa centralizada no computador. */
export function Modal({
  titulo,
  aoFechar,
  children,
  largo,
  fixo,
}: {
  titulo: string;
  aoFechar: () => void;
  children: React.ReactNode;
  largo?: boolean;
  /** não fecha por Esc, toque fora nem "×" (ex.: códigos que só aparecem uma vez) */
  fixo?: boolean;
}) {
  const id = useId();
  const caixa = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const tecla = (e: KeyboardEvent) => e.key === "Escape" && !fixo && aoFechar();
    document.addEventListener("keydown", tecla);
    const anterior = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    caixa.current?.focus();
    return () => {
      document.removeEventListener("keydown", tecla);
      document.body.style.overflow = anterior;
    };
  }, [aoFechar, fixo]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-tinta/60 sm:items-center sm:p-6"
      onMouseDown={(e) => e.target === e.currentTarget && !fixo && aoFechar()}
    >
      <div
        ref={caixa}
        role="dialog"
        aria-modal="true"
        aria-labelledby={id}
        tabIndex={-1}
        className={`entrar max-h-[92dvh] w-full overflow-y-auto rounded-t-cartao bg-white px-5 pb-[max(1.5rem,env(safe-area-inset-bottom))] pt-6 outline-none sm:rounded-cartao sm:p-10 ${
          largo ? "sm:max-w-2xl" : "sm:max-w-lg"
        }`}
      >
        <div className="mb-6 flex items-start justify-between gap-4">
          <h2 id={id} className="titulo-display pt-1 text-[28px] sm:text-[32px]">
            {titulo}
          </h2>
          {!fixo && (
            <button
              type="button"
              onClick={aoFechar}
              aria-label="Fechar"
              className="-mr-2 -mt-1 grid size-11 shrink-0 place-items-center rounded-full text-2xl text-suave hover:bg-gelo hover:text-tinta"
            >
              ×
            </button>
          )}
        </div>
        {children}
      </div>
    </div>
  );
}

/** Pílulas de variável de modelo ({loja}, {cpf}…): tocar insere a variável no texto. Uma só para a
 * régua, a notificação e os documentos da venda (44px no celular; DM Sans, sem fonte de máquina). */
export function Variaveis({
  variaveis,
  aoEscolher,
}: {
  variaveis: Record<string, string>;
  aoEscolher: (variavel: string) => void;
}) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {Object.entries(variaveis).map(([nome, descricao]) => (
        <button
          key={nome}
          type="button"
          title={descricao}
          onClick={() => aoEscolher(`{${nome}}`)}
          className="min-h-11 rounded-full border-[1.5px] border-borda bg-white px-3 text-xs font-medium text-azul transition-colors hover:border-azul lg:min-h-9"
        >
          {`{${nome}}`}
        </button>
      ))}
    </div>
  );
}

/** Seletor de mês com setas (‹ novembro de 2026 ›). */
export function SeletorMes({
  rotulo,
  aoAnterior,
  aoProximo,
  podeAvancar,
}: {
  rotulo: string;
  aoAnterior: () => void;
  aoProximo: () => void;
  podeAvancar: boolean;
}) {
  const seta =
    "grid size-11 place-items-center rounded-full border-[1.5px] border-borda bg-white text-lg hover:border-tinta disabled:opacity-40 disabled:hover:border-borda";
  return (
    <div className="flex items-center gap-2">
      <button type="button" onClick={aoAnterior} aria-label="Mês anterior" className={seta}>
        ‹
      </button>
      <span className="inline-block min-w-40 text-center text-sm font-semibold first-letter:uppercase">{rotulo}</span>
      <button
        type="button"
        onClick={aoProximo}
        disabled={!podeAvancar}
        aria-label="Próximo mês"
        className={seta}
      >
        ›
      </button>
    </div>
  );
}

/** Estado de uma ação assíncrona (salvar, pagar…): controla "ocupado" e a mensagem de erro. */
export function useAcao() {
  const [ocupado, setOcupado] = useState(false);
  const [erro, setErro] = useState("");

  async function executar(acao: () => Promise<unknown>): Promise<boolean> {
    setOcupado(true);
    setErro("");
    try {
      await acao();
      return true;
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Algo deu errado. Tente de novo.");
      return false;
    } finally {
      setOcupado(false);
    }
  }

  return { ocupado, erro, executar, limparErro: () => setErro("") };
}
