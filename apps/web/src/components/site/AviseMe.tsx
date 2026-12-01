"use client";

/**
 * "Me avise quando chegar": nome, WhatsApp e o que a pessoa procura, com consentimento explícito
 * (LGPD). Vai para POST /api/publico/avise-me, que só responde "recebido" e vira um interessado
 * de origem "site" na área da equipe. Nada é enviado sozinho: a loja chama no WhatsApp.
 *
 * O campo "site" é uma armadilha para robô (escondido de quem usa o site; gente não preenche).
 */

import Link from "next/link";
import { useId, useState } from "react";
import type { TipoVeiculo } from "@/lib/tipos";

// O mesmo texto guardado com o pedido (apps/api/app/rotas/publico_interesse.py).
const CONSENTIMENTO =
  "Concordo que a RC Motos guarde meu nome, meu WhatsApp e o que procuro para me avisar quando chegar um veículo assim, como explica a";

function whatsappValido(texto: string): boolean {
  const n = texto.replace(/\D/g, "").replace(/^55(?=\d{10,11}$)/, "");
  return n.length === 10 || n.length === 11;
}

export function AviseMe({
  procuraInicial = "",
  tipo,
  veiculoId,
  titulo = "Me avise quando chegar",
  apoio,
}: {
  procuraInicial?: string;
  tipo?: TipoVeiculo | "";
  /** na página do veículo: "quero algo parecido com este" */
  veiculoId?: number;
  titulo?: string;
  apoio?: string;
}) {
  const id = useId();
  const [nome, setNome] = useState("");
  const [whatsapp, setWhatsapp] = useState("");
  // Enquanto a pessoa não mexe, "o que procura" acompanha a busca da vitrine.
  const [procuraEditada, setProcura] = useState<string | null>(null);
  const procura = procuraEditada ?? procuraInicial;
  const [concorda, setConcorda] = useState(false);
  const [isca, setIsca] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState("");
  const [recebido, setRecebido] = useState(false);

  async function enviar(e: React.FormEvent) {
    e.preventDefault();
    setErro("");
    if (!whatsappValido(whatsapp)) {
      setErro("Confira o WhatsApp: DDD e número, como (86) 99999-0000.");
      return;
    }
    if (!concorda) {
      setErro("Para a loja avisar você, marque que concorda com o uso do seu nome e WhatsApp.");
      return;
    }
    setEnviando(true);
    try {
      const resposta = await fetch("/api/publico/avise-me", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          nome: nome.trim(),
          whatsapp,
          procura: procura.trim(),
          consentimento: concorda,
          tipo: tipo || null,
          veiculo_id: veiculoId ?? null,
          site: isca,
        }),
      });
      if (!resposta.ok) {
        const dados = await resposta.json().catch(() => null);
        throw new Error(
          typeof dados?.detail === "string" ? dados.detail : "Não deu para enviar agora. Tente de novo em instantes.",
        );
      }
      setRecebido(true);
    } catch (falha) {
      setErro(
        falha instanceof TypeError
          ? "Sem conexão. Confira a internet e tente de novo."
          : falha instanceof Error
            ? falha.message
            : "Não deu para enviar agora.",
      );
    } finally {
      setEnviando(false);
    }
  }

  if (recebido) {
    return (
      <div className="proposta avise" role="status">
        <p className="display proposta__titulo">Pronto!</p>
        <p className="proposta__apoio avise__ok">
          Assim que chegar {procura.trim() ? "algo assim" : "um veículo como o que você procura"}, a loja chama você no
          WhatsApp. Se mudar de ideia, é só pedir pelo WhatsApp da loja para apagar seus dados.
        </p>
      </div>
    );
  }

  return (
    <form className="proposta avise" onSubmit={enviar} aria-labelledby={`${id}-titulo`}>
      <div>
        <p id={`${id}-titulo`} className="display proposta__titulo">
          {titulo}
        </p>
        <p className="proposta__apoio">
          {apoio ?? "Deixe seu WhatsApp e o que você procura. Quando chegar, a loja chama você."}
        </p>
      </div>

      <div className="proposta__dupla">
        <div>
          <label htmlFor={`${id}-nome`}>Seu nome</label>
          <input
            id={`${id}-nome`}
            type="text"
            required
            maxLength={120}
            autoComplete="name"
            value={nome}
            onChange={(e) => setNome(e.target.value)}
          />
        </div>
        <div>
          <label htmlFor={`${id}-zap`}>WhatsApp</label>
          <input
            id={`${id}-zap`}
            type="tel"
            required
            inputMode="tel"
            autoComplete="tel-national"
            placeholder="(86) 99999-0000"
            maxLength={20}
            value={whatsapp}
            onChange={(e) => setWhatsapp(e.target.value)}
          />
        </div>
      </div>

      <div>
        <label htmlFor={`${id}-procura`}>O que você procura</label>
        <textarea
          id={`${id}-procura`}
          required
          rows={2}
          maxLength={500}
          placeholder="Ex.: Biz 125 a partir de 2020, até R$ 13 mil"
          value={procura}
          onChange={(e) => setProcura(e.target.value)}
        />
      </div>

      {/* armadilha para robô: fora da tela e fora do teclado */}
      <div className="avise__isca" aria-hidden="true">
        <label htmlFor={`${id}-site`}>Seu site</label>
        <input
          id={`${id}-site`}
          type="text"
          name="site"
          tabIndex={-1}
          autoComplete="off"
          value={isca}
          onChange={(e) => setIsca(e.target.value)}
        />
      </div>

      <label className="troca avise__consentimento">
        <input type="checkbox" required checked={concorda} onChange={(e) => setConcorda(e.target.checked)} />
        <span>
          {CONSENTIMENTO}{" "}
          <Link href="/privacidade" target="_blank">
            política de privacidade
          </Link>
          .
        </span>
      </label>

      {erro && (
        <p className="avise__erro" role="alert">
          {erro}
        </p>
      )}

      <button type="submit" className="botao botao--grande" disabled={enviando}>
        {enviando ? "Enviando…" : "Me avise"}
      </button>
    </form>
  );
}
