import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { IlustracaoVeiculo } from "@/components/site/ilustracao";

export const metadata: Metadata = {
  title: { absolute: "Página não encontrada — RC Motos" },
  description: "Este endereço não existe no site da RC Motos. Veja as motos e os carros que estão à venda agora.",
};

/**
 * Endereço que não existe, em qualquer parte do site. Fica de propósito sem o CSS e os componentes
 * do site público (o Next carrega este arquivo junto com todas as páginas, inclusive as do
 * sistema): o visual novo — papel amarelo, tinta navy, contornos, pílulas, figurinhas — sai só dos
 * utilitários do Tailwind e da ilustração, que é SVG puro. Sem dado da loja: a página é gerada no
 * build, quando o LOJA_* do ambiente de produção pode ainda não existir.
 */
export default function NaoEncontrada() {
  return (
    <main className="relative flex min-h-dvh flex-col overflow-hidden bg-amarelo px-4 pt-3 pb-14 text-tinta sm:px-10">
      <header className="mx-auto w-full max-w-6xl">
        <Link
          href="/"
          className="inline-flex min-h-12 items-center gap-3 rounded-full border-2 border-tinta bg-white py-1 pr-5 pl-1"
          aria-label="RC Motos — início"
        >
          <Image src="/logo.png" alt="" width={44} height={44} className="rounded-full" />
          <span className="display text-2xl uppercase">RC Motos</span>
        </Link>
      </header>

      <div className="mx-auto grid w-full max-w-6xl flex-1 content-center items-center gap-10 py-10 md:grid-cols-[minmax(0,0.75fr)_minmax(0,1.25fr)]">
        <div className="relative mx-auto aspect-[1.1] w-full max-w-[20rem]" aria-hidden>
          <span className="absolute top-0 left-0 grid aspect-square w-[62%] -rotate-[8deg] place-items-center rounded-full border-2 border-tinta bg-[#5bd6a0]">
            <IlustracaoVeiculo tipo="moto" marca="" modelo="" cor="Vermelha" className="-mt-[8%] w-[92%]" />
          </span>
          <span className="absolute right-0 bottom-[4%] grid aspect-[1.45] w-[66%] rotate-[7deg] place-items-center rounded-3xl border-2 border-tinta bg-[#cfc8ff]">
            <IlustracaoVeiculo tipo="carro" marca="" modelo="" cor="Azul" className="-mt-[8%] w-[92%]" />
          </span>
          <span className="display absolute top-[4%] right-[12%] grid size-[4.5rem] rotate-[14deg] place-items-center rounded-full border-2 border-tinta bg-white pt-1 text-5xl leading-none">
            ?
          </span>
        </div>

        <div>
          <h1 className="display text-[clamp(3.2rem,9vw,7.5rem)] leading-[0.9] uppercase">
            Essa página{" "}
            <span className="mt-[0.06em] inline-block -rotate-2 rounded-[0.16em] border-[3px] border-tinta bg-white px-[0.14em] pt-[0.36em] pb-[0.1em] leading-[0.82]">
              não existe.
            </span>
          </h1>
          <p className="mt-6 max-w-md text-lg leading-relaxed font-medium text-[#34365c]">
            O endereço pode ter mudado ou sido digitado errado. A vitrine continua no mesmo lugar.
          </p>
          <div className="mt-7 flex flex-wrap gap-3">
            <Link
              href="/#vitrine"
              className="inline-flex min-h-14 items-center gap-2 rounded-full border-2 border-tinta bg-tinta px-7 text-base font-bold tracking-[0.03em] text-white transition-colors hover:bg-azul"
            >
              Ver a vitrine <span aria-hidden>→</span>
            </Link>
          </div>
        </div>
      </div>
    </main>
  );
}
