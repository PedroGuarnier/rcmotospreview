"use client";

import { AbasMinhaArea, SoVoce } from "@/components/minha-area/comum";
import { useEu } from "@/components/Sessao";
import { Titulo } from "@/components/ui";

/**
 * Minha área: a área pessoal de cada pessoa (contas, receitas e veículos dela, sem relação com a
 * loja). Só a própria pessoa vê; o dono libera em Equipe. A API faz a mesma trava.
 */
export default function LayoutMinhaArea({ children }: { children: React.ReactNode }) {
  const eu = useEu();
  if (!eu.permissoes.includes("area_pessoal")) {
    return (
      <div className="superficie px-6 py-12 text-center">
        <p className="titulo-display mb-3 text-[28px]">Minha área</p>
        <p className="mx-auto max-w-md text-sm text-suave">
          A sua área pessoal ainda não está liberada. Peça a um dono da loja para liberar em Equipe. Se você já usava,
          seus dados continuam guardados e voltam quando liberar de novo.
        </p>
      </div>
    );
  }
  return (
    <>
      <Titulo sobre={`Área pessoal de ${eu.nome.split(" ")[0]}`} acoes={<SoVoce className="pb-2" />}>
        Minha área
      </Titulo>
      <div className="-mt-4 lg:-mt-6">
        <AbasMinhaArea />
      </div>
      {children}
    </>
  );
}
