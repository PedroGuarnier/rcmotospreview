"use client";

/**
 * Ações de um documento emitido (contrato, recibo, termos, notificação): escolher o modelo
 * (só dono e gerente, e só quando a biblioteca tem mais de um), imprimir/salvar em PDF e baixar
 * em Word (.docx) já preenchido, para a loja ajustar algo pontual. O Word sai no navegador
 * (lib/docx.ts).
 *
 * Imprimir ou baixar registra com que modelo o documento saiu (POST …/emissao): a 2ª via abre
 * com o mesmo texto, mesmo que o modelo em uso mude depois.
 */

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef } from "react";
import { usePode } from "@/components/Sessao";
import { Aviso, Botao, CLASSE_CAMPO } from "@/components/ui";
import { api } from "@/lib/api";
import { baixarDocx, gerarDocx } from "@/lib/docx";
import { dataHora } from "@/lib/formato";
import { montarDocumento } from "@/lib/modeloTexto";
import type { EmissaoDocumento, OpcaoModelo } from "@/lib/tipos";

const PROVISORIO = "provisorio";

/** Valor do seletor: o id do modelo, ou "provisorio" (o do sistema). */
function chave(id: number | null): string {
  return id === null ? PROVISORIO : String(id);
}

/** Seletor "Modelo": só para quem gerencia os modelos (dono e gerente) e só com mais de uma
 * opção; os outros perfis emitem sempre com o modelo em uso. Trocar recarrega com ?modelo_id=
 * ou ?provisorio=true (o padrão = sem nada, como no link de fora). */
export function SeletorModelo({ opcoes, atual }: { opcoes: OpcaoModelo[]; atual: number | null }) {
  const router = useRouter();
  const caminho = usePathname();
  const busca = useSearchParams();
  const pode = usePode();
  if (opcoes.length < 2 || !pode("documentos.modelos")) return null;

  function escolher(valor: string) {
    const params = new URLSearchParams(busca.toString());
    params.delete("modelo_id");
    params.delete("provisorio");
    const opcao = opcoes.find((o) => chave(o.id) === valor);
    if (opcao) {
      if (opcao.id === null) params.set("provisorio", "true");
      else params.set("modelo_id", String(opcao.id));
    }
    const consulta = params.toString();
    router.replace(consulta ? `${caminho}?${consulta}` : caminho, { scroll: false });
  }

  return (
    <label className="flex min-w-0 flex-1 flex-col gap-1.5 sm:max-w-sm">
      <span className="pl-1 text-sm font-semibold">Modelo</span>
      <select
        value={chave(atual)}
        onChange={(e) => escolher(e.target.value)}
        className={`${CLASSE_CAMPO} seta-selecao truncate pr-11`}
      >
        {opcoes.map((o) => (
          <option key={chave(o.id)} value={chave(o.id)}>
            {o.nome}
            {o.padrao ? " (em uso)" : ""}
            {o.provisorio && o.id !== null ? " — provisório" : ""}
            {o.arquivado ? " — arquivado (da última via)" : ""}
          </option>
        ))}
      </select>
    </label>
  );
}

/** "Última via emitida em … com “X”; o modelo em uso hoje é “Y”." */
export function AvisoEmissao({
  emitido,
  usaEmitido,
  emUso,
  difere,
  modeloNome,
}: {
  emitido: EmissaoDocumento | null;
  usaEmitido: boolean;
  emUso: string;
  difere: boolean;
  modeloNome: string;
}) {
  if (!emitido) {
    if (!difere) return null;
    return <Aviso tom="info">Saindo com “{modeloNome}”, que não é o modelo em uso (“{emUso}”).</Aviso>;
  }
  const quando = `${dataHora(emitido.emitido_em)}${emitido.emitido_por ? ` por ${emitido.emitido_por}` : ""}`;
  if (usaEmitido) {
    return (
      <Aviso tom="info">
        Última via emitida em {quando} com “{emitido.modelo_nome}”: a 2ª via sai com o mesmo texto.
        {difere && ` O modelo em uso hoje é “${emUso}”.`}
      </Aviso>
    );
  }
  return (
    <Aviso tom="info">
      Atenção: a última via (emitida em {quando}) saiu com “{emitido.modelo_nome}”. Esta tela mostra “{modeloNome}”;
      imprimir ou baixar registra este como a nova via.
    </Aviso>
  );
}

/** Imprimir/PDF (principal) e Baixar em Word. `emissao`: o endereço que registra a via (POST). */
export function AcoesDocumento({
  modelo,
  valores,
  variaveis,
  titulo,
  compacto,
  emissao,
  aoEmitir,
}: {
  modelo: string;
  valores: Record<string, string | null>;
  variaveis: Record<string, string>;
  /** título e nome do arquivo ("Contrato de compra e venda — venda nº 12") */
  titulo: string;
  compacto?: boolean;
  /** POST que registra com que modelo saiu (com o ?modelo_id= da tela, se houver) */
  emissao?: string;
  /** depois de registrar (para a tela recarregar o aviso da última via) */
  aoEmitir?: () => void;
}) {
  // Ctrl+P também imprime: registra pelo evento do navegador, uma vez por impressão
  const registrando = useRef(false);
  const registrar = useCallback(async () => {
    if (!emissao || registrando.current) return;
    registrando.current = true;
    try {
      await api(emissao, { metodo: "POST" });
      aoEmitir?.();
    } catch {
      // não registrar a via não impede imprimir
    } finally {
      registrando.current = false;
    }
  }, [emissao, aoEmitir]);
  useEffect(() => {
    const antes = () => void registrar();
    window.addEventListener("beforeprint", antes);
    return () => window.removeEventListener("beforeprint", antes);
  }, [registrar]);

  function baixar() {
    void registrar();
    baixarDocx(gerarDocx(montarDocumento(modelo, valores, variaveis), { titulo, compacto }), titulo);
  }
  return (
    <div className="flex flex-wrap gap-2 [&>*]:flex-auto sm:[&>*]:flex-none">
      <Botao tom="secundario" onClick={baixar}>
        Baixar em Word (.docx)
      </Botao>
      <Botao onClick={() => window.print()}>Imprimir / Salvar em PDF</Botao>
    </div>
  );
}
