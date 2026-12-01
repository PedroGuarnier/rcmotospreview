import { notFound } from "next/navigation";

/**
 * Endereço do site que não existe: cai aqui e mostra o "não encontrada" do site (nav, rodapé,
 * barras do R), ao lado, em not-found.tsx. O 404 geral do app (app/not-found.tsx) continua só
 * para as telas do sistema, porque o Next o carrega junto com elas e ele não pode levar o CSS do
 * site. Rotas existentes (sistema, /api, /arquivos, /og, /veiculo) sempre ganham deste coringa.
 */
export const dynamic = "force-dynamic";

export default function EnderecoDesconhecido() {
  notFound();
}
