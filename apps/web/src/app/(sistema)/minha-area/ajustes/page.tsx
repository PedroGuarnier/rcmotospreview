"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useBaseMinhaArea } from "@/components/minha-area/dados";
import { SoVoce } from "@/components/minha-area/comum";
import { TITULO_SECAO } from "@/components/gestao/visual";
import { Aviso, Botao, Campo, Cartao, Chip, Etiqueta, Modal, Resumo, useAcao } from "@/components/ui";
import { api } from "@/lib/api";
import { baixarArquivo } from "@/lib/gestao";
import type { CategoriaPessoal, TipoPessoal } from "@/lib/tipos";

function Privacidade() {
  return (
    <Cartao className="pad-cartao">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className={TITULO_SECAO}>Quem vê o quê</h2>
        <SoVoce />
      </div>
      <ul className="mt-4 space-y-3 text-sm leading-relaxed">
        <li>
          <b>Só você.</b> O que você lança aqui não aparece para ninguém da loja, nem para os donos: não há tela nem
          relatório que mostre a área de outra pessoa.
        </li>
        <li>
          <b>Fora dos números da loja.</b> Nada daqui entra no painel, no resultado do mês, no relatório do contador
          nem nas respostas do assistente. Dinheiro seu que vai para a loja continua sendo lançado em Aportes.
        </li>
        <li>
          <b>Histórico separado.</b> O que você muda fica registrado no seu histórico (aba Histórico), não no Histórico
          da loja.
        </li>
        <li>
          <b>Onde ficam os dados.</b> No servidor da RC Motos, como o resto do sistema. O administrador técnico do
          sistema tem acesso ao banco de dados para manutenção, e o backup diário copia tudo (inclusive esta área). Por
          isso, não guarde aqui senhas nem dados de cartão.
        </li>
        <li>
          <b>Se o dono desligar a sua área</b>, os dados ficam guardados e escondidos, e voltam quando ele ligar de novo.
          Apagar, só você apaga (abaixo).
        </li>
      </ul>
    </Cartao>
  );
}

function Categorias({ categorias, aoMudar }: { categorias: CategoriaPessoal[]; aoMudar: () => Promise<unknown> }) {
  const [tipo, setTipo] = useState<TipoPessoal>("despesa");
  const [nova, setNova] = useState("");
  const [renomeando, setRenomeando] = useState<CategoriaPessoal | null>(null);
  const [nome, setNome] = useState("");
  const { ocupado, erro, executar } = useAcao();
  const lista = categorias.filter((c) => c.tipo === tipo);

  const fazer = (fn: () => Promise<unknown>) =>
    executar(async () => {
      await fn();
      await aoMudar();
    });

  return (
    <Cartao className="pad-cartao">
      <h2 className={TITULO_SECAO}>Suas categorias</h2>
      <details className="group mt-2">
        <Resumo>
          Ver categorias · {categorias.filter((c) => c.ativa).length} ativas
        </Resumo>
        <div className="mb-3 mt-3 flex flex-wrap gap-2" role="group" aria-label="Tipo">
          <Chip ativo={tipo === "despesa"} onClick={() => setTipo("despesa")}>
            De despesa
          </Chip>
          <Chip ativo={tipo === "receita"} onClick={() => setTipo("receita")}>
            De receita
          </Chip>
        </div>
        <p className="mb-2 text-xs text-suave">Categoria com lançamento não pode ser excluída: desative para tirar da lista.</p>
        <ul className="lista-pontilhada">
          {lista.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center gap-2 py-3">
              <span className="min-w-0 flex-1 basis-40">
                <span className={`font-medium ${c.ativa ? "" : "text-suave"}`}>{c.nome}</span>
                {!c.ativa && (
                  <span className="ml-2">
                    <Etiqueta cor="cinza">Desativada</Etiqueta>
                  </span>
                )}
              </span>
              <span className="flex flex-wrap gap-1.5">
                <Botao
                  tom="neutro"
                  pequeno
                  disabled={ocupado}
                  onClick={() => {
                    setNome(c.nome);
                    setRenomeando(c);
                  }}
                >
                  Renomear
                </Botao>
                <Botao
                  tom="neutro"
                  pequeno
                  disabled={ocupado}
                  onClick={() => fazer(() => api(`/minha-area/categorias/${c.id}`, { metodo: "PATCH", corpo: { ativa: !c.ativa } }))}
                >
                  {c.ativa ? "Desativar" : "Ativar"}
                </Botao>
                {c.usos === 0 && (
                  <Botao
                    tom="perigo"
                    pequeno
                    disabled={ocupado}
                    onClick={() => {
                      if (confirm(`Excluir a categoria "${c.nome}"?`))
                        fazer(() => api(`/minha-area/categorias/${c.id}`, { metodo: "DELETE" }));
                    }}
                  >
                    Excluir
                  </Botao>
                )}
              </span>
            </li>
          ))}
        </ul>
        <form
          className="divisor mt-2 flex flex-wrap items-end gap-2 pt-4"
          onSubmit={(e) => {
            e.preventDefault();
            fazer(async () => {
              await api("/minha-area/categorias", { corpo: { tipo, nome: nova } });
              setNova("");
            });
          }}
        >
          <Campo
            rotulo={`Nova categoria de ${tipo === "despesa" ? "despesa" : "receita"}`}
            className="min-w-0 flex-1 basis-48"
            required
            maxLength={60}
            placeholder={tipo === "despesa" ? "Ex.: Pet" : "Ex.: Comissões"}
            value={nova}
            onChange={(e) => setNova(e.target.value)}
          />
          <Botao type="submit" tom="neutro" ocupado={ocupado}>
            Criar
          </Botao>
        </form>
        {!renomeando && (
          <div className="mt-3 empty:hidden">
            <Aviso>{erro}</Aviso>
          </div>
        )}
      </details>
      {renomeando && (
        <Modal titulo="Renomear categoria" aoFechar={() => setRenomeando(null)}>
          <form
            className="space-y-4"
            onSubmit={async (e) => {
              e.preventDefault();
              const ok = await fazer(() => api(`/minha-area/categorias/${renomeando.id}`, { metodo: "PATCH", corpo: { nome } }));
              if (ok) setRenomeando(null);
            }}
          >
            <Campo rotulo="Nome" required autoFocus maxLength={60} value={nome} onChange={(e) => setNome(e.target.value)} />
            <Aviso>{erro}</Aviso>
            <div className="flex justify-end gap-2">
              <Botao tom="neutro" onClick={() => setRenomeando(null)}>
                Cancelar
              </Botao>
              <Botao type="submit" ocupado={ocupado}>
                Salvar
              </Botao>
            </div>
          </form>
        </Modal>
      )}
    </Cartao>
  );
}

