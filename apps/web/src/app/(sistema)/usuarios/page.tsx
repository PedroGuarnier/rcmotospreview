"use client";

import { useState } from "react";
import useSWR from "swr";
import { Exigir, useEu } from "@/components/Sessao";
import {
  Aviso,
  BOTOES_RODAPE,
  Botao,
  Campo,
  CampoValor,
  Carregando,
  Cartao,
  Etiqueta,
  Modal,
  RODAPE_MODAL,
  Selecao,
  Titulo,
  useAcao,
} from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { PERFIL, REGRA, regraDescrita, valorParaApi, valorParaCampo } from "@/lib/formato";
import type { Perfil, RegraComissao, Usuario } from "@/lib/tipos";

const ACESSOS: Record<Perfil, string> = {
  dono: "Tudo, inclusive aportes e equipe.",
  gerente: "Estoque, vendas, painel e comissões.",
  financeiro: "Vendas e comissões (marca como paga).",
  vendedor: "Estoque (só o preço de vitrine) e registrar venda; não acompanha a venda depois.",
};

// --- Segurança: o dono redefine as duas etapas de quem perdeu o celular e os códigos ---
function RedefinirDoisFatores({ usuario, aoRedefinir }: { usuario: Usuario; aoRedefinir: () => void }) {
  const [confirmando, setConfirmando] = useState(false);
  const [feito, setFeito] = useState(false);
  const { ocupado, erro, executar } = useAcao();

  function redefinir() {
    executar(async () => {
      await api(`/usuarios/${usuario.id}/redefinir-dois-fatores`, { metodo: "POST" });
      setFeito(true);
      setConfirmando(false);
      aoRedefinir();
    });
  }

  if (feito) {
    return (
      <Aviso tom="info">
        Duas etapas redefinidas. {usuario.nome} foi desconectado e entra de novo só com a senha.
      </Aviso>
    );
  }
  return (
    <div className="rounded-bloco bg-gelo p-4 text-sm sm:p-5">
      <p>
        <span className="font-semibold">Verificação em duas etapas ativa.</span>{" "}
        <span className="text-suave">
          Perdeu o celular e os códigos de recuperação? Redefina: a pessoa é desconectada e entra de novo só com a
          senha.
        </span>
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        {confirmando ? (
          <>
            <Botao tom="perigo" pequeno ocupado={ocupado} onClick={redefinir}>
              Confirmar redefinição
            </Botao>
            <Botao tom="neutro" pequeno onClick={() => setConfirmando(false)}>
              Cancelar
            </Botao>
          </>
        ) : (
          <Botao tom="neutro" pequeno onClick={() => setConfirmando(true)}>
            Redefinir duas etapas
          </Botao>
        )}
      </div>
      {erro && (
        <div className="mt-3">
          <Aviso>{erro}</Aviso>
        </div>
      )}
    </div>
  );
}

