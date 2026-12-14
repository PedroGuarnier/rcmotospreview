"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { Aviso, BOTOES_RODAPE, Botao, Cartao, Modal, RODAPE_MODAL, classeBotao, useAcao } from "@/components/ui";
import { api } from "@/lib/api";
import { numero } from "@/lib/formato";
import type { BndvResumo } from "@/lib/tipos";

/** Importação das planilhas do BNDV (sistema anterior): dentro de Clientes, só para o dono. */
function quantos(n: number, um: string, varios: string) {
  return `${numero(n)} ${n === 1 ? um : varios}`;
}

/** As contagens da prévia (ou do que foi gravado). Só números: nada pessoal na tela. */
function Resumo({ r }: { r: BndvResumo }) {
  const linhas: [string, number][] = [
    ["Clientes novos", r.clientes_novos],
    ["Clientes que já estão aqui e ganham dados que faltavam", r.clientes_completados],
    ["Clientes que já estão aqui, sem nada a completar", r.clientes_iguais],
    ["Compras anteriores (histórico, sem valores)", r.compras_novas],
    ["Compras que já tinham sido importadas", r.compras_ja_importadas],
    ["Veículos do estoque do BNDV para conferir", r.estoque_para_conferir],
    ["Veículos do estoque com a placa já no sistema (ligados sozinhos)", r.estoque_ja_no_sistema],
    ["Veículos do estoque já importados antes", r.estoque_ja_importado],
  ];
  if (r.compras_ligadas_asaas > 0) linhas.push(["Compras ligadas a carnês do Asaas", r.compras_ligadas_asaas]);
  return (
    <div className="space-y-4">
      <p className="text-sm text-suave">Abas lidas: {r.abas.join(" · ")}</p>
      <dl className="divide-y divide-linha rounded-bloco border border-linha">
        {linhas.map(([rotulo, n]) => (
          <div key={rotulo} className="flex items-baseline justify-between gap-4 px-4 py-2.5">
            <dt className="text-sm">{rotulo}</dt>
            <dd className="font-semibold tabular-nums">{numero(n)}</dd>
          </div>
        ))}
      </dl>
      {r.clientes_sem_documento > 0 && (
        <Aviso tom="info">
          {quantos(r.clientes_sem_documento, "cliente está", "clientes estão")} no BNDV com CPF/CNPJ inválido: entra
          sem o documento (dá para completar depois na ficha).
        </Aviso>
      )}
      {r.compras_sem_cliente > 0 && (
        <Aviso tom="info">
          {quantos(r.compras_sem_cliente, "compra não achou", "compras não acharam")} o cliente pelo nome do comprador
          (sem cadastro ou nome repetido): fica guardada com o nome, sem ligar a uma ficha.
        </Aviso>
      )}
      {r.avisos.map((a) => (
        <Aviso key={a} tom="info">
          {a}
        </Aviso>
      ))}
    </div>
  );
}

export function ImportarBndv({ conferir }: { conferir: boolean }) {
  const entrada = useRef<HTMLInputElement>(null);
  const [arquivos, setArquivos] = useState<File[]>([]);
  const [previa, setPrevia] = useState<BndvResumo | null>(null);
  const [feito, setFeito] = useState<BndvResumo | null>(null);
  const [confirmar, setConfirmar] = useState(false);
  const { ocupado, erro, executar, limparErro } = useAcao();

  function escolher(lista: FileList | null) {
    setArquivos(Array.from(lista ?? []));
    setPrevia(null);
    setFeito(null);
    limparErro();
  }

  return (
    <Cartao className="p-5 sm:p-8">
      <p className="mb-5 max-w-2xl text-suave">
        Envie as planilhas exportadas do BNDV (a de clientes e a de veículos, juntas ou uma de cada vez). Antes de
        gravar, o sistema mostra o que vai entrar. Pode importar de novo com planilhas mais novas: o que já entrou não
        se repete e nenhum dado já cadastrado aqui é trocado. As planilhas não ficam guardadas no servidor.
      </p>
      <input
        ref={entrada}
        type="file"
        multiple
        accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        className="sr-only"
        onChange={(e) => escolher(e.target.files)}
      />
      <div className="flex flex-wrap items-center gap-3">
        <Botao tom="secundario" onClick={() => entrada.current?.click()}>
          {arquivos.length ? "Trocar planilhas" : "Escolher planilhas (.xlsx)"}
        </Botao>
        {arquivos.length > 0 && !feito && (
          <Botao
            ocupado={ocupado && !confirmar}
            onClick={() =>
              executar(async () => setPrevia(await api<BndvResumo>("/bndv/previa", { arquivos })))
            }
          >
            Ver o que vai entrar
          </Botao>
        )}
      </div>
      {arquivos.length > 0 && (
        <ul className="mt-3 text-sm text-suave">
          {arquivos.map((a) => (
            <li key={a.name}>{a.name}</li>
          ))}
        </ul>
      )}
      {erro && !confirmar && (
        <div className="mt-4">
          <Aviso>{erro}</Aviso>
        </div>
      )}

      {previa && !feito && (
        <div className="mt-6 space-y-5">
          <Resumo r={previa} />
          <Botao onClick={() => setConfirmar(true)}>Importar</Botao>
        </div>
      )}

      {feito && (
        <div className="mt-6 space-y-5">
          <Aviso tom="info">Importado. Tudo ficou no Histórico com o seu nome.</Aviso>
          <Resumo r={feito} />
          {conferir && feito.estoque_para_conferir > 0 && (
            <Link href="/estoque/conferir" className={classeBotao("primario")}>
              Conferir os veículos no Estoque
            </Link>
          )}
        </div>
      )}

      {confirmar && previa && (
        <Modal titulo="Importar do BNDV?" aoFechar={() => !ocupado && setConfirmar(false)}>
          <p className="mb-3">
            Entram {quantos(previa.clientes_novos, "cliente novo", "clientes novos")},{" "}
            {quantos(previa.compras_novas, "compra anterior", "compras anteriores")} no histórico dos clientes e{" "}
            {quantos(previa.estoque_para_conferir, "veículo", "veículos")} do estoque de lá para conferir.
          </p>
          <p className="mb-6 text-sm text-suave">
            As compras anteriores não têm valores: não entram em faturamento, lucro, comissões nem no painel. Nada vai
            para o estoque sem alguém conferir.
          </p>
          {erro && (
            <div className="mb-4">
              <Aviso>{erro}</Aviso>
            </div>
          )}
          <div className={`${RODAPE_MODAL} ${BOTOES_RODAPE}`}>
            <Botao tom="secundario" disabled={ocupado} onClick={() => setConfirmar(false)}>
              Voltar
            </Botao>
            <Botao
              ocupado={ocupado}
              onClick={async () => {
                const ok = await executar(async () =>
                  setFeito(await api<BndvResumo>("/bndv/importar", { arquivos })),
                );
                if (ok) setConfirmar(false);
              }}
            >
              Importar
            </Botao>
          </div>
        </Modal>
      )}
    </Cartao>
  );
}

