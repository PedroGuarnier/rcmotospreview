"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import useSWR from "swr";
import { Exigir, usePode } from "@/components/Sessao";
import {
  Aviso,
  BOTOES_RODAPE,
  Botao,
  Carregando,
  Cartao,
  Chip,
  Etiqueta,
  Modal,
  RODAPE_MODAL,
  Selecao,
  Titulo,
  Vazio,
  useAcao,
} from "@/components/ui";
import { api, buscar } from "@/lib/api";
import { data, numero, placa } from "@/lib/formato";
import type { BndvResumo, DecisaoEstoqueBndv, EstoqueBndvOut, ItemEstoqueBndv } from "@/lib/tipos";

const TITULO_SECAO = "titulo-display mb-4 text-2xl sm:text-[28px]";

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

function Importar({ aoImportar }: { aoImportar: () => void }) {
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
      <h2 className={TITULO_SECAO}>Importar as planilhas</h2>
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
                if (ok) {
                  setConfirmar(false);
                  aoImportar();
                }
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

const DECISAO: Record<DecisaoEstoqueBndv, { rotulo: string; cor: "amarelo" | "verde" | "azul" | "cinza" }> = {
  pendente: { rotulo: "Para conferir", cor: "amarelo" },
  ligado: { rotulo: "Ligado ao estoque", cor: "verde" },
  cadastrado: { rotulo: "Cadastrado", cor: "azul" },
  ignorado: { rotulo: "Ignorado", cor: "cinza" },
};

type Filtro = "pendente" | "conferidos" | "todos";

function ItemConferir({
  item,
  lista,
  aoMudar,
}: {
  item: ItemEstoqueBndv;
  lista: EstoqueBndvOut;
  aoMudar: () => void;
}) {
  const sugestao = lista.candidatos.find((c) => c.id === item.sugestao_id);
  const opcoes = [
    { valor: "", rotulo: "Escolha o veículo do sistema…" },
    ...(sugestao ? [{ valor: String(sugestao.id), rotulo: `${sugestao.descricao} (parece ser)` }] : []),
    ...lista.candidatos
      .filter((c) => c.id !== item.sugestao_id)
      .map((c) => ({ valor: String(c.id), rotulo: c.descricao })),
  ];
  const [escolhido, setEscolhido] = useState(sugestao ? String(sugestao.id) : "");
  const [cadastrar, setCadastrar] = useState(false);
  const { ocupado, erro, executar } = useAcao();
  const decisao = DECISAO[item.decisao];

  async function fazer(acao: string, corpo?: unknown) {
    const ok = await executar(() => api(`/bndv/estoque/${item.id}/${acao}`, { metodo: "POST", corpo }));
    if (ok) {
      setCadastrar(false);
      aoMudar();
    }
  }

  return (
    <li className="superficie p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-semibold">{item.veiculo}</p>
          <p className="text-sm text-suave">
            Placa {placa(item.placa)} · {item.em_compra ? "em compra" : "em estoque"} no BNDV desde{" "}
            {data(item.data_entrada)}
          </p>
        </div>
        <Etiqueta cor={decisao.cor}>{decisao.rotulo}</Etiqueta>
      </div>

      {item.decisao === "pendente" ? (
        <div className="mt-4 space-y-3">
          {lista.candidatos.length > 0 && (
            <div className="flex flex-wrap items-end gap-2">
              <Selecao
                rotulo="É um destes do sistema?"
                valor={escolhido}
                aoMudar={setEscolhido}
                opcoes={opcoes}
                className="min-w-0 flex-1 basis-64"
              />
              <Botao
                disabled={!escolhido}
                ocupado={ocupado && !cadastrar}
                onClick={() => fazer("ligar", { veiculo_id: Number(escolhido) })}
              >
                É este
              </Botao>
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <Botao tom="secundario" pequeno disabled={ocupado} onClick={() => setCadastrar(true)}>
              Não está aqui: cadastrar
            </Botao>
            <Botao tom="secundario" pequeno disabled={ocupado} onClick={() => fazer("ignorar")}>
              Ignorar
            </Botao>
          </div>
        </div>
      ) : (
        <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
          {item.veiculo_id && (
            <Link href={`/estoque/${item.veiculo_id}`} className="font-medium text-azul underline">
              {item.veiculo_descricao ?? "Abrir o veículo"}
            </Link>
          )}
          {item.decisao === "ignorado" && (
            <Botao tom="secundario" pequeno ocupado={ocupado} onClick={() => fazer("reabrir")}>
              Voltar para conferir
            </Botao>
          )}
        </div>
      )}
      {erro && !cadastrar && (
        <div className="mt-3">
          <Aviso>{erro}</Aviso>
        </div>
      )}

      {cadastrar && (
        <Modal titulo="Cadastrar no estoque?" aoFechar={() => !ocupado && setCadastrar(false)}>
          <p className="mb-3">
            Entra como {item.tipo === "carro" ? "carro" : "moto"} <strong>{item.marca}</strong>{" "}
            <strong>{item.modelo}</strong>, placa {placa(item.placa)}, em “{item.em_compra ? "compra" : "preparação"}”.
          </p>
          <p className="mb-6 text-sm text-suave">
            Sem valores, ano, cor nem km: complete na ficha do veículo. Ele só aparece no site quando alguém passar para
            “à venda”.
          </p>
          {erro && (
            <div className="mb-4">
              <Aviso>{erro}</Aviso>
            </div>
          )}
          <div className={`${RODAPE_MODAL} ${BOTOES_RODAPE}`}>
            <Botao tom="secundario" disabled={ocupado} onClick={() => setCadastrar(false)}>
              Voltar
            </Botao>
            <Botao ocupado={ocupado} onClick={() => fazer("cadastrar")}>
              Cadastrar
            </Botao>
          </div>
        </Modal>
      )}
    </li>
  );
}

function Conferir({ lista, aoMudar }: { lista: EstoqueBndvOut | undefined; aoMudar: () => void }) {
  const [filtro, setFiltro] = useState<Filtro>("pendente");
  if (!lista) return <Carregando />;
  const pendentes = lista.itens.filter((i) => i.decisao === "pendente").length;
  const itens = lista.itens.filter((i) =>
    filtro === "todos" ? true : filtro === "pendente" ? i.decisao === "pendente" : i.decisao !== "pendente",
  );
  return (
    <section>
      <h2 className={TITULO_SECAO}>Estoque do BNDV para conferir</h2>
      <p className="mb-5 max-w-2xl text-suave">
        Os veículos que o BNDV dava como em estoque ou em compra. Para cada um: se já está cadastrado aqui, escolha qual
        é (ele ganha a placa); se não está, cadastre; se não está mais na loja, ignore. Nada muda sem alguém confirmar.
      </p>
      {lista.itens.length > 0 && (
        <div className="mb-4 flex flex-wrap gap-2">
          <Chip ativo={filtro === "pendente"} onClick={() => setFiltro("pendente")}>
            Para conferir ({numero(pendentes)})
          </Chip>
          <Chip ativo={filtro === "conferidos"} onClick={() => setFiltro("conferidos")}>
            Conferidos ({numero(lista.itens.length - pendentes)})
          </Chip>
          <Chip ativo={filtro === "todos"} onClick={() => setFiltro("todos")}>
            Todos
          </Chip>
        </div>
      )}
      {lista.itens.length === 0 ? (
        <Vazio>Nenhum veículo do BNDV importado ainda.</Vazio>
      ) : itens.length === 0 ? (
        <Vazio>{filtro === "pendente" ? "Tudo conferido." : "Nada aqui."}</Vazio>
      ) : (
        <ul className="space-y-3">
          {itens.map((item) => (
            <ItemConferir key={`${item.id}-${item.decisao}`} item={item} lista={lista} aoMudar={aoMudar} />
          ))}
        </ul>
      )}
    </section>
  );
}

function Pagina() {
  const pode = usePode();
  const confere = pode("estoque.editar");
  const { data: lista, mutate } = useSWR<EstoqueBndvOut>(confere ? "/bndv/estoque" : null, buscar);
  return (
    <>
      <Titulo sobre="Sistema anterior">Dados do BNDV</Titulo>
      <div className="space-y-10">
        {pode("bndv.importar") && <Importar aoImportar={() => mutate()} />}
        {confere && <Conferir lista={lista} aoMudar={() => mutate()} />}
      </div>
    </>
  );
}

export default function PaginaBndv() {
  return (
    <Exigir permissao={["bndv.importar", "estoque.editar"]}>
      <Pagina />
    </Exigir>
  );
}
