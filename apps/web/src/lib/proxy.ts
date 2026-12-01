/**
 * Repassa /api/* e /arquivos/* para a API (FastAPI).
 *
 * O navegador só fala com o Next: o cookie de sessão fica na mesma origem
 * (sem CORS) e o endereço da API é lido em tempo de execução (API_URL).
 *
 * Com o sistema em endereço próprio (SISTEMA_URL), a sessão só existe nele: pelo site (ou
 * qualquer outro host) o cookie não vai para a API e o Set-Cookie da API não volta. O cookie já
 * sai da API sem Domain (vale só para o host que o recebeu) e com Secure em produção.
 */
import { chegouForaDoSistema } from "./enderecos";

const API_URL = process.env.API_URL ?? "http://localhost:8000";

// asaas-access-token: token do webhook do Asaas (POST /api/webhooks/asaas), conferido pela API.
const REPASSAR_IDA = ["cookie", "content-type", "accept", "user-agent", "x-forwarded-for", "asaas-access-token"];
const REPASSAR_VOLTA = [
  "content-type",
  "cache-control",
  "etag",
  "last-modified",
  "content-disposition",
  "x-content-type-options", // documentos anexados: o navegador não adivinha o tipo
];

export async function repassar(req: Request, caminho: string[], prefixo = ""): Promise<Response> {
  const origem = new URL(req.url);
  const destino = `${API_URL}${prefixo}/${caminho.map(encodeURIComponent).join("/")}${origem.search}`;

  const semSessao = chegouForaDoSistema(req.headers);
  const headers = new Headers();
  for (const nome of REPASSAR_IDA) {
    if (semSessao && nome === "cookie") continue;
    const valor = req.headers.get(nome);
    if (valor) headers.set(nome, valor);
  }
  const temCorpo = !["GET", "HEAD"].includes(req.method);

  let resposta: Response;
  try {
    resposta = await fetch(destino, {
      method: req.method,
      headers,
      body: temCorpo ? await req.arrayBuffer() : undefined,
      redirect: "manual",
      cache: "no-store",
    });
  } catch {
    return Response.json(
      { detail: "Não foi possível falar com o servidor. Tente de novo em instantes." },
      { status: 502 },
    );
  }

  const saida = new Headers();
  for (const nome of REPASSAR_VOLTA) {
    const valor = resposta.headers.get(nome);
    if (valor) saida.set(nome, valor);
  }
  if (!semSessao) {
    for (const cookie of resposta.headers.getSetCookie()) saida.append("set-cookie", cookie);
  }
  return new Response(resposta.status === 204 ? null : resposta.body, {
    status: resposta.status,
    headers: saida,
  });
}
