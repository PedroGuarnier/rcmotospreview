"use client";

import Link from "next/link";
import type { VeiculoPublico } from "@/lib/tipos";
import { Abrindo } from "./Abrindo";
import { caminhoVeiculo, chegouEstaSemana, fichaVeiculo, linkVeiculo, nomeVeiculo, queroEsse } from "./anuncio";
import { contarClique } from "./contagem";
import { Capa, IconeZap, SaibaMais, SeloLaudo } from "./pecas";

/**
 * Cartão de produto da vitrine, como figurinha contornada. O cartão inteiro leva à página do
 * veículo (o link do nome se estende por cima de tudo); só o botão do WhatsApp fica por cima dele.
 * O giro de leve no hover/toque alterna o sentido pela posição na grade.
 */
export function Cartao({ veiculo, whatsapp }: { veiculo: VeiculoPublico; whatsapp: string | null }) {
  const ficha = fichaVeiculo(veiculo);
  return (
    <article className="cartao" data-giro={veiculo.id % 2 ? "esquerda" : "direita"}>
      <div className="cartao__midia">
        <Capa veiculo={veiculo} />
        {chegouEstaSemana(veiculo) && <span className="etiqueta">Chegou esta semana</span>}
        {veiculo.fotos.length > 1 && <span className="cartao__conta">{veiculo.fotos.length} fotos</span>}
      </div>
      <div className="cartao__corpo">
        <h3 className="display cartao__nome">
          <Link href={caminhoVeiculo(veiculo)} prefetch={false}>
            <span className="cartao__marca">{veiculo.marca}</span> {veiculo.modelo}
            <Abrindo />
          </Link>
        </h3>
        {ficha.length > 0 && (
          <p className="ficha">
            {ficha.map((item) => (
              <span key={item}>{item}</span>
            ))}
          </p>
        )}
        {veiculo.semaforo && <SeloLaudo cor={veiculo.semaforo} />}
        <div className="cartao__fecho">
          <SaibaMais preco={veiculo.preco} className="cartao__saiba" />
          <a
            className="botao cartao__zap"
            href={linkVeiculo(whatsapp, veiculo)}
            target="_blank"
            rel="noopener"
            onClick={() => contarClique(veiculo.id, "cartao")}
            aria-label={`${queroEsse(veiculo.tipo)}: ${nomeVeiculo(veiculo)} (abre o WhatsApp)`}
          >
            <IconeZap />
            {queroEsse(veiculo.tipo)}
          </a>
        </div>
      </div>
    </article>
  );
}
