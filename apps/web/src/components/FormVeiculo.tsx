"use client";

import { useState } from "react";
import { ConsultaFipe, type AvaliacaoFipe } from "@/components/fipe/ConsultaFipe";
import { usePode } from "@/components/Sessao";
import { api } from "@/lib/api";
import { SITUACAO, SITUACOES_ESTOQUE, valorParaApi, valorParaCampo } from "@/lib/formato";
import type { IlustracaoEscolha, Situacao, TipoVeiculo, VeiculoDetalhe } from "@/lib/tipos";
import { EscolhaIlustracao } from "./veiculo/EscolhaIlustracao";
import { AreaTexto, Aviso, Botao, Campo, CampoValor, Selecao, useAcao } from "./ui";

const numeroOuNulo = (texto: string) => (texto.trim() ? Number(texto) : null);

/** Cadastro e edição de veículo. Na edição, a situação é mudada na própria página do veículo. */
export function FormVeiculo({
  veiculo,
  aoSalvar,
  aoCancelar,
}: {
  veiculo?: VeiculoDetalhe;
  aoSalvar: (veiculo: VeiculoDetalhe) => void;
  aoCancelar: () => void;
}) {
  const [tipo, setTipoBruto] = useState<TipoVeiculo>(veiculo?.tipo ?? "moto");
  const [ilustracao, setIlustracao] = useState<IlustracaoEscolha>(veiculo?.ilustracao_escolha ?? "automatica");
  // trocou moto ↔ carro: a silhueta escolhida do outro tipo volta para a automática
  function setTipo(novo: TipoVeiculo) {
    setTipoBruto(novo);
    if (ilustracao !== "automatica" && ilustracao !== "nenhuma" && !ilustracao.startsWith(`${novo}-`)) {
      setIlustracao("automatica");
    }
  }
  const [situacao, setSituacao] = useState<Situacao>("compra");
  const [f, setF] = useState({
    marca: veiculo?.marca ?? "",
    modelo: veiculo?.modelo ?? "",
    ano_fabricacao: veiculo?.ano_fabricacao?.toString() ?? "",
    ano_modelo: veiculo?.ano_modelo?.toString() ?? "",
    cor: veiculo?.cor ?? "",
    km: veiculo?.km?.toString() ?? "",
    placa: veiculo?.placa ?? "",
    chassi: veiculo?.chassi ?? "",
    renavam: veiculo?.renavam ?? "",
    data_compra: veiculo?.data_compra ?? "",
    observacoes: veiculo?.observacoes ?? "",
  });
  const [valorCompra, setValorCompra] = useState(valorParaCampo(veiculo?.valor_compra));
  const [precoVenda, setPrecoVenda] = useState(valorParaCampo(veiculo?.preco_venda));
  const [mostrarPreco, setMostrarPreco] = useState(veiculo?.mostrar_preco ?? false);
  const { ocupado, erro, executar } = useAcao();
  // Avaliação FIPE (opcional): o que for escolhido na consulta vai junto ao salvar.
  const pode = usePode();
  const [fipe, setFipe] = useState<(AvaliacaoFipe & { codigo: string | null }) | null>(
    veiculo?.fipe_valor
      ? {
          chave: veiculo.fipe_chave,
          valor: veiculo.fipe_valor,
          referencia: veiculo.fipe_referencia,
          descricao: veiculo.fipe_descricao,
          codigo: veiculo.fipe_codigo,
        }
      : null,
  );
  const [consultandoFipe, setConsultandoFipe] = useState(Boolean(veiculo?.fipe_valor));

  const campo = (nome: keyof typeof f) => ({
    value: f[nome],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setF((atual) => ({ ...atual, [nome]: e.target.value })),
  });

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    executar(async () => {
      const corpo: Record<string, unknown> = {
        tipo,
        marca: f.marca,
        modelo: f.modelo,
        ano_fabricacao: numeroOuNulo(f.ano_fabricacao),
        ano_modelo: numeroOuNulo(f.ano_modelo),
        cor: f.cor || null,
        km: numeroOuNulo(f.km),
        placa: f.placa || null,
        chassi: f.chassi || null,
        renavam: f.renavam || null,
        data_compra: f.data_compra || null,
        observacoes: f.observacoes || null,
        valor_compra: valorParaApi(valorCompra),
        preco_venda: valorParaApi(precoVenda),
        mostrar_preco: mostrarPreco,
        ilustracao_escolha: ilustracao,
        fipe_codigo: fipe?.codigo || null,
        fipe_valor: fipe?.valor ?? null,
        fipe_referencia: fipe?.referencia ?? null,
        fipe_descricao: fipe?.descricao ?? null,
        fipe_chave: fipe?.chave ?? null,
      };
      if (!veiculo) corpo.situacao = situacao;
      const salvo = veiculo
        ? await api<VeiculoDetalhe>(`/veiculos/${veiculo.id}`, { metodo: "PATCH", corpo })
        : await api<VeiculoDetalhe>("/veiculos", { corpo });
      aoSalvar(salvo);
    });
  }

  return (
    <form onSubmit={salvar} className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-3">
        <Selecao
          rotulo="Tipo"
          valor={tipo}
          aoMudar={setTipo}
          opcoes={[
            { valor: "moto", rotulo: "Moto" },
            { valor: "carro", rotulo: "Carro" },
          ]}
        />
        <Campo rotulo="Marca" placeholder="Honda" required {...campo("marca")} />
        <Campo rotulo="Modelo" placeholder="CG 160 Fan" required {...campo("modelo")} />
      </div>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Campo rotulo="Ano fabricação" inputMode="numeric" maxLength={4} {...campo("ano_fabricacao")} />
        <Campo rotulo="Ano modelo" inputMode="numeric" maxLength={4} {...campo("ano_modelo")} />
        <Campo rotulo="Cor" {...campo("cor")} />
        <Campo rotulo="Km" inputMode="numeric" {...campo("km")} />
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <Campo rotulo="Placa" placeholder="ABC1D23" maxLength={8} autoCapitalize="characters" {...campo("placa")} />
        <Campo rotulo="Chassi" maxLength={17} autoCapitalize="characters" {...campo("chassi")} />
        <Campo rotulo="RENAVAM" inputMode="numeric" maxLength={11} {...campo("renavam")} />
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <CampoValor
          rotulo="Valor de compra"
          valor={valorCompra}
          aoMudar={setValorCompra}
          dica="Ainda não sabe? Deixe em branco: sem ele o veículo não pode ser vendido"
        />
        <Campo rotulo="Data da compra" type="date" {...campo("data_compra")} />
        <CampoValor
          rotulo="Preço de venda"
          valor={precoVenda}
          aoMudar={setPrecoVenda}
          dica="Obrigatório para colocar à venda"
        />
      </div>
      <label className="flex items-start gap-2.5 py-1 text-sm">
        <input
          type="checkbox"
          checked={mostrarPreco}
          onChange={(e) => setMostrarPreco(e.target.checked)}
          className="mt-0.5 size-4 accent-azul"
        />
        <span>
          <span className="font-semibold">Mostrar preço no site</span>
          <span className="block text-xs text-suave">
            Desmarcado, o site mostra “Quer saber mais?” e o WhatsApp da loja no lugar do valor.
          </span>
        </span>
      </label>
      <fieldset className="min-w-0 rounded-bloco bg-gelo p-4 sm:p-5 [&>legend+*]:clear-both">
        <legend className="sobre float-left mb-1 w-full text-suave">Imagem enquanto não tem foto</legend>
        <p className="mb-3 text-sm text-suave">
          Aparece no site e nas telas até chegar a foto real{veiculo ? "" : " (as fotos entram na página do veículo, depois de cadastrar)"}.
          A primeira foto sempre passa na frente.
        </p>
        <EscolhaIlustracao
          tipo={tipo}
          marca={f.marca}
          modelo={f.modelo}
          cor={f.cor || null}
          valor={ilustracao}
          aoMudar={setIlustracao}
          desenhoUrl={veiculo?.ilustracao_url}
        />
      </fieldset>
      {/* Bloco interno (gelo, sem borda); a legenda flutua para ficar dentro do bloco, como sobretítulo */}
      <fieldset className="min-w-0 rounded-bloco bg-gelo p-4 sm:p-5 [&>legend+*]:clear-both">
        <legend className="sobre float-left mb-3 w-full text-suave">Avaliação FIPE (opcional)</legend>
        {consultandoFipe ? (
          <ConsultaFipe
            tipo={tipo}
            sugestao={{ marca: f.marca, modelo: f.modelo, ano: numeroOuNulo(f.ano_modelo) }}
            atual={fipe}
            comparar={[
              ...(pode("custos.ver") ? [{ rotulo: "Valor de compra", valor: valorParaApi(valorCompra) }] : []),
              { rotulo: "Preço de venda", valor: valorParaApi(precoVenda) },
            ]}
            aoEscolher={(r) =>
              setFipe(
                r
                  ? {
                      chave: r.chave,
                      valor: r.valor,
                      referencia: r.mes_referencia,
                      descricao: r.descricao,
                      codigo: r.codigo_fipe,
                    }
                  : null,
              )
            }
          />
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="min-w-0 flex-1 basis-56 text-sm text-suave">
              Compare a compra e o preço com a tabela FIPE do mês. Fica guardado no veículo.
            </p>
            <Botao tom="neutro" pequeno onClick={() => setConsultandoFipe(true)}>
              Consultar FIPE
            </Botao>
          </div>
        )}
      </fieldset>
      {!veiculo && (
        <Selecao
          rotulo="Situação"
          valor={situacao}
          aoMudar={setSituacao}
          opcoes={SITUACOES_ESTOQUE.map((s) => ({ valor: s, rotulo: SITUACAO[s] }))}
          className="sm:max-w-xs"
        />
      )}
      <AreaTexto rotulo="Observações" {...campo("observacoes")} />
      <Aviso>{erro}</Aviso>
      <div className="divisor flex flex-col-reverse gap-2 pt-5 sm:flex-row sm:justify-end">
        <Botao tom="secundario" onClick={aoCancelar}>
          Cancelar
        </Botao>
        <Botao type="submit" ocupado={ocupado}>
          {veiculo ? "Salvar alterações" : "Cadastrar veículo"}
        </Botao>
      </div>
    </form>
  );
}
