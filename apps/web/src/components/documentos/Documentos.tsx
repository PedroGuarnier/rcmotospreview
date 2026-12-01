"use client";

/**
 * Documentos anexados ao veículo (CRLV, nota/recibo de compra, vistoria) ou ao cliente (CNH/RG,
 * comprovante de residência, contrato assinado). Privados: abrem e baixam pela API com login
 * (/api/documentos/{id}/arquivo), nunca pela pasta pública das fotos.
 */

import { useRef, useState } from "react";
import useSWR from "swr";
import { Aviso, Botao, Campo, Carregando, Cartao, Selecao, useAcao } from "@/components/ui";
import { ErroApi, api, buscar, mensagemDe } from "@/lib/api";
import { dataHora } from "@/lib/formato";
import {
  DOCUMENTOS_DO_CLIENTE,
  DOCUMENTOS_DO_VEICULO,
  DOCUMENTO_ACEITA,
  DOCUMENTO_MAX_MB,
  TIPO_DOCUMENTO,
  tamanhoArquivo,
} from "@/lib/relacionamento";
import type { Documento, TipoDocumento } from "@/lib/tipos";

function IconeArquivo({ formato }: { formato: Documento["formato"] }) {
  return (
    <span
      aria-hidden
      className={`grid size-11 shrink-0 place-items-center rounded-full text-[11px] font-semibold uppercase ${
        formato === "pdf" ? "bg-vermelho/10 text-vermelho" : "bg-azul/10 text-azul"
      }`}
    >
      {formato}
    </span>
  );
}

export function Documentos({
  dono,
  id,
  podeEditar,
  titulo = "Documentos",
}: {
  dono: "veiculos" | "clientes";
  id: number;
  podeEditar: boolean;
  titulo?: string;
}) {
  const caminho = `/${dono}/${id}/documentos`;
  const { data, error, mutate } = useSWR<Documento[]>(caminho, buscar);
  const tipos = dono === "veiculos" ? DOCUMENTOS_DO_VEICULO : DOCUMENTOS_DO_CLIENTE;
  const [tipo, setTipo] = useState<TipoDocumento>(tipos[0]);
  const [descricao, setDescricao] = useState("");
  const [abrindo, setAbrindo] = useState(false);
  const entrada = useRef<HTMLInputElement>(null);
  const envio = useAcao();

  function enviar(arquivos: FileList | null) {
    const arquivo = arquivos?.[0];
    if (!arquivo) return;
    envio
      .executar(async () => {
        if (arquivo.size > DOCUMENTO_MAX_MB * 1024 * 1024) {
          throw new Error(`Arquivo muito grande (máx. ${DOCUMENTO_MAX_MB} MB).`);
        }
        const consulta = new URLSearchParams({ tipo });
        if (descricao.trim()) consulta.set("descricao", descricao.trim());
        const lista = await api<Documento[]>(`${caminho}?${consulta}`, { arquivo });
        await mutate(lista, { revalidate: false });
        setDescricao("");
        setAbrindo(false);
      })
      .finally(() => {
        if (entrada.current) entrada.current.value = "";
      });
  }

  async function excluir(doc: Documento) {
    if (!confirm(`Excluir o documento “${doc.nome_original}”? O arquivo é apagado.`)) return;
    await envio.executar(async () => {
      await api(`/documentos/${doc.id}`, { metodo: "DELETE" });
      await mutate();
    });
  }

  const semAcesso = error instanceof ErroApi && error.status === 403;
  if (semAcesso) return null;

  return (
    <Cartao className="pad-cartao">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
        <h2 className="titulo-display text-[26px] sm:text-[28px]">
          {titulo}
          {data && data.length > 0 && <span className="text-suave"> ({data.length})</span>}
        </h2>
        {podeEditar && !abrindo && (
          <Botao tom="neutro" pequeno onClick={() => setAbrindo(true)}>
            + Anexar documento
          </Botao>
        )}
      </div>
      <p className="mb-5 text-sm text-suave">Privados: só a equipe com acesso vê. Nunca aparecem no site.</p>

      {abrindo && (
        <div className="mb-5 space-y-4 rounded-bloco bg-gelo p-4 sm:p-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <Selecao
              rotulo="Tipo"
              valor={tipo}
              aoMudar={setTipo}
              opcoes={tipos.map((t) => ({ valor: t, rotulo: TIPO_DOCUMENTO[t] }))}
            />
            <Campo
              rotulo="Descrição (opcional)"
              maxLength={200}
              placeholder={tipo === "outro" ? "Ex.: laudo cautelar" : ""}
              value={descricao}
              onChange={(e) => setDescricao(e.target.value)}
            />
          </div>
          <input
            ref={entrada}
            type="file"
            accept={DOCUMENTO_ACEITA}
            hidden
            onChange={(e) => enviar(e.target.files)}
          />
          <div className="flex flex-wrap items-center gap-2">
            <Botao pequeno ocupado={envio.ocupado} onClick={() => entrada.current?.click()}>
              Escolher arquivo
            </Botao>
            <Botao tom="fantasma" pequeno onClick={() => setAbrindo(false)}>
              Cancelar
            </Botao>
            <span className="text-xs text-suave">PDF, JPG ou PNG, até {DOCUMENTO_MAX_MB} MB.</span>
          </div>
        </div>
      )}
      <div className="mb-4 empty:hidden">
        <Aviso>{envio.erro}</Aviso>
      </div>

      {error ? (
        <Aviso>{mensagemDe(error)}</Aviso>
      ) : !data ? (
        <Carregando />
      ) : data.length === 0 ? (
        <p className="text-sm text-suave">Nenhum documento anexado.</p>
      ) : (
        <ul className="lista-pontilhada">
          {data.map((doc) => (
            <li key={doc.id} className="flex items-center gap-3 py-3">
              <IconeArquivo formato={doc.formato} />
              <div className="min-w-0 flex-1">
                <a
                  href={`/api${doc.url}`}
                  target="_blank"
                  rel="noopener"
                  className="block truncate text-[15px] font-semibold hover:text-azul hover:underline"
                >
                  {TIPO_DOCUMENTO[doc.tipo]}
                  {doc.descricao && <span className="font-medium text-suave"> · {doc.descricao}</span>}
                </a>
                <p className="mt-0.5 truncate text-xs text-suave">
                  {doc.nome_original} · {tamanhoArquivo(doc.tamanho)} · {dataHora(doc.criado_em)}
                  {doc.enviado_por && ` · ${doc.enviado_por}`}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-1">
                <a
                  href={`/api${doc.url}?baixar=1`}
                  aria-label={`Baixar ${doc.nome_original}`}
                  className="grid size-11 place-items-center rounded-full text-suave hover:bg-azul/10 hover:text-azul lg:size-9"
                >
                  <svg aria-hidden viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M12 4v11m0 0-4.5-4.5M12 15l4.5-4.5M5 20h14" />
                  </svg>
                </a>
                {podeEditar && (
                  <button
                    type="button"
                    aria-label={`Excluir ${doc.nome_original}`}
                    disabled={envio.ocupado}
                    onClick={() => excluir(doc)}
                    className="grid size-11 place-items-center rounded-full text-xl text-suave hover:bg-vermelho/10 hover:text-vermelho lg:size-9"
                  >
                    ×
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </Cartao>
  );
}
