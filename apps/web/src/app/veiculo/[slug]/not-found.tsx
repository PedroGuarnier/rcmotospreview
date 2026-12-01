import { NaoEncontrada } from "@/components/site/NaoEncontrada";

/** Anúncio que saiu da vitrine (vendido, retirado) ou endereço de anúncio que nunca existiu. */
export default function ForaDaVitrine() {
  return (
    <NaoEncontrada
      titulo="Não está mais"
      etiqueta="na vitrine."
      texto="Ele pode ter sido vendido ou saído do anúncio. A vitrine do site é o estoque da loja: o que está lá, está no pátio."
    />
  );
}
