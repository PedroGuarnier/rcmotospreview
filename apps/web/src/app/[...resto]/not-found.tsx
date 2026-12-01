import type { Metadata } from "next";
import { NaoEncontrada } from "@/components/site/NaoEncontrada";

export const metadata: Metadata = {
  title: { absolute: "Página não encontrada — RC Motos" },
  description: "Este endereço não existe no site da RC Motos. Veja as motos e os carros que estão à venda agora.",
};

export default function PaginaNaoEncontrada() {
  return (
    <NaoEncontrada
      titulo="Essa página"
      etiqueta="não existe."
      texto="O endereço pode ter mudado ou sido digitado errado. A vitrine continua no mesmo lugar."
    />
  );
}
