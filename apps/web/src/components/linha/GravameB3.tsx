"use client";

import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import {
  Aviso,
  BOTOES_RODAPE,
  Botao,
  Campo,
  Carregando,
  Etiqueta,
  Modal,
  RODAPE_MODAL,
  useAcao,
} from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { dataHora } from "@/lib/formato";
import type { GravameB3, GravameB3Escolhas, GravameB3Operacao } from "@/lib/tipos";

const OPERACAO: Record<GravameB3Operacao["tipo"], string> = {
  inclusao: "Registro",
  baixa: "Baixa",
  cancelamento: "Cancelamento",
  consulta: "Consulta",
};

/** Caixa de marcar com o mesmo respiro dos campos. */
function Marcar({
  rotulo,
  dica,
  marcado,
  aoMudar,
}: {
  rotulo: string;
  dica?: string;
  marcado: boolean;
  aoMudar: (v: boolean) => void;
}) {
  return (
    <label className="flex min-h-11 cursor-pointer items-start gap-3 pl-1 text-sm">
      <input
        type="checkbox"
        className="mt-0.5 size-5 shrink-0 accent-azul"
        checked={marcado}
        onChange={(e) => aoMudar(e.target.checked)}
      />
      <span>
        <span className="font-semibold">{rotulo}</span>
        {dica && <span className="mt-0.5 block text-xs text-suave">{dica}</span>}
      </span>
    </label>
  );
}

function Previa({ g }: { g: GravameB3 }) {
  if (!g.previa) return null;
  return (
    <div className="grid gap-5 sm:grid-cols-2">
      {g.previa.grupos.map((grupo) => (
        <div key={grupo.titulo} className="rounded-bloco bg-gelo px-5 py-4">
          <h4 className="sobre mb-3 text-suave">{grupo.titulo}</h4>
          <dl className="space-y-2 text-sm">
            {grupo.itens.map((i) => (
              <div key={i.rotulo} className="flex flex-wrap justify-between gap-x-3">
                <dt className="text-suave">{i.rotulo}</dt>
                <dd className="num break-words text-right font-medium">{i.valor}</dd>
              </div>
            ))}
          </dl>
        </div>
      ))}
    </div>
  );
}

/** Formulário do registro: o que a equipe confere ou completa, com a prévia ao lado. */
function Registrar({
  inicial,
  aoFechar,
  aoConcluir,
}: {
  inicial: GravameB3;
  aoFechar: () => void;
  aoConcluir: (g: GravameB3) => void;
}) {
  const [e, setE] = useState<GravameB3Escolhas>(inicial.sugestoes);
  const [g, setG] = useState(inicial);
  const [erroPrevia, setErroPrevia] = useState("");
  const { ocupado, erro, executar } = useAcao();
  const pedido = useRef(0);
  const base = `/linha/vendas/${inicial.venda_id}/gravame/b3`;

  // Refaz a prévia a cada mudança (nada vai para a B3).
  useEffect(() => {
    const n = ++pedido.current;
    const t = setTimeout(() => {
      api<GravameB3>(`${base}/previa`, { metodo: "POST", corpo: e })
        .then((nova) => {
          if (n === pedido.current) {
            setG(nova);
            setErroPrevia("");
          }
        })
        .catch((x) => n === pedido.current && setErroPrevia(mensagemDe(x)));
    }, 350);
    return () => clearTimeout(t);
  }, [base, e]);

  const muda = <K extends keyof GravameB3Escolhas>(k: K, v: GravameB3Escolhas[K]) => setE((a) => ({ ...a, [k]: v }));

  function registrar(ev: React.FormEvent) {
    ev.preventDefault();
    executar(async () => {
      aoConcluir(await api<GravameB3>(`${base}/registrar`, { metodo: "POST", corpo: e }));
      aoFechar();
    });
  }

  const previa = g.previa;
  return (
    <Modal titulo="Registrar gravame na B3" aoFechar={aoFechar} largo>
      <form onSubmit={registrar} className="space-y-6">
        <p className="text-sm text-suave">
          Alienação fiduciária em nome da loja. Confira os dados: eles vão para a B3 e para o Detran
          exatamente como abaixo. A B3 cobra pelo registro.
        </p>
        <div className="grid gap-4 sm:grid-cols-2">
          <Campo
            rotulo="Nº do contrato"
            maxLength={20}
            value={e.numero_contrato ?? ""}
            onChange={(x) => muda("numero_contrato", x.target.value || null)}
            dica="Só letras e números."
          />
          <Campo
            rotulo="Código TOM da cidade do comprador"
            inputMode="numeric"
            maxLength={4}
            value={e.municipio_tom ?? ""}
            onChange={(x) => {
              const d = x.target.value.replace(/\D/g, "");
              muda("municipio_tom", d ? Number(d) : null);
            }}
            dica="Tabela de municípios da Receita (TOM), não o código do IBGE. O sistema lembra o de cada cidade."
          />
          {!e.veiculo_novo && (
            <Campo
              rotulo="UF da placa"
              maxLength={2}
              value={e.uf_placa ?? ""}
              onChange={(x) => muda("uf_placa", x.target.value.toUpperCase() || null)}
            />
          )}
          <div className="space-y-1 sm:col-span-2">
            <Marcar
              rotulo="Veículo 0 km"
              dica="Sem placa nem RENAVAM ainda."
              marcado={e.veiculo_novo}
              aoMudar={(v) => muda("veiculo_novo", v)}
            />
            <Marcar rotulo="Chassi remarcado" marcado={e.remarcado} aoMudar={(v) => muda("remarcado", v)} />
          </div>
        </div>

        <Previa g={g} />

        {previa && previa.faltando.length > 0 && (
          <div className="rounded-bloco bg-vermelho/10 px-5 py-4 text-sm text-vermelho" role="alert">
            <p className="font-semibold">Falta para registrar:</p>
            <ul className="mt-1 list-disc pl-5">
              {previa.faltando.map((f) => (
                <li key={f}>{f}</li>
              ))}
            </ul>
            <p className="mt-2 text-xs">
              Chassi, RENAVAM e ano ficam no cadastro do veículo; endereço, CEP e telefone, no cadastro do cliente.
            </p>
          </div>
        )}
        {previa?.avisos.map((a) => (
          <Aviso key={a} tom="info">
            {a}
          </Aviso>
        ))}
        <Aviso>{erroPrevia}</Aviso>
        <Aviso>{erro}</Aviso>
        <div className={RODAPE_MODAL}>
          <div className={BOTOES_RODAPE}>
            <Botao tom="fantasma" onClick={aoFechar}>
              Voltar
            </Botao>
            <Botao type="submit" ocupado={ocupado} disabled={!g.configurado || !previa?.pronta}>
              Registrar na B3
            </Botao>
          </div>
        </div>
      </form>
    </Modal>
  );
}

