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
      className={`grid size-10 shrink-0 place-items-center rounded-xl text-[11px] font-bold uppercase ${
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
    <Cartao className="p-5 sm:p-6">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-bold">
          {titulo}
          {data && data.length > 0 && <span className="text-suave"> ({data.length})</span>}
        </h2>
        {podeEditar && !abrindo && (
          <Botao tom="neutro" pequeno onClick={() => setAbrindo(true)}>
            + Anexar documento
          </Botao>
        )}
      </div>
      <p className="mb-4 text-xs text-suave">Privados: só a equipe com acesso vê. Nunca aparecem no site.</p>

      {abrindo && (
        <div className="mb-4 space-y-3 rounded-xl bg-gelo p-4">
          <div className="grid gap-3 sm:grid-cols-2">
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
      <Aviso>{envio.erro}</Aviso>

      {error ? (
        <Aviso>{mensagemDe(error)}</Aviso>
      ) : !data ? (
        <Carregando />
      ) : data.length === 0 ? (
        <p className="text-sm text-suave">Nenhum documento anexado.</p>
      ) : (
        <ul className="divide-y divide-borda">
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
                  {doc.descricao && <span className="font-normal text-suave"> · {doc.descricao}</span>}
                </a>
                <p className="truncate text-xs text-suave">
                  {doc.nome_original} · {tamanhoArquivo(doc.tamanho)} · {dataHora(doc.criado_em)}
                  {doc.enviado_por && ` · ${doc.enviado_por}`}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-1">
                <a
                  href={`/api${doc.url}?baixar=1`}
                  aria-label={`Baixar ${doc.nome_original}`}
                  className="grid size-9 place-items-center rounded-full text-suave hover:bg-azul/10 hover:text-azul"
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
                    className="grid size-9 place-items-center rounded-full text-xl text-suave hover:bg-vermelho/10 hover:text-vermelho"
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