function FormUsuario({ usuario, aoFechar, aoSalvar }: { usuario?: Usuario; aoFechar: () => void; aoSalvar: () => void }) {
  const eu = useEu();
  const [nome, setNome] = useState(usuario?.nome ?? "");
  const [email, setEmail] = useState(usuario?.email ?? "");
  const [senha, setSenha] = useState("");
  const [perfil, setPerfil] = useState<Perfil>(usuario?.perfil ?? "vendedor");
  const [ativo, setAtivo] = useState(usuario?.ativo ?? true);
  const [aportes, setAportes] = useState(usuario?.acesso_aportes ?? false);
  // Minha área: pessoa nova do perfil dono já vem liberada (a API faz o mesmo)
  const [areaPessoal, setAreaPessoal] = useState<boolean | null>(usuario ? usuario.acesso_area_pessoal : null);
  const areaLigada = areaPessoal ?? perfil === "dono";
  const [historicoAsaas, setHistoricoAsaas] = useState(usuario?.acesso_historico_asaas ?? false);
  const [regra, setRegra] = useState<RegraComissao | "">(usuario?.comissao_regra ?? "");
  const [regraValor, setRegraValor] = useState(
    usuario?.comissao_valor
      ? usuario.comissao_regra === "valor_fixo"
        ? valorParaCampo(usuario.comissao_valor)
        : String(Number(usuario.comissao_valor)).replace(".", ",")
      : "",
  );
  const { ocupado, erro, executar } = useAcao();
  const euMesmo = usuario?.id === eu.id;

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    executar(async () => {
      const corpo: Record<string, unknown> = {
        nome,
        email,
        perfil,
        acesso_aportes: aportes,
        acesso_area_pessoal: areaLigada,
        acesso_historico_asaas: historicoAsaas,
        comissao_regra: regra || null,
        comissao_valor: regra ? valorParaApi(regraValor) : null,
      };
      if (usuario) {
        corpo.ativo = ativo;
        await api(`/usuarios/${usuario.id}`, { metodo: "PATCH", corpo });
        if (senha) await api(`/usuarios/${usuario.id}/redefinir-senha`, { corpo: { nova_senha: senha } });
      } else {
        await api("/usuarios", { corpo: { ...corpo, senha } });
      }
      aoSalvar();
      aoFechar();
    });
  }

  return (
    <Modal titulo={usuario ? "Editar pessoa" : "Nova pessoa na equipe"} aoFechar={aoFechar}>
      <form onSubmit={salvar} className="space-y-4">
        <Campo rotulo="Nome" required value={nome} onChange={(e) => setNome(e.target.value)} />
        <Campo
          rotulo="E-mail (usado para entrar)"
          type="email"
          required
          autoComplete="off"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        <Campo
          rotulo={usuario ? "Nova senha (deixe em branco para manter)" : "Senha inicial"}
          type="password"
          autoComplete="new-password"
          minLength={8}
          required={!usuario}
          disabled={euMesmo}
          value={senha}
          onChange={(e) => setSenha(e.target.value)}
          dica={euMesmo ? "Para trocar a sua senha, use “Minha conta”." : "Mínimo de 8 caracteres."}
        />
        <Selecao
          rotulo="Perfil de acesso"
          valor={perfil}
          aoMudar={setPerfil}
          disabled={euMesmo}
          opcoes={(Object.keys(PERFIL) as Perfil[]).map((p) => ({ valor: p, rotulo: PERFIL[p] }))}
        />
        <p className="-mt-2 pl-1 text-xs text-suave">{ACESSOS[perfil]}</p>

        <div className="grid gap-3 sm:grid-cols-2">
          <Selecao
            rotulo="Comissão por venda"
            valor={regra}
            aoMudar={setRegra}
            opcoes={[
              { valor: "", rotulo: "Sem comissão" },
              ...(Object.keys(REGRA) as RegraComissao[]).map((r) => ({ valor: r, rotulo: REGRA[r] })),
            ]}
          />
          {regra === "valor_fixo" && (
            <CampoValor rotulo="Valor por venda" valor={regraValor} aoMudar={setRegraValor} required />
          )}
          {(regra === "percentual_lucro" || regra === "percentual_venda") && (
            <Campo
              rotulo="Percentual (%)"
              inputMode="decimal"
              required
              placeholder="10"
              value={regraValor}
              onChange={(e) => setRegraValor(e.target.value.replace(/[^\d.,]/g, ""))}
            />
          )}
        </div>

        {perfil !== "dono" && (
          <label className="flex items-start gap-2.5 py-1 text-sm">
            <input
              type="checkbox"
              checked={aportes}
              onChange={(e) => setAportes(e.target.checked)}
              className="mt-0.5 size-4 accent-azul"
            />
            <span>
              <span className="font-semibold">Pode ver os aportes</span>
              <span className="block text-xs text-suave">Gastos pessoais do dono investidos na loja.</span>
            </span>
          </label>
        )}
        <label className="flex items-start gap-2.5 py-1 text-sm">
          <input
            type="checkbox"
            checked={areaLigada}
            onChange={(e) => setAreaPessoal(e.target.checked)}
            className="mt-0.5 size-4 accent-azul"
          />
          <span>
            <span className="font-semibold">Liberar a “Minha área”</span>
            <span className="block text-xs text-suave">
              Área pessoal para as contas, receitas e veículos {euMesmo ? "seus" : "da pessoa"}, fora dos números da
              loja. Só {euMesmo ? "você vê" : "ela vê"} o que lança lá: nenhum dono tem acesso. Desligar esconde, não
              apaga.
            </span>
          </span>
        </label>
        <label className="flex items-start gap-2.5 py-1 text-sm">
          <input
            type="checkbox"
            checked={historicoAsaas}
            onChange={(e) => setHistoricoAsaas(e.target.checked)}
            className="mt-0.5 size-4 accent-azul"
          />
          <span>
            <span className="font-semibold">Conta de TI: histórico do Asaas</span>
            <span className="block text-xs text-suave">
              Vê tudo o que está na conta do Asaas (inclusive de antes do sistema), traz os carnês antigos para o
              sistema e vê as vendas importadas antes de serem liberadas para a equipe.
            </span>
          </span>
        </label>
        {/* --- Segurança: redefinir as duas etapas de quem perdeu o celular */}
        {usuario && !euMesmo && usuario.dois_fatores_ativo && (
          <RedefinirDoisFatores usuario={usuario} aoRedefinir={aoSalvar} />
        )}
        {usuario && !euMesmo && (
          <label className="flex min-h-11 flex-wrap items-center gap-x-2.5 text-sm">
            <input
              type="checkbox"
              checked={ativo}
              onChange={(e) => setAtivo(e.target.checked)}
              className="size-4 accent-azul"
            />
            <span className="font-semibold">Acesso ativo</span>
            <span className="text-xs text-suave">(desmarque para bloquear a entrada)</span>
          </label>
        )}

        <Aviso>{erro}</Aviso>
        <div className={`${RODAPE_MODAL} ${BOTOES_RODAPE}`}>
          <Botao tom="neutro" onClick={aoFechar}>
            Cancelar
          </Botao>
          <Botao type="submit" ocupado={ocupado}>
            Salvar
          </Botao>
        </div>
      </form>
    </Modal>
  );
}

