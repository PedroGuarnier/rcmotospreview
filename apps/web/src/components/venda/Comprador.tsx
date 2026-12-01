"use client";

import { useEffect, useState } from "react";
import useSWR from "swr";
import { Botao, Campo, Etiqueta, Selecao } from "@/components/ui";
import { buscar } from "@/lib/api";
import { cpfCnpj, telefone } from "@/lib/formato";
import type { Cliente } from "@/lib/tipos";
import { UFS, documentoValido, mascaraCep, mascaraDocumento } from "@/lib/venda";
import type { DadosCliente } from "./estado";

type Mudar = (campo: keyof DadosCliente, valor: string) => void;

/** Problema no documento digitado (null = vazio ou válido). */
export function erroDocumento(texto: string): string | null {
  if (!texto.trim()) return null;
  return documentoValido(texto) ? null : "CPF/CNPJ inválido: confira os números.";
}

/** E-mail digitado sem cara de e-mail (null = vazio ou válido). A API recusa com uma mensagem
 * técnica em inglês; aqui a pessoa vê o problema no campo antes de seguir. */
export function erroEmail(texto: string): string | null {
  const email = texto.trim();
  if (!email) return null;
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) ? null : "E-mail inválido: confira o endereço.";
}

/** Endereço em campos (CEP, rua, número…). `faltando`: só os que o cadastro não tem. */
function Endereco({ dados, mudar }: { dados: DadosCliente; mudar: Mudar }) {
  return (
    <fieldset className="space-y-4">
      <legend className="mb-1 pt-2 text-base font-semibold">Endereço (vai no contrato e no carnê)</legend>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-[9rem_1fr]">
        <Campo
          rotulo="CEP"
          inputMode="numeric"
          autoComplete="postal-code"
          placeholder="64000-000"
          value={dados.cep}
          onChange={(e) => mudar("cep", mascaraCep(e.target.value))}
        />
        <Campo
          rotulo="Rua / avenida"
          autoComplete="address-line1"
          className="col-span-2 sm:col-span-1"
          value={dados.logradouro}
          onChange={(e) => mudar("logradouro", e.target.value)}
        />
      </div>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-[9rem_1fr_1fr]">
        <Campo rotulo="Número" value={dados.numero} onChange={(e) => mudar("numero", e.target.value)} />
        <Campo
          rotulo="Complemento"
          value={dados.complemento}
          onChange={(e) => mudar("complemento", e.target.value)}
        />
        <Campo
          rotulo="Bairro"
          className="col-span-2 sm:col-span-1"
          value={dados.bairro}
          onChange={(e) => mudar("bairro", e.target.value)}
        />
      </div>
      <div className="grid grid-cols-[1fr_6.5rem] gap-4">
        <Campo
          rotulo="Cidade"
          autoComplete="address-level2"
          value={dados.cidade}
          onChange={(e) => mudar("cidade", e.target.value)}
        />
        <Selecao
          rotulo="UF"
          valor={dados.uf}
          aoMudar={(uf) => mudar("uf", uf)}
          opcoes={[{ valor: "", rotulo: "—" }, ...UFS.map((uf) => ({ valor: uf, rotulo: uf }))]}
        />
      </div>
    </fieldset>
  );
}

export function CampoDocumento({
  valor,
  aoMudar,
  rotulo = "CPF ou CNPJ",
  dica,
  obrigatorio,
}: {
  valor: string;
  aoMudar: (v: string) => void;
  rotulo?: string;
  dica?: string;
  obrigatorio?: boolean;
}) {
  const erro = erroDocumento(valor);
  return (
    <Campo
      rotulo={rotulo}
      inputMode="numeric"
      autoComplete="off"
      required={obrigatorio}
      placeholder="000.000.000-00"
      value={valor}
      onChange={(e) => aoMudar(mascaraDocumento(e.target.value))}
      aria-invalid={erro ? true : undefined}
      dica={erro ?? dica}
    />
  );
}