type Acao = "baixar" | "cancelar";

const CONFIRMAR: Record<Acao, { titulo: string; texto: string; botao: string }> = {
  baixar: {
    titulo: "Dar baixa na B3",
    texto:
      "A B3 tira a alienação do veículo (o carnê foi quitado). Depois disso o comprador pode transferir sem o gravame da loja. A B3 cobra pela baixa.",
    botao: "Dar baixa",
  },
  cancelar: {
    titulo: "Cancelar na B3",
    texto:
      "Desfaz o registro do gravame (registro errado ou venda desfeita). Só vale até 30 dias do registro e antes de sair o documento do veículo; depois disso, só a baixa.",
    botao: "Cancelar o gravame",
  },
};

/**
 * Gravame da venda parcelada na loja direto na B3: registrar (com prévia), consultar, dar baixa
 * e cancelar. Sem a integração ligada no servidor, mostra o que falta e a prévia.
 */
export function GravameB3Painel({ vendaId, aoMudar }: { vendaId: number; aoMudar: () => void }) {
  const chave = `/linha/vendas/${vendaId}/gravame/b3`;
  const { data: g, error, mutate } = useSWR<GravameB3>(chave, buscar);
  const [registrando, setRegistrando] = useState(false);
  const [confirmando, setConfirmando] = useState<Acao | null>(null);
  const { ocupado, erro, executar } = useAcao();

  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!g) return <Carregando />;

  const concluir = (novo: GravameB3) => {
    mutate(novo, { revalidate: false });
    aoMudar();
  };
  const fazer = (acao: Acao | "consultar") =>
    executar(async () => {
      concluir(await api<GravameB3>(`${chave}/${acao}`, { metodo: "POST" }));
      setConfirmando(null);
    });

  return (
    <div className="rounded-bloco border-[1.5px] border-divisor px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="font-semibold">Na B3</h4>
        <span className="flex flex-wrap items-center gap-2">
          {g.homologacao && <Etiqueta cor="amarelo">Homologação</Etiqueta>}
          {g.situacao_b3 && (
            <Etiqueta cor={g.situacao_b3.startsWith("ATIVO") ? "azul" : "cinza"}>{g.situacao_b3}</Etiqueta>
          )}
        </span>
      </div>

      {!g.configurado && (
        <div className="mt-3 text-sm text-suave">
          <p>
            A integração com a B3 ainda não está ligada no servidor (falta o cadastro da loja na B3: certificado,
            acesso e chave). Enquanto isso, anote o gravame à mão.
          </p>
          {g.falta_configurar.length > 0 && (
            <details className="mt-2">
              <summary className="cursor-pointer text-xs font-semibold">O que falta configurar</summary>
              <p className="mt-1 text-xs">{g.falta_configurar.join(", ")}</p>
            </details>
          )}
        </div>
      )}

      {g.apontamento != null && (
        <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-4 text-sm sm:grid-cols-3">
          {(
            [
              ["Apontamento", String(g.apontamento)],
              ["Situação do veículo", g.detalhe_b3],
              ["Consultado em", g.consultado_em && dataHora(g.consultado_em)],
            ] as const
          ).map(([rotulo, valor]) => (
            <div key={rotulo}>
              <dt className="sobre text-suave">{rotulo}</dt>
              <dd className="num mt-1 break-words">{valor || "—"}</dd>
            </div>
          ))}
        </dl>
      )}

      {g.apontamento == null && g.previa && !g.venda_cancelada && (
        <p className="mt-3 text-sm">
          {g.previa.pronta
            ? "Dados prontos para o registro."
            : `Falta para registrar: ${g.previa.faltando.length} ${g.previa.faltando.length === 1 ? "item" : "itens"}.`}
        </p>
      )}

      {g.apontamento == null && g.situacao !== "sem_gravame" && !g.venda_cancelada && (
        <p className="mt-3 text-sm">
          Gravame anotado como registrado fora do sistema.{" "}
          {g.configurado
            ? "“Consultar na B3” encontra o gravame da loja e passa a acompanhar daqui (a baixa também sai por aqui)."
            : "Com a integração ligada, dá para acompanhar e dar baixa por aqui."}
        </p>
      )}

      {g.mensagem && (
        <div className="mt-3">
          <Aviso tom="info">{g.mensagem}</Aviso>
        </div>
      )}

      <div className="mt-4 flex flex-wrap gap-2">
        {g.apontamento == null && g.previa && !g.venda_cancelada && (
          <Botao pequeno onClick={() => setRegistrando(true)}>
            {g.configurado ? "Registrar na B3" : "Ver o que vai para a B3"}
          </Botao>
        )}
        {g.pode_baixar && (
          <Botao pequeno tom="perigo" onClick={() => setConfirmando("baixar")}>
            Dar baixa na B3
          </Botao>
        )}
        {g.configurado && (
          <Botao pequeno tom="fantasma" ocupado={ocupado && !confirmando} onClick={() => fazer("consultar")}>
            Consultar na B3
          </Botao>
        )}
        {g.pode_cancelar && (
          <Botao pequeno tom="fantasma" onClick={() => setConfirmando("cancelar")}>
            Cancelar na B3
          </Botao>
        )}
      </div>
      {!confirmando && <Aviso>{erro}</Aviso>}

      {g.operacoes.length > 0 && (
        <details className="mt-4 text-sm">
          <summary className="cursor-pointer text-xs font-semibold text-suave">
            Operações na B3 ({g.operacoes.length})
          </summary>
          <ul className="mt-2 space-y-2">
            {g.operacoes.map((o) => (
              <li key={o.id} className="flex flex-wrap items-baseline gap-x-2 text-xs">
                <Etiqueta cor={o.sucesso ? "verde" : "vermelho"}>{OPERACAO[o.tipo]}</Etiqueta>
                <span className="text-suave">
                  {dataHora(o.criado_em)}
                  {o.por ? ` · ${o.por}` : ""}
                  {o.homologacao ? " · homologação" : ""}
                </span>
                <span className="basis-full">
                  {o.mensagem || "—"}
                  {o.codigo != null && !o.sucesso && !o.mensagem?.includes("código") ? ` (código ${o.codigo})` : ""}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}

      {registrando && <Registrar inicial={g} aoFechar={() => setRegistrando(false)} aoConcluir={concluir} />}
      {confirmando && (
        <Modal titulo={CONFIRMAR[confirmando].titulo} aoFechar={() => setConfirmando(null)}>
          <p className="text-sm">{CONFIRMAR[confirmando].texto}</p>
          <p className="mt-3 text-sm text-suave">Apontamento {g.apontamento}.</p>
          <div className="mt-6 space-y-4">
            <Aviso>{erro}</Aviso>
            <div className={BOTOES_RODAPE}>
              <Botao tom="fantasma" onClick={() => setConfirmando(null)}>
                Voltar
              </Botao>
              <Botao tom="perigo" ocupado={ocupado} onClick={() => fazer(confirmando)}>
                {CONFIRMAR[confirmando].botao}
              </Botao>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}