function SeusDados({ aoApagar }: { aoApagar: () => Promise<unknown> }) {
  const { ocupado, erro, executar } = useAcao();
  const [apagando, setApagando] = useState(false);
  const [senha, setSenha] = useState("");
  const [palavra, setPalavra] = useState("");
  const apagar = useAcao();

  return (
    <Cartao className="pad-cartao">
      <h2 className={TITULO_SECAO}>Seus dados</h2>
      <p className="mt-2 text-sm text-suave">Baixe tudo o que está na sua área, quando quiser.</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Botao tom="neutro" disabled={ocupado} onClick={() => executar(() => baixarArquivo("/minha-area/exportar", "minha-area.xlsx"))}>
          Baixar planilha (.xlsx)
        </Botao>
        <Botao tom="neutro" disabled={ocupado} onClick={() => executar(() => baixarArquivo("/minha-area/exportar?formato=csv", "minha-area.csv"))}>
          Baixar lançamentos (.csv)
        </Botao>
      </div>
      <div className="mt-3 empty:hidden">
        <Aviso>{erro}</Aviso>
      </div>

      <div className="divisor mt-6 pt-5">
        <h3 className="font-semibold">Apagar tudo</h3>
        <p className="mt-1 text-sm text-suave">
          Apaga lançamentos, contas de todo mês, veículos, categorias, comprovantes e o histórico da sua área. Não dá para
          desfazer. (A cópia do backup do servidor some quando o backup gira.)
        </p>
        <Botao tom="perigo" className="mt-3" onClick={() => setApagando(true)}>
          Apagar minha área
        </Botao>
      </div>

      {apagando && (
        <Modal titulo="Apagar tudo?" aoFechar={() => setApagando(false)}>
          <form
            className="space-y-4"
            onSubmit={async (e) => {
              e.preventDefault();
              const ok = await apagar.executar(async () => {
                await api("/minha-area/apagar-tudo", { corpo: { senha, confirmacao: palavra } });
                await aoApagar();
              });
              if (ok) setApagando(false);
            }}
          >
            <p className="text-sm">
              Tudo da sua área será apagado para sempre. Se quiser guardar, baixe a planilha antes.
            </p>
            <Campo rotulo="Sua senha" type="password" required autoComplete="current-password" value={senha} onChange={(e) => setSenha(e.target.value)} />
            <Campo
              rotulo="Escreva APAGAR para confirmar"
              required
              autoComplete="off"
              autoCapitalize="characters"
              value={palavra}
              onChange={(e) => setPalavra(e.target.value)}
            />
            <Aviso>{apagar.erro}</Aviso>
            <div className="flex flex-wrap justify-end gap-2">
              <Botao tom="neutro" onClick={() => setApagando(false)}>
                Cancelar
              </Botao>
              <Botao type="submit" tom="perigo" ocupado={apagar.ocupado} disabled={palavra.trim().toUpperCase() !== "APAGAR" || !senha}>
                Apagar tudo
              </Botao>
            </div>
          </form>
        </Modal>
      )}
    </Cartao>
  );
}

export default function AjustesMinhaArea() {
  const { categorias, atualizarTudo } = useBaseMinhaArea();
  const router = useRouter();
  return (
    <div className="grid gap-4 lg:grid-cols-2 lg:gap-6">
      <Privacidade />
      <div className="min-w-0 space-y-4 lg:space-y-6">
        {categorias && <Categorias categorias={categorias} aoMudar={atualizarTudo} />}
        <SeusDados
          aoApagar={async () => {
            await atualizarTudo();
            router.push("/minha-area");
          }}
        />
      </div>
    </div>
  );
}