/** Formulário do comprador novo (ou só o que falta no cadastro de um cliente existente). */
export function DadosDoCliente({
  dados,
  mudar,
  cliente,
}: {
  dados: DadosCliente;
  mudar: Mudar;
  /** cliente já cadastrado: mostra só o que o cadastro não tem */
  cliente?: Cliente | null;
}) {
  const falta = (campo: keyof Cliente) => !cliente || !cliente[campo];
  const semEndereco = !cliente || !(cliente.endereco_completo || cliente.endereco);
  return (
    <div className="space-y-4">
      {!cliente && (
        <Campo
          rotulo="Nome completo"
          required
          autoComplete="off"
          maxLength={160}
          value={dados.nome}
          onChange={(e) => mudar("nome", e.target.value)}
        />
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        {falta("telefone") && (
          <Campo
            rotulo="WhatsApp"
            inputMode="tel"
            autoComplete="off"
            placeholder="(86) 99999-0000"
            value={dados.telefone}
            onChange={(e) => mudar("telefone", e.target.value)}
          />
        )}
        {falta("cpf_cnpj") && (
          <CampoDocumento
            valor={dados.cpf_cnpj}
            aoMudar={(v) => mudar("cpf_cnpj", v)}
            dica="Obrigatório no parcelado na loja e no contrato."
          />
        )}
        {falta("email") && (
          <Campo
            rotulo="E-mail (opcional)"
            type="email"
            autoComplete="off"
            maxLength={255}
            value={dados.email}
            onChange={(e) => mudar("email", e.target.value)}
            aria-invalid={erroEmail(dados.email) ? true : undefined}
            dica={erroEmail(dados.email) ?? undefined}
          />
        )}
      </div>
      {semEndereco && <Endereco dados={dados} mudar={mudar} />}
    </div>
  );
}

/** Etapa 1: busca de cliente (nome, CPF ou telefone) ou cadastro de um novo. */
export function EscolherComprador({
  cliente,
  novo,
  dados,
  aoEscolher,
  aoNovo,
  mudar,
}: {
  cliente: Cliente | null;
  novo: boolean;
  dados: DadosCliente;
  aoEscolher: (c: Cliente | null) => void;
  aoNovo: (nome: string) => void;
  mudar: Mudar;
}) {
  const [busca, setBusca] = useState("");
  const [termo, setTermo] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setTermo(busca.trim()), 300);
    return () => clearTimeout(t);
  }, [busca]);
  const { data: achados, isLoading } = useSWR<Cliente[]>(
    !cliente && !novo && termo.length >= 3 ? `/clientes?busca=${encodeURIComponent(termo)}` : null,
    buscar,
  );

  if (cliente) {
    const incompleto = !cliente.cpf_cnpj || !(cliente.endereco_completo || cliente.endereco) || !cliente.telefone;
    return (
      <div className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4 rounded-bloco border-[1.5px] border-azul/30 bg-azul/5 py-4 pl-5 pr-3">
          <div className="min-w-0">
            <p className="text-lg font-semibold leading-snug">{cliente.nome}</p>
            <p className="text-sm text-suave">
              {[cliente.telefone && telefone(cliente.telefone), cliente.cpf_cnpj && cpfCnpj(cliente.cpf_cnpj)]
                .filter(Boolean)
                .join(" · ") || "Sem telefone e sem CPF"}
            </p>
            {(cliente.endereco_completo || cliente.endereco) && (
              <p className="mt-0.5 break-words text-sm text-suave">{cliente.endereco_completo || cliente.endereco}</p>
            )}
          </div>
          <Botao tom="fantasma" pequeno onClick={() => aoEscolher(null)}>
            Trocar
          </Botao>
        </div>
        {incompleto && (
          <div className="rounded-bloco border-[1.5px] border-dotted border-divisor p-4 sm:p-5">
            <p className="mb-4 text-sm text-suave">
              Complete o cadastro (opcional): o que você preencher aqui entra no cadastro do cliente.
            </p>
            <DadosDoCliente dados={dados} mudar={mudar} cliente={cliente} />
          </div>
        )}
      </div>
    );
  }

  if (novo) {
    return (
      <div className="space-y-4">
        <div className="flex items-center justify-between gap-4">
          <p className="text-base font-semibold">Cliente novo</p>
          <Botao tom="fantasma" pequeno onClick={() => aoEscolher(null)}>
            Buscar cliente
          </Botao>
        </div>
        <DadosDoCliente dados={dados} mudar={mudar} />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <Campo
        rotulo="Buscar cliente"
        placeholder="Nome, CPF ou telefone"
        autoFocus
        autoComplete="off"
        type="search"
        value={busca}
        onChange={(e) => setBusca(e.target.value)}
        dica={termo.length < 3 ? "Digite pelo menos 3 letras ou números." : undefined}
      />
      {termo.length >= 3 && (
        <div className="lista-pontilhada overflow-hidden rounded-bloco border-[1.5px] border-borda">
          {isLoading && <p className="px-5 py-3.5 text-sm text-suave">Buscando…</p>}
          {achados && achados.length === 0 && (
            <p className="px-5 py-3.5 text-sm text-suave">Nenhum cliente encontrado com “{termo}”.</p>
          )}
          {achados?.slice(0, 6).map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => aoEscolher(c)}
              className="flex w-full items-center justify-between gap-4 px-5 py-3.5 text-left transition-colors hover:bg-gelo"
            >
              <span className="min-w-0">
                <span className="block truncate font-semibold">{c.nome}</span>
                <span className="block truncate text-sm text-suave">
                  {[c.telefone && telefone(c.telefone), c.cpf_cnpj && cpfCnpj(c.cpf_cnpj)].filter(Boolean).join(" · ") ||
                    "Sem telefone e sem CPF"}
                </span>
              </span>
              {!c.cpf_cnpj && <Etiqueta cor="amarelo">sem CPF</Etiqueta>}
            </button>
          ))}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-4 pt-1">
        <span className="text-sm text-suave">Não achou?</span>
        <Botao tom="neutro" pequeno onClick={() => aoNovo(busca.trim())}>
          + Cadastrar cliente novo
        </Botao>
      </div>
    </div>
  );
}
