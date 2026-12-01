import type { Metadata } from "next";
import { Moldura } from "@/components/site/Moldura";
import { LinhaInflada } from "@/components/site/pecas";
import { linkWhats, obterLoja } from "@/lib/loja";
import { ROBOTS_DEMONSTRACAO, carregarCatalogo, siteUrl } from "@/lib/vitrine";

// Os dados da loja vêm do ambiente (LOJA_*), lidos a cada visita.
export const dynamic = "force-dynamic";

export async function generateMetadata(): Promise<Metadata> {
  const catalogo = await carregarCatalogo();
  const canonico = siteUrl();
  return {
    title: { absolute: "Privacidade — RC Motos" },
    description:
      "O que o site da RC Motos faz com os seus dados: sem cadastro, sem cookies de rastreamento, e o pedido “me avise quando chegar”.",
    robots: catalogo?.ilustrativo ? ROBOTS_DEMONSTRACAO : { index: true, follow: true },
    alternates: canonico ? { canonical: `${canonico}/privacidade` } : undefined,
  };
}

/**
 * Política de privacidade do site: só o que o sistema realmente faz. Se mudar o que o site
 * guarda (contagem, cookies, formulários), este texto muda junto.
 */
export default function Privacidade() {
  const loja = obterLoja();
  const linkLoja = linkWhats(loja.whatsapp, "Olá! Tenho uma dúvida sobre os meus dados (privacidade).");
  const empresa = [loja.razaoSocial, loja.cnpj && `CNPJ ${loja.cnpj}`].filter(Boolean).join(", ");
  // Prazo de guarda dos pedidos "me avise": o mesmo que o agendador da API cumpre (12 meses).
  // 0 = a API nunca apaga sozinha (app/interessados.py): a página não pode prometer prazo.
  const meses = Number(process.env.INTERESSADOS_RETENCAO_MESES || "12");
  const retencao = !Number.isInteger(meses) ? "12 meses" : meses <= 0 ? null : meses === 1 ? "1 mês" : `${meses} meses`;
  const terceiros = [loja.endereco && "o endereço abre no Google Maps", loja.instagram && "o perfil abre no Instagram"]
    .filter(Boolean)
    .join(" e ");

  return (
    <Moldura loja={loja}>
      <header className="faixa-secao faixa-secao--amarelo privacidade__topo">
        <p className="pilula-rotulo">Política de privacidade</p>
        <h1 id="titulo-privacidade" className="display privacidade__titulo">
          <LinhaInflada cor="azul">Seus dados</LinhaInflada> <span className="etiqueta-titulo etiqueta-titulo--branca">no site.</span>
        </h1>
      </header>
      <article className="faixa-secao faixa-secao--creme privacidade" aria-labelledby="titulo-privacidade">
        <p className="privacidade__abre">
          Este é o site da RC Motos{empresa && ` (${empresa})`}. Ele mostra os veículos à venda e leva você até o
          WhatsApp da loja. Aqui está, sem rodeio, o que ele faz com os seus dados.
        </p>

        <section aria-labelledby="priv-nao">
          <h2 id="priv-nao">O que o site não faz</h2>
          <ul>
            <li>Não pede cadastro nem login. A área da equipe é só para quem trabalha na loja.</li>
            <li>
              Não usa cookies de rastreamento nem de publicidade, nem ferramentas de análise de outras empresas.
            </li>
            <li>
              Não grava o que você digita, com uma exceção: o pedido “Me avise quando chegar”, e só se você marcar que
              concorda (explicado logo abaixo).
            </li>
          </ul>
        </section>

        <section aria-labelledby="priv-conta">
          <h2 id="priv-conta">O que o site conta</h2>
          <p>
            Quando alguém abre a página de um veículo, ou toca num botão de WhatsApp sobre um veículo (“Quero essa”,
            “Quero esse” ou o envio da proposta com o veículo escolhido), o site soma 1 num contador daquele veículo
            naquele dia. Só isso é guardado: o veículo, o dia e o total. Não guardamos endereço IP, navegador,
            aparelho nem nada que identifique quem visitou. A loja usa esses números para saber quais veículos
            estão sendo mais procurados.
          </p>
          <p>
            Para evitar abuso, o servidor limita quantas contagens e consultas de placa podem vir da mesma conexão
            por minuto. Para isso ele lembra o endereço da conexão por um minuto, só na memória, sem gravar.
          </p>
        </section>

        <section aria-labelledby="priv-avise">
          <h2 id="priv-avise">“Me avise quando chegar”</h2>
          <p>
            Na página de um veículo e na vitrine, quando a busca não acha o que você quer, você pode pedir para a loja
            avisar quando chegar algo parecido. Só nesse caso o site guarda dados seus:
          </p>
          <ul>
            <li>
              <strong>O que é guardado:</strong> o nome e o WhatsApp que você digitar, o que você procura (o texto que
              escreveu e, se pediu a partir de um anúncio, qual era o veículo), a data e a hora do pedido e o texto
              com que você concordou.
            </li>
            <li>
              <strong>Para quê:</strong> só para a equipe de vendas da loja chamar você no WhatsApp quando chegar um
              veículo como o que procura. Não é usado para propaganda, não é vendido nem passado para outras empresas.
            </li>
            <li>
              <strong>Por quanto tempo:</strong> enquanto a loja estiver procurando o veículo para você.{" "}
              {retencao
                ? `Se ninguém falar com você nem mexer no pedido por ${retencao}, ele é apagado sozinho.`
                : "O pedido fica guardado até você pedir para apagar."}{" "}
              Se você comprar na loja, os dados passam a fazer parte do cadastro da compra.
            </li>
            <li>
              <strong>Como pedir para apagar:</strong> mande uma mensagem no WhatsApp da loja pedindo a exclusão, ou
              responda “não quero mais” quando a loja chamar. O pedido é apagado do sistema; fica só o histórico interno
              da loja registrando que ele existiu e foi apagado (sem o seu número completo).
            </li>
          </ul>
          <p>
            Para evitar abuso, o formulário aceita poucos pedidos seguidos da mesma conexão (o endereço da conexão
            fica só na memória do servidor, por um minuto) e tem um campo escondido que só robôs preenchem.
          </p>
        </section>

        <section aria-labelledby="priv-placa">
          <h2 id="priv-placa">Consulta pela placa</h2>
          <p>
            A placa que você digita na consulta de procedência serve só para procurar o veículo entre os que estão
            à venda na loja e mostrar o laudo. Ela não é gravada.
          </p>
        </section>

        <section aria-labelledby="priv-terceiros">
          <h2 id="priv-terceiros">WhatsApp e outros serviços</h2>
          <p>
            Os botões de WhatsApp abrem o WhatsApp, um serviço da Meta, com uma mensagem pronta que você pode mudar
            antes de enviar. A conversa acontece lá, com as regras de privacidade do WhatsApp; o que você escrever
            chega à loja como qualquer mensagem.
            {terceiros && ` Da mesma forma, ${terceiros} — serviços de outras empresas, que só abrem se você tocar.`}
          </p>
        </section>

        <section aria-labelledby="priv-registros">
          <h2 id="priv-registros">Registros técnicos</h2>
          <p>
            Como em qualquer site, o servidor que hospeda o site pode manter registros técnicos de acesso (como
            endereço IP, data e hora) para funcionar e se proteger de ataques. Esses registros não entram no sistema
            da loja.
          </p>
        </section>

        <section aria-labelledby="priv-lgpd">
          <h2 id="priv-lgpd">Seus direitos (LGPD)</h2>
          <p>
            A Lei Geral de Proteção de Dados (Lei nº 13.709/2018) garante a você, entre outras coisas, saber se a
            loja tem dados seus, ter acesso a eles, corrigi-los e pedir a exclusão do que a loja não for obrigada a
            guardar. Se você comprou ou negociou com a loja, seus dados de cadastro e da compra ficam no sistema
            dela, para a venda, a documentação e as obrigações legais.
          </p>
          <p>Para qualquer pedido ou dúvida sobre os seus dados, fale com a loja pelo WhatsApp.</p>
          <a className="botao" href={linkLoja} target="_blank" rel="noopener">
            Falar com a loja
          </a>
        </section>

        <p className="privacidade__data">Atualizada em 01/12/2026</p>
      </article>
    </Moldura>
  );
}