function Conteudo() {
  const { data: usuarios, error, mutate } = useSWR<Usuario[]>("/usuarios", buscar);
  const [editando, setEditando] = useState<Usuario | "novo" | null>(null);

  return (
    <>
      <Titulo sobre="Logins e permissões" acoes={<Botao onClick={() => setEditando("novo")}>+ Nova pessoa</Botao>}>
        Equipe
      </Titulo>
      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!usuarios && !error && <Carregando />}
      {usuarios && (
        <Cartao className="pad-cartao py-3 lg:py-5">
          <ul className="lista-pontilhada">
            {usuarios.map((u) => (
              <li key={u.id} className="py-1.5">
                <button
                  type="button"
                  onClick={() => setEditando(u)}
                  className={`-mx-3 block w-[calc(100%+1.5rem)] rounded-bloco px-3 py-2.5 text-left transition-colors hover:bg-gelo ${
                    u.ativo ? "" : "opacity-60"
                  }`}
                >
                  {/* Etiquetas sempre logo depois do nome; e-mail e regra de comissão na linha de baixo */}
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="min-w-0 max-w-full truncate font-semibold">{u.nome}</span>
                    <Etiqueta cor={u.perfil === "dono" ? "azul" : "cinza"}>{PERFIL[u.perfil]}</Etiqueta>
                    {!u.ativo && <Etiqueta cor="vermelho">Desativado</Etiqueta>}
                    {u.ativo && u.dois_fatores_ativo && <Etiqueta cor="verde">Duas etapas</Etiqueta>}
                    {u.acesso_aportes && u.perfil !== "dono" && <Etiqueta cor="amarelo">Vê aportes</Etiqueta>}
                    {u.ativo && u.acesso_area_pessoal && <Etiqueta cor="cinza">Minha área</Etiqueta>}
                    {u.ativo && u.acesso_historico_asaas && <Etiqueta cor="cinza">Conta de TI</Etiqueta>}
                  </span>
                  <span className="mt-0.5 block truncate text-sm text-suave">
                    {u.email}
                    {u.comissao_regra && u.comissao_valor && ` · ${regraDescrita(u.comissao_regra, u.comissao_valor)}`}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Cartao>
      )}
      {editando && (
        <FormUsuario
          usuario={editando === "novo" ? undefined : editando}
          aoFechar={() => setEditando(null)}
          aoSalvar={() => mutate()}
        />
      )}
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="usuarios.gerir">
      <Conteudo />
    </Exigir>
  );
}
