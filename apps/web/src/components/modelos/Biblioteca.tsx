"use client";

/**
 * Configurações → Modelos de documentos: a biblioteca dos textos do advogado, por tipo
 * (contrato, recibo, termo de garantia, termo de responsabilidade, termo de devolução e
 * notificação extrajudicial). Cada tipo usa o modelo "em uso" (padrão); sem nenhum, sai o
 * provisório do sistema. Dá para guardar vários, trocar quando quiser e voltar a um anterior.
 * Quem gerencia: `documentos.modelos` (dono e gerente). Regras na API (app/modelos_documento.py).
 */

import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { Exigir } from "@/components/Sessao";
import { Aviso, Botao, Carregando, Cartao, Chip, Etiqueta, Modal, Resumo, Titulo, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { dataHora } from "@/lib/formato";
import type { BibliotecaModelos, ImportacaoModelo, ModeloDoc, TipoModeloDocumento, TipoModelos } from "@/lib/tipos";
import {
  EditorModelo,
  apagarRascunhoGuardado,
  lerRascunhoGuardado,
  type Rascunho,
  type RascunhoGuardado,
  type ValoresLoja,
} from "./Editor";

const CURTO: Record<TipoModeloDocumento, string> = {
  contrato: "Contrato",
  recibo: "Recibo",
  garantia: "Garantia",
  responsabilidade: "Responsabilidade",
  devolucao: "Devolução",
  notificacao: "Notificação",
};

const TIPOS = Object.keys(CURTO) as TipoModeloDocumento[];

const ORIGEM: Record<ModeloDoc["origem"], string> = {
  escrito: "escrito no sistema",
  word: "importado do Word",
  texto: "importado de .txt",
};

/** Janela de confirmação (excluir, voltar ao provisório). */
function Confirmar({
  titulo,
  children,
  rotulo,
  perigo,
  aoConfirmar,
  aoFechar,
}: {
  titulo: string;
  children: React.ReactNode;
  rotulo: string;
  perigo?: boolean;
  aoConfirmar: () => Promise<unknown>;
  aoFechar: () => void;
}) {
  const acao = useAcao();
  return (
    <Modal titulo={titulo} aoFechar={aoFechar}>
      <div className="space-y-4 text-sm">{children}</div>
      <div className="mt-6 space-y-3">
        <Aviso>{acao.erro}</Aviso>
        <div className="flex flex-wrap-reverse gap-2 [&>*]:flex-auto sm:justify-end sm:[&>*]:flex-none">
          <Botao tom="neutro" onClick={aoFechar}>
            Voltar
          </Botao>
          <Botao
            tom={perigo ? "perigo" : "primario"}
            ocupado={acao.ocupado}
            onClick={() => acao.executar(aoConfirmar).then((ok) => ok && aoFechar())}
          >
            {rotulo}
          </Botao>
        </div>
      </div>
    </Modal>
  );
}

/** O que dá para ver no cartão do modelo sem abrir: lacunas que ficaram e campos que faltam. */
function ResumoAnalise({ m }: { m: ModeloDoc }) {
  const partes: string[] = [];
  const { lacunas, ausentes } = m.analise;
  if (lacunas.length) partes.push(lacunas.length === 1 ? "1 lacuna para preencher à mão" : `${lacunas.length} lacunas para preencher à mão`);
  if (ausentes.length) partes.push(`não usa ${ausentes.map((a) => `{${a}}`).join(", ")}`);
  if (!partes.length) return null;
  return <p className="mt-1 text-xs text-laranja">{partes.join(" · ")}</p>;
}

function CartaoModelo({
  m,
  tipo,
  aoEditar,
  aoAcao,
  aoExcluir,
}: {
  m: ModeloDoc;
  tipo: TipoModelos;
  aoEditar: () => void;
  /** padrão, duplicar, arquivar, restaurar */
  aoAcao: (caminho: string, mensagem: (m: ModeloDoc) => string) => void;
  aoExcluir: () => void;
}) {
  const quem = m.criado_por ? ` por ${m.criado_por.nome}` : "";
  return (
    <li
      className={`rounded-bloco p-4 sm:p-5 ${
        m.padrao ? "border-2 border-verde bg-verde/5" : "border-[1.5px] border-borda bg-white"
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-3">
        <div className="min-w-0 flex-1 basis-64">
          <p className="flex flex-wrap items-center gap-2">
            <span className="min-w-0 break-words font-semibold">{m.nome}</span>
            {m.padrao && <Etiqueta cor="verde">Em uso</Etiqueta>}
            {m.provisorio && <Etiqueta cor="amarelo">Provisório</Etiqueta>}
            {m.arquivado && <Etiqueta>Arquivado</Etiqueta>}
          </p>
          <p className="mt-1 text-xs text-suave">
            {m.baseado_em_id
              ? `cópia de “${m.baseado_em_nome ?? "modelo excluído"}”`
              : m.arquivo_nome
                ? `${ORIGEM[m.origem]} (${m.arquivo_nome})`
                : ORIGEM[m.origem]}
            {quem} · {dataHora(m.criado_em)}
            {/* "alterado" só quando o nome ou o texto mudou (pôr em uso não é alterar) */}
            {m.texto_alterado_em && ` · alterado em ${dataHora(m.texto_alterado_em)}`}
          </p>
          <ResumoAnalise m={m} />
        </div>
        <div className="flex w-full flex-wrap gap-2 sm:w-auto sm:justify-end">
          {!m.arquivado && !m.padrao && (
            <Botao
              pequeno
              onClick={() =>
                aoAcao(`/configuracoes/modelos/${m.id}/padrao`, (n) => `Em uso: ${tipo.titulo.toLowerCase()} sai com “${n.nome}”.`)
              }
            >
              Usar este
            </Botao>
          )}
          {!m.arquivado && (
            <Botao pequeno tom="neutro" onClick={aoEditar}>
              Editar
            </Botao>
          )}
          <Botao
            pequeno
            tom="neutro"
            title="Nova versão a partir deste, fora de uso, para mexer à vontade"
            onClick={() =>
              aoAcao(`/configuracoes/modelos/${m.id}/duplicar`, (n) => `Criada a cópia “${n.nome}” (fora de uso).`)
            }
          >
            Duplicar
          </Botao>
          {m.arquivado ? (
            <Botao
              pequeno
              tom="neutro"
              onClick={() => aoAcao(`/configuracoes/modelos/${m.id}/restaurar`, (n) => `“${n.nome}” voltou para a lista.`)}
            >
              Restaurar
            </Botao>
          ) : (
            !m.padrao && (
              <Botao
                pequeno
                tom="fantasma"
                onClick={() => aoAcao(`/configuracoes/modelos/${m.id}/arquivar`, (n) => `“${n.nome}” foi arquivado.`)}
              >
                Arquivar
              </Botao>
            )
          )}
          {m.pode_excluir && !m.padrao && (
            <Botao pequeno tom="fantasma" className="text-vermelho hover:bg-vermelho/10" onClick={aoExcluir}>
              Excluir
            </Botao>
          )}
        </div>
      </div>
    </li>
  );
}

function PainelTipo({
  tipo,
  aoAbrir,
  aoMudar,
}: {
  tipo: TipoModelos;
  aoAbrir: (r: Rascunho) => void;
  aoMudar: () => Promise<unknown>;
}) {
  const [mensagem, setMensagem] = useState("");
  const [excluir, setExcluir] = useState<ModeloDoc | null>(null);
  const [voltarProvisorio, setVoltarProvisorio] = useState(false);
  const [verProvisorio, setVerProvisorio] = useState(false);
  const arquivo = useRef<HTMLInputElement>(null);
  const acao = useAcao();
  const ativos = tipo.modelos.filter((m) => !m.arquivado);
  const arquivados = tipo.modelos.filter((m) => m.arquivado);
  const emUso = tipo.modelos.find((m) => m.padrao);

  function executar(caminho: string, texto: (m: ModeloDoc) => string) {
    setMensagem("");
    acao.executar(async () => {
      const m = await api<ModeloDoc>(caminho, { metodo: "POST" });
      await aoMudar();
      setMensagem(texto(m));
    });
  }

  function importar(e: React.ChangeEvent<HTMLInputElement>) {
    const escolhido = e.target.files?.[0];
    e.target.value = ""; // o mesmo arquivo de novo também dispara
    if (!escolhido) return;
    setMensagem("");
    acao.executar(async () => {
      const lido = await api<ImportacaoModelo>("/configuracoes/modelos/importar", {
        arquivo: escolhido,
        campos: { tipo: tipo.tipo },
      });
      aoAbrir({
        nome: lido.nome_sugerido,
        texto: lido.texto,
        origem: lido.origem,
        arquivo_nome: lido.arquivo_nome,
        avisos: lido.avisos,
      });
    });
  }

  return (
    <Cartao className="pad-cartao">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 flex-1 basis-72">
          <h2 className="titulo-display text-[26px] sm:text-[28px]">{tipo.titulo}</h2>
          <p className="mt-1 text-sm text-suave">{tipo.descricao}</p>
        </div>
      </div>

      {/* o que sai hoje nos documentos deste tipo */}
      {emUso ? (
        <p className="mt-5 rounded-bloco bg-verde/10 px-5 py-3.5 text-sm text-verde">
          <b className="font-semibold">Em uso:</b> “{emUso.nome}”.
          {emUso.provisorio && " Ainda tem a faixa MODELO PROVISÓRIO."}
        </p>
      ) : (
        <p className="mt-5 rounded-bloco bg-amarelo/30 px-5 py-3.5 text-sm">
          <b className="font-semibold">Em uso: o provisório do sistema</b> — um rascunho, que sai com a faixa “MODELO
          PROVISÓRIO”. Importe o texto do advogado (Word ou .txt) ou escreva o da loja.
        </p>
      )}

      <div className="mt-5 flex flex-wrap gap-2 [&>*]:flex-auto sm:[&>*]:flex-none">
        <Botao ocupado={acao.ocupado} onClick={() => arquivo.current?.click()}>
          Importar do Word ou .txt
        </Botao>
        <Botao
          tom="secundario"
          onClick={() => aoAbrir({ nome: "", texto: "", origem: "escrito" })}
        >
          Escrever ou colar
        </Botao>
        <input
          ref={arquivo}
          type="file"
          accept=".docx,.txt,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
          className="hidden"
          aria-label="Arquivo do modelo (.docx ou .txt)"
          onChange={importar}
        />
      </div>
      <p className="mt-2 pl-1 text-xs text-suave">
        Word: só .docx (no Word, “Salvar como” → Documento do Word). O arquivo não é salvo: o texto abre para conferir
        antes.
      </p>

      <div className="mt-4 space-y-3">
        <Aviso>{acao.erro}</Aviso>
        {mensagem && <Aviso tom="info">{mensagem}</Aviso>}
      </div>

      <h3 className="divisor mt-6 pt-6 text-lg font-semibold">Modelos da loja</h3>
      {ativos.length === 0 ? (
        <p className="mt-2 text-sm text-suave">Nenhum ainda.</p>
      ) : (
        <ul className="mt-3 space-y-3">
          {ativos.map((m) => (
            <CartaoModelo
              key={m.id}
              m={m}
              tipo={tipo}
              aoEditar={() =>
                aoAbrir({ id: m.id, nome: m.nome, texto: m.texto, origem: m.origem, arquivo_nome: m.arquivo_nome, padrao: m.padrao })
              }
              aoAcao={executar}
              aoExcluir={() => setExcluir(m)}
            />
          ))}
        </ul>
      )}

      {/* o provisório do sistema: sempre disponível, não se edita */}
      <div
        className={`mt-3 rounded-bloco border-[1.5px] border-dashed p-4 sm:p-5 ${
          emUso ? "border-borda" : "border-amarelo-escuro bg-amarelo/10"
        }`}
      >
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-3">
          <div className="min-w-0 flex-1 basis-64">
            <p className="flex flex-wrap items-center gap-2">
              <span className="font-semibold">Provisório do sistema</span>
              <Etiqueta cor="amarelo">Provisório</Etiqueta>
              {!emUso && <Etiqueta cor="verde">Em uso</Etiqueta>}
            </p>
            <p className="mt-1 text-xs text-suave">
              Rascunho para testar o preenchimento; não se edita. Sempre fica disponível para voltar.
            </p>
          </div>
          <div className="flex w-full flex-wrap gap-2 sm:w-auto sm:justify-end">
            <Botao pequeno tom="neutro" aria-expanded={verProvisorio} onClick={() => setVerProvisorio((v) => !v)}>
              {verProvisorio ? "Esconder texto" : "Ver texto"}
            </Botao>
            <Botao
              pequeno
              tom="neutro"
              title="Abre o editor com uma cópia do provisório"
              onClick={() =>
                aoAbrir({ nome: `${tipo.titulo} — a partir do provisório`, texto: tipo.provisorio_texto, origem: "escrito" })
              }
            >
              Começar a partir dele
            </Botao>
            {emUso && (
              <Botao pequeno tom="fantasma" onClick={() => setVoltarProvisorio(true)}>
                Voltar ao provisório
              </Botao>
            )}
          </div>
        </div>
        {verProvisorio && (
          <pre className="mt-4 max-h-96 overflow-y-auto whitespace-pre-wrap break-words rounded-bloco bg-gelo p-4 font-sans text-sm leading-relaxed">
            {tipo.provisorio_texto}
          </pre>
        )}
      </div>

      {arquivados.length > 0 && (
        <details className="group mt-5">
          <Resumo>Arquivados ({arquivados.length})</Resumo>
          <ul className="mt-3 space-y-3">
            {arquivados.map((m) => (
              <CartaoModelo
                key={m.id}
                m={m}
                tipo={tipo}
                aoEditar={() => undefined}
                aoAcao={executar}
                aoExcluir={() => setExcluir(m)}
              />
            ))}
          </ul>
        </details>
      )}

      {excluir && (
        <Confirmar
          titulo="Excluir modelo"
          rotulo="Excluir de vez"
          perigo
          aoFechar={() => setExcluir(null)}
          aoConfirmar={async () => {
            await api(`/configuracoes/modelos/${excluir.id}`, { metodo: "DELETE" });
            await aoMudar();
            setMensagem(`“${excluir.nome}” foi excluído.`);
          }}
        >
          <p>
            Excluir “<b className="font-semibold">{excluir.nome}</b>”? Ele nunca foi usado nos documentos, então pode
            sair da biblioteca. O texto fica no Histórico (Configurações → Histórico), para consultar.
          </p>
        </Confirmar>
      )}
      {voltarProvisorio && (
        <Confirmar
          titulo="Voltar ao provisório"
          rotulo="Usar o provisório"
          aoFechar={() => setVoltarProvisorio(false)}
          aoConfirmar={async () => {
            await api(`/configuracoes/modelos/tipos/${tipo.tipo}/provisorio`, { metodo: "POST" });
            await aoMudar();
            setMensagem("Em uso: o provisório do sistema.");
          }}
        >
          <p>
            {tipo.titulo} volta a sair com o provisório do sistema, com a faixa “MODELO PROVISÓRIO”. Os modelos da loja
            continuam na biblioteca, para usar de novo quando quiser.
          </p>
        </Confirmar>
      )}
    </Cartao>
  );
}

function Conteudo({ loja }: { loja: ValoresLoja }) {
  const { data, error, mutate } = useSWR<BibliotecaModelos>("/configuracoes/modelos", buscar);
  const [tipo, setTipo] = useState<TipoModeloDocumento>("contrato");
  const [rascunho, setRascunho] = useState<Rascunho | null>(null);
  const [inicial, setInicial] = useState<{ nome: string; texto: string }>();
  const [salvo, setSalvo] = useState("");
  // rascunho não salvo desta aba (saiu do editor sem querer): oferece recuperar
  const [guardado, setGuardado] = useState<RascunhoGuardado | null>(() =>
    typeof window === "undefined" ? null : lerRascunhoGuardado(),
  );

  function abrir(r: Rascunho, recuperado?: { nome: string; texto: string }) {
    setSalvo("");
    setInicial(recuperado);
    setRascunho(r);
    window.scrollTo({ top: 0 });
  }

  // #contrato, #notificacao…: o link da emissão abre direto no tipo certo
  useEffect(() => {
    const ler = () => {
      const hash = window.location.hash.slice(1) as TipoModeloDocumento;
      if (TIPOS.includes(hash)) setTipo(hash);
    };
    ler();
    window.addEventListener("hashchange", ler);
    return () => window.removeEventListener("hashchange", ler);
  }, []);

  function escolher(t: TipoModeloDocumento) {
    setTipo(t);
    setSalvo("");
    window.history.replaceState(null, "", `#${t}`);
  }

  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!data) return <Carregando />;
  const atual = data.tipos.find((t) => t.tipo === tipo) ?? data.tipos[0];

  if (rascunho) {
    return (
      <EditorModelo
        key={`${atual.tipo}-${rascunho.id ?? "novo"}`}
        tipo={atual}
        rascunho={rascunho}
        inicial={inicial}
        loja={loja}
        aoSair={() => {
          setRascunho(null);
          setGuardado(lerRascunhoGuardado());
        }}
        aoSalvar={async (_, mensagem) => {
          await mutate();
          setSalvo(mensagem);
          setRascunho(null);
          setGuardado(lerRascunhoGuardado());
          window.scrollTo({ top: 0 });
        }}
      />
    );
  }

  return (
    <>
      <Titulo sobre="Configurações">Modelos de documentos</Titulo>
      <p className="-mt-4 mb-6 max-w-3xl text-sm text-suave lg:-mt-6">
        Os textos dos documentos da venda e da notificação. Cada documento sai com o modelo{" "}
        <b className="font-semibold text-tinta">em uso</b> (sem nenhum, com o provisório do sistema). Guarde quantos
        quiser, troque e volte a um anterior quando quiser; campos como {"{comprador}"} e {"{placa}"} saem preenchidos
        com os dados da venda.
      </p>

      <nav aria-label="Tipo de documento" className="mb-4 flex flex-wrap gap-2">
        {data.tipos.map((t) => (
          <Chip key={t.tipo} ativo={t.tipo === atual.tipo} onClick={() => escolher(t.tipo)}>
            {CURTO[t.tipo]}
            {t.padrao_id === null && (
              <span
                aria-label="(usa o provisório)"
                title="Usa o provisório do sistema"
                className="ml-1.5 inline-block size-2 rounded-full bg-amarelo-escuro"
              />
            )}
          </Chip>
        ))}
      </nav>
      <p className="mb-4 flex items-center gap-2 text-xs text-suave">
        <span aria-hidden className="inline-block size-2 rounded-full bg-amarelo-escuro" /> ainda usa o provisório do
        sistema
      </p>

      {salvo && (
        <div className="mb-4">
          <Aviso tom="info">{salvo}</Aviso>
        </div>
      )}
      {guardado && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-bloco bg-amarelo/30 px-5 py-3.5 text-sm">
          <p className="min-w-0 flex-1 basis-64">
            <b className="font-semibold">Rascunho não salvo:</b> “{guardado.nome || "sem nome"}” (
            {data.tipos.find((t) => t.tipo === guardado.tipo)?.titulo.toLowerCase() ?? guardado.tipo}), de{" "}
            {dataHora(guardado.em)}.
          </p>
          <div className="flex flex-wrap gap-2">
            <Botao
              pequeno
              onClick={() => {
                setTipo(guardado.tipo);
                window.history.replaceState(null, "", `#${guardado.tipo}`);
                abrir(guardado.base, { nome: guardado.nome, texto: guardado.texto });
              }}
            >
              Continuar editando
            </Botao>
            <Botao
              pequeno
              tom="fantasma"
              onClick={() => {
                apagarRascunhoGuardado();
                setGuardado(null);
              }}
            >
              Descartar
            </Botao>
          </div>
        </div>
      )}

      {/* key: trocar de tipo zera a mensagem e o erro do outro */}
      <PainelTipo
        key={atual.tipo}
        tipo={atual}
        aoMudar={() => mutate()}
        aoAbrir={(r) => abrir(r)}
      />
    </>
  );
}

export function Biblioteca({ loja }: { loja: ValoresLoja }) {
  return (
    <Exigir permissao="documentos.modelos">
      <Conteudo loja={loja} />
    </Exigir>
  );
}
