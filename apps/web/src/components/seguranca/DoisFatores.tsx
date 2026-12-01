"use client";

import { useCallback, useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { TITULO_SECAO } from "@/components/gestao/visual";
import { Aviso, Botao, Campo, Carregando, Cartao, Etiqueta, Modal, classeBotao, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { data } from "@/lib/formato";
import type { AtivacaoDoisFatores, CodigosRecuperacao, DoisFatores as Status } from "@/lib/tipos";

/** Atualiza tudo que depende das duas etapas (status, /auth/eu e a lista de aparelhos). */
function useRecarregar() {
  const { mutate } = useSWRConfig();
  return useCallback(
    () => Promise.all([mutate("/auth/dois-fatores"), mutate("/auth/eu"), mutate("/auth/sessoes")]),
    [mutate],
  );
}

function CampoCodigo({ valor, aoMudar }: { valor: string; aoMudar: (v: string) => void }) {
  return (
    <Campo
      rotulo="Código do aplicativo"
      inputMode="numeric"
      autoComplete="one-time-code"
      required
      placeholder="000000"
      maxLength={7}
      value={valor}
      onChange={(e) => aoMudar(e.target.value.replace(/[^\d ]/g, ""))}
      className="num"
    />
  );
}

/** Lista dos códigos de recuperação, mostrada uma vez, com copiar e baixar. */
function ListaCodigos({ codigos, aoConcluir }: { codigos: string[]; aoConcluir: () => void }) {
  const [guardei, setGuardei] = useState(false);
  const [copiado, setCopiado] = useState(false);
  const texto = [
    "RC Motos Digital — códigos de recuperação da verificação em duas etapas",
    "Cada código vale uma vez. Guarde em lugar seguro, longe do celular.",
    "",
    ...codigos,
  ].join("\n");

  async function copiar() {
    try {
      await navigator.clipboard.writeText(texto);
      setCopiado(true);
    } catch {
      setCopiado(false);
    }
  }

  function baixar() {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([texto], { type: "text/plain;charset=utf-8" }));
    link.download = "rcmotos-codigos-de-recuperacao.txt";
    link.click();
    URL.revokeObjectURL(link.href);
  }

  return (
    <div className="space-y-4">
      <p className="text-sm">
        Guarde estes códigos <b>agora</b>: eles não aparecem de novo. Se o celular sumir, cada um
        deles entra no lugar do código do aplicativo, <b>uma vez só</b>.
      </p>
      <ol className="grid grid-cols-2 gap-2 rounded-bloco bg-gelo p-4 font-placa text-[15px] tracking-wider sm:p-5">
        {codigos.map((c) => (
          <li key={c} className="text-center">
            {c}
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap gap-2">
        <Botao tom="neutro" pequeno onClick={copiar}>
          {copiado ? "Copiados" : "Copiar"}
        </Botao>
        <Botao tom="neutro" pequeno onClick={baixar}>
          Baixar (.txt)
        </Botao>
      </div>
      <label className="flex items-start gap-2.5 py-1 text-sm">
        <input
          type="checkbox"
          checked={guardei}
          onChange={(e) => setGuardei(e.target.checked)}
          className="mt-0.5 size-4 accent-azul"
        />
        <span>Guardei os códigos em lugar seguro (papel, cofre de senhas ou e-mail da loja).</span>
      </label>
      <Botao className="w-full" disabled={!guardei} onClick={aoConcluir}>
        Concluir
      </Botao>
    </div>
  );
}

/** Passo a passo da ativação: senha → QR code → código → códigos de recuperação. */
function Ativar({ aoFechar }: { aoFechar: () => void }) {
  const recarregar = useRecarregar();
  const [senha, setSenha] = useState("");
  const [ativacao, setAtivacao] = useState<AtivacaoDoisFatores | null>(null);
  const [codigo, setCodigo] = useState("");
  const [codigos, setCodigos] = useState<string[] | null>(null);
  const [copiada, setCopiada] = useState(false);
  const acao = useAcao();

  function iniciar(e: React.FormEvent) {
    e.preventDefault();
    acao.executar(async () => {
      setAtivacao(await api<AtivacaoDoisFatores>("/auth/dois-fatores/iniciar", { corpo: { senha } }));
      setSenha("");
    });
  }

  function confirmar(e: React.FormEvent) {
    e.preventDefault();
    acao.executar(async () => {
      const r = await api<CodigosRecuperacao>("/auth/dois-fatores/confirmar", { corpo: { codigo } });
      setCodigos(r.codigos);
      await recarregar();
    });
  }

  async function copiarChave() {
    if (!ativacao) return;
    try {
      await navigator.clipboard.writeText(ativacao.segredo_legivel.replace(/ /g, ""));
      setCopiada(true);
    } catch {
      setCopiada(false);
    }
  }

  return (
    <Modal titulo="Ativar duas etapas" aoFechar={aoFechar} fixo={codigos !== null}>
      {codigos ? (
        <>
          <Aviso tom="info">Verificação em duas etapas ativada. Os outros aparelhos foram desconectados.</Aviso>
          <div className="mt-4">
            <ListaCodigos codigos={codigos} aoConcluir={aoFechar} />
          </div>
        </>
      ) : !ativacao ? (
        <form onSubmit={iniciar} className="space-y-4">
          <p className="text-sm text-suave">
            Você vai precisar de um aplicativo autenticador no celular: Google Authenticator,
            Microsoft Authenticator ou Authy (gratuitos). Para começar, confirme a sua senha.
          </p>
          <Campo
            rotulo="Sua senha"
            type="password"
            autoComplete="current-password"
            required
            autoFocus
            value={senha}
            onChange={(e) => setSenha(e.target.value)}
          />
          <Aviso>{acao.erro}</Aviso>
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <Botao tom="neutro" onClick={aoFechar}>
              Cancelar
            </Botao>
            <Botao type="submit" ocupado={acao.ocupado}>
              Continuar
            </Botao>
          </div>
        </form>
      ) : (
        <form onSubmit={confirmar} className="space-y-4">
          <ol className="list-decimal space-y-1 pl-5 text-sm">
            <li>No aplicativo, toque em adicionar (+) e escolha ler QR code.</li>
            <li>Aponte a câmera para o código abaixo.</li>
            <li>Digite o código de 6 dígitos que aparecer para a RC Motos.</li>
          </ol>
          <div className="flex flex-col items-center gap-3 sm:flex-row sm:items-start">
            {/* eslint-disable-next-line @next/next/no-img-element -- SVG gerado pela API, sem otimização */}
            <img
              src={`data:image/svg+xml;utf8,${encodeURIComponent(ativacao.qr_svg)}`}
              alt="QR code para o aplicativo autenticador"
              className="size-44 shrink-0 rounded-bloco border-[1.5px] border-borda bg-white p-2"
            />
            <div className="min-w-0 space-y-2 text-sm">
              <p className="text-suave">Não consegue ler o QR code? Digite esta chave no aplicativo:</p>
              <p className="break-words rounded-bloco bg-gelo px-4 py-2.5 font-placa text-[15px] tracking-wider">
                {ativacao.segredo_legivel}
              </p>
              <div className="flex flex-wrap gap-2">
                <Botao tom="neutro" pequeno onClick={copiarChave}>
                  {copiada ? "Chave copiada" : "Copiar chave"}
                </Botao>
                {/* No celular: abre direto o aplicativo autenticador instalado */}
                <a
                  href={ativacao.uri}
                  className={`${classeBotao("fantasma", true)} sm:hidden`}
                >
                  Abrir no aplicativo
                </a>
              </div>
              <p className="text-xs text-suave">Tipo: baseada em tempo. Conta: o seu e-mail.</p>
            </div>
          </div>
          <CampoCodigo valor={codigo} aoMudar={setCodigo} />
          <Aviso>{acao.erro}</Aviso>
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <Botao tom="neutro" onClick={aoFechar}>
              Cancelar
            </Botao>
            <Botao type="submit" ocupado={acao.ocupado}>
              Ativar
            </Botao>
          </div>
        </form>
      )}
    </Modal>
  );
}

/** Senha + código: para desligar ou para gerar novos códigos de recuperação. */
function ConfirmarComCodigo({
  titulo,
  explicacao,
  rotuloBotao,
  perigo,
  aoConfirmar,
  aoFechar,
}: {
  titulo: string;
  explicacao: string;
  rotuloBotao: string;
  perigo?: boolean;
  aoConfirmar: (corpo: { senha: string; codigo: string }) => Promise<string[] | null>;
  aoFechar: () => void;
}) {
  const [senha, setSenha] = useState("");
  const [codigo, setCodigo] = useState("");
  const [recuperacao, setRecuperacao] = useState(false);
  const [codigos, setCodigos] = useState<string[] | null>(null);
  const acao = useAcao();

  function enviar(e: React.FormEvent) {
    e.preventDefault();
    acao.executar(async () => {
      const novos = await aoConfirmar({ senha, codigo });
      if (novos) setCodigos(novos);
      else aoFechar();
    });
  }

  return (
    <Modal titulo={titulo} aoFechar={aoFechar} fixo={codigos !== null}>
      {codigos ? (
        <ListaCodigos codigos={codigos} aoConcluir={aoFechar} />
      ) : (
        <form onSubmit={enviar} className="space-y-4">
          <p className="text-sm text-suave">{explicacao}</p>
          <Campo
            rotulo="Sua senha"
            type="password"
            autoComplete="current-password"
            required
            autoFocus
            value={senha}
            onChange={(e) => setSenha(e.target.value)}
          />
          {recuperacao ? (
            <Campo
              rotulo="Código de recuperação"
              autoComplete="off"
              spellCheck={false}
              required
              placeholder="XXXXX-XXXXX"
              maxLength={14}
              value={codigo}
              onChange={(e) => setCodigo(e.target.value.toUpperCase())}
            />
          ) : (
            <CampoCodigo valor={codigo} aoMudar={setCodigo} />
          )}
          <Botao
            tom="fantasma"
            pequeno
            className="-ml-4 h-auto py-2 text-left"
            onClick={() => {
              setCodigo("");
              setRecuperacao((r) => !r);
            }}
          >
            {recuperacao ? "Usar o código do aplicativo" : "Estou sem o celular: usar um código de recuperação"}
          </Botao>
          <Aviso>{acao.erro}</Aviso>
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <Botao tom="neutro" onClick={aoFechar}>
              Cancelar
            </Botao>
            <Botao type="submit" tom={perigo ? "perigo" : "primario"} ocupado={acao.ocupado}>
              {rotuloBotao}
            </Botao>
          </div>
        </form>
      )}
    </Modal>
  );
}

/** Cartão "Verificação em duas etapas" de Minha conta. */
export function DoisFatores() {
  const { data: status, error } = useSWR<Status>("/auth/dois-fatores", buscar);
  const recarregar = useRecarregar();
  const [aberto, setAberto] = useState<"ativar" | "desligar" | "codigos" | null>(null);
  const [desligado, setDesligado] = useState(false);
  // Estáveis: o Modal refaz o foco quando aoFechar muda.
  const fechar = useCallback(() => setAberto(null), []);
  const fecharAtivacao = useCallback(() => {
    setAberto(null);
    setDesligado(false);
  }, []);
  const fecharCodigos = useCallback(() => {
    setAberto(null);
    recarregar();
  }, [recarregar]);

  return (
    <Cartao className="pad-cartao min-w-0">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className={TITULO_SECAO}>Verificação em duas etapas</h2>
        {status && (status.ativo ? <Etiqueta cor="verde">Ativa</Etiqueta> : <Etiqueta>Desligada</Etiqueta>)}
      </div>
      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!status && !error && <Carregando />}
      {status && !status.ativo && (
        <>
          <p className="text-sm text-suave">
            Além da senha, o sistema pede um código de 6 dígitos que muda a cada 30 segundos no
            aplicativo do seu celular. Quem descobrir a sua senha não entra sem o seu celular.
          </p>
          {desligado && (
            <div className="mt-3">
              <Aviso tom="info">Verificação em duas etapas desligada.</Aviso>
            </div>
          )}
          <Botao className="mt-4" onClick={() => setAberto("ativar")}>
            Ativar
          </Botao>
        </>
      )}
      {status?.ativo && (
        <>
          <dl className="lista-pontilhada text-sm">
            <div className="flex justify-between gap-3 py-2.5">
              <dt className="text-suave">Ativa desde</dt>
              <dd className="font-semibold">{data(status.ativo_desde)}</dd>
            </div>
            <div className="flex justify-between gap-3 py-2.5">
              <dt className="text-suave">Códigos de recuperação</dt>
              <dd className="num font-semibold">
                {status.codigos_restantes} de 10 sem uso
              </dd>
            </div>
          </dl>
          {status.codigos_restantes <= 3 && (
            <div className="mt-3">
              <Aviso>Restam poucos códigos de recuperação. Gere novos e guarde-os.</Aviso>
            </div>
          )}
          <div className="mt-4 flex flex-wrap gap-2">
            <Botao tom="neutro" pequeno onClick={() => setAberto("codigos")}>
              Gerar novos códigos
            </Botao>
            {!status.exigido && (
              <Botao tom="perigo" pequeno onClick={() => setAberto("desligar")}>
                Desligar
              </Botao>
            )}
          </div>
          {status.exigido && (
            <p className="mt-3 text-xs text-suave">O dono exige as duas etapas para o seu perfil: não dá para desligar.</p>
          )}
        </>
      )}

      {aberto === "ativar" && (
        <Ativar aoFechar={fecharAtivacao} />
      )}
      {aberto === "desligar" && (
        <ConfirmarComCodigo
          titulo="Desligar duas etapas"
          explicacao="Sem as duas etapas, a sua conta fica protegida só pela senha. Confirme com a senha e um código."
          rotuloBotao="Desligar"
          perigo
          aoFechar={fechar}
          aoConfirmar={async (corpo) => {
            await api("/auth/dois-fatores/desativar", { corpo });
            await recarregar();
            setDesligado(true);
            return null;
          }}
        />
      )}
      {aberto === "codigos" && (
        <ConfirmarComCodigo
          titulo="Novos códigos"
          explicacao="Os códigos de recuperação antigos deixam de valer assim que os novos aparecerem."
          rotuloBotao="Gerar novos códigos"
          aoFechar={fecharCodigos}
          aoConfirmar={async (corpo) => {
            const r = await api<CodigosRecuperacao>("/auth/dois-fatores/novos-codigos", { corpo });
            return r.codigos;
          }}
        />
      )}
    </Cartao>
  );
}
