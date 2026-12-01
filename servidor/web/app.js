const $ = (id) => document.getElementById(id);
const canvas = $("video");
const tela = canvas.getContext("2d");

let estado = null;        // último estado enviado pelo servidor
let sessao = null;        // sessão mostrada no painel
let sessoes = [];         // histórico
let servidorOk = false;
let ultimoQuadro = 0;
let quadrosNoSegundo = 0;
let decodificando = false;
let pedindo = false;

/* ---------------------------------------------------------------- utilidades */
function el(tag, { classe, texto, ...atributos } = {}, ...filhos) {
  const n = document.createElement(tag);
  if (classe) n.className = classe;
  if (texto !== undefined) n.textContent = texto;
  for (const [k, v] of Object.entries(atributos)) n.setAttribute(k, v);
  n.append(...filhos);
  return n;
}

const pct = (v) => (v * 100).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + "%";

// As pastas do treino não têm acento; aqui entra o nome correto para a tela.
const NOMES = {
  nevo_melanocitico: "Nevo melanocítico",
  lesao_vascular: "Lesão vascular",
  ceratose_actinica: "Ceratose actínica",
};

// "carcinoma_basocelular" -> "Carcinoma basocelular"
function nome(classe) {
  const conhecido = NOMES[String(classe).toLowerCase()];
  if (conhecido) return conhecido;
  const t = String(classe).replaceAll("_", " ").toLowerCase();
  return t.charAt(0).toUpperCase() + t.slice(1);
}

const quando = (iso) =>
  new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });

function mostrarErro(texto) {
  $("erro").textContent = texto || "";
  $("erro").hidden = !texto;
}

async function api(caminho, opcoes) {
  let resposta;
  try {
    resposta = await fetch(caminho, opcoes);
  } catch {
    throw new Error("O servidor não respondeu. Ele está ligado?");
  }
  const corpo = await resposta.json().catch(() => ({}));
  if (!resposta.ok) throw new Error(corpo.detail || `Erro ${resposta.status}`);
  return corpo;
}

/* --------------------------------------------------------------- vídeo ao vivo */
async function desenhar(blob) {
  ultimoQuadro = performance.now();
  quadrosNoSegundo++;
  if (decodificando) return; // aparelho lento: pula em vez de atrasar
  decodificando = true;
  try {
    const imagem = await createImageBitmap(blob);
    if (canvas.width !== imagem.width || canvas.height !== imagem.height) {
      canvas.width = imagem.width;
      canvas.height = imagem.height;
    }
    $("m-tamanho").textContent = `${imagem.width} × ${imagem.height}`;
    tela.drawImage(imagem, 0, 0);
    imagem.close();
  } catch {
    // quadro corrompido: o próximo chega em instantes
  } finally {
    decodificando = false;
  }
}

function atualizarAoVivo() {
  const d = estado?.dispositivo;
  const conectado = servidorOk && d?.conectado;
  const comVideo = conectado && performance.now() - ultimoQuadro < 3000;

  $("aviso").hidden = comVideo;
  $("etiqueta-vivo").hidden = !comVideo;
  $("aviso-ajuda").hidden = !servidorOk || conectado;
  $("aviso-titulo").textContent = !servidorOk
    ? "Sem contato com o servidor. Tentando de novo…"
    : conectado ? "Conectado. Aguardando a imagem…" : "Aguardando o dermatoscópio";

  const c = $("conexao");
  c.dataset.estado = comVideo ? "ok" : servidorOk ? "espera" : "falha";
  c.textContent = !servidorOk ? "Servidor desconectado"
    : !conectado ? "Dermatoscópio desligado" : comVideo ? "Dermatoscópio conectado" : "Sem imagem";

  if (!conectado) $("m-sinal").textContent = "–";
  else if (typeof d.rssi === "number") {
    const q = d.rssi >= -60 ? "bom" : d.rssi >= -72 ? "médio" : "fraco";
    $("m-sinal").textContent = `${q} (${d.rssi} dBm)`;
  }
  atualizarBotao();
}

setInterval(() => {
  $("m-fps").textContent = quadrosNoSegundo ? `${quadrosNoSegundo} quadros/s` : "–";
  quadrosNoSegundo = 0;
  atualizarAoVivo();
}, 1000);

/* -------------------------------------------------------------------- captura */
function atualizarBotao() {
  const ativa = estado?.captura?.ativa;
  const b = $("capturar");
  b.disabled = pedindo || !servidorOk || !estado?.dispositivo?.conectado || Boolean(ativa);
  b.textContent = ativa ? "Capturando…" : "Iniciar captura";
}

function textoDaSessao() {
  const total = estado?.captura?.total ?? 5;
  const intervalo = estado?.captura?.intervalo_s ?? 2;
  if (!sessao) {
    return `Encoste na pele, ajuste o foco e inicie: ${total} fotos, uma a cada ${intervalo} s (${total * intervalo} s no total).`;
  }
  return {
    capturando: `Mantenha firme. ${sessao.quadros.length} de ${sessao.total} fotos recebidas.`,
    analisando: "Fotos recebidas. A IA está analisando…",
    sem_ia: "Fotos salvas no servidor.",
    erro: "Fotos salvas, mas a análise falhou.",
    incompleta: `${sessao.mensagem} Tente de novo.`,
    concluida: "Captura e análise concluídas.",
  }[sessao.estado] ?? "";
}

function desenharQuadros() {
  const total = sessao?.total ?? estado?.captura?.total ?? 5;
  const intervalo = sessao?.intervalo_s ?? estado?.captura?.intervalo_s ?? 2;
  const lista = $("quadros");
  lista.style.setProperty("--intervalo", `${intervalo}s`);

  // Sem redesenhar tudo: a animação da próxima foto não pode recomeçar.
  const chave = `${sessao?.id ?? "-"}/${total}`;
  if (lista.dataset.chave !== chave) {
    lista.dataset.chave = chave;
    lista.style.gridTemplateColumns = `repeat(${Math.min(total, 5)}, 1fr)`;
    lista.replaceChildren(...Array.from({ length: total }, (_, i) =>
      el("li", {},
        el("button", { classe: "vaga", type: "button", disabled: "", "aria-label": `Foto ${i + 1}` }),
        el("span", { texto: `${(i + 1) * intervalo} s` }))));
  }

  const recebidos = new Map((sessao?.quadros ?? []).map((q) => [q.indice, q]));
  let proxima = sessao?.estado === "capturando";
  [...lista.children].forEach((li, i) => {
    const q = recebidos.get(i + 1);
    const vaga = li.firstElementChild;
    if (q && !vaga.firstChild) {
      vaga.append(el("img", { src: q.url, alt: `Foto ${i + 1}` }));
      vaga.disabled = false;
      vaga.onclick = () => ampliar(q.url, `Foto ${i + 1}`);
      if (q.decorrido_ms != null) li.lastElementChild.textContent = `${(q.decorrido_ms / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} s`;
    }
    li.classList.toggle("cheia", Boolean(q));
    li.classList.toggle("proxima", !q && proxima);
    if (!q) proxima = false;
  });
}

function ampliar(url, alt) {
  $("foto-img").src = url;
  $("foto-img").alt = alt;
  $("foto").showModal();
}

$("capturar").addEventListener("click", async () => {
  pedindo = true;
  atualizarBotao();
  mostrarErro("");
  try {
    receberSessao(await api("/api/capturar", { method: "POST" }), true);
  } catch (e) {
    mostrarErro(e.message);
  } finally {
    pedindo = false;
    atualizarBotao();
  }
});

/* ------------------------------------------------------------------ resultado */
function barras(titulo, probabilidades) {
  const itens = Object.entries(probabilidades ?? {}).sort((a, b) => b[1] - a[1]);
  if (!itens.length) return [];
  return [el("div", { classe: "grupo" }, el("h3", { texto: titulo }), ...itens.map(([c, v]) =>
    el("div", { classe: "barra" }, el("span", { texto: nome(c) }), el("span", { texto: pct(v) }), el("i", { style: `--v:${v * 100}%` }))))];
}

function botaoAnalisar(texto) {
  const b = el("button", { classe: "botao secundario", type: "button", texto });
  const id = sessao.id;
  b.onclick = async () => {
    b.disabled = true;
    try {
      receberSessao(await api(`/api/sessoes/${id}/analisar`, { method: "POST" }));
    } catch (e) {
      mostrarErro(e.message);
      b.disabled = false;
    }
  };
  return b;
}

function desenharResultado() {
  const alvo = $("resultado");
  const p = (texto) => el("p", { classe: "suave", texto });
  if (!sessao) {
    const aviso = { nao_instalada: "A IA ainda não foi instalada no servidor. As fotos são salvas e podem ser analisadas depois.",
      carregando: "Carregando a IA…", erro: `A IA não carregou: ${estado?.ia?.mensagem}` }[estado?.ia?.estado];
    alvo.replaceChildren(p(aviso ?? "Aparece aqui depois da captura."));
    return;
  }
  const r = sessao.resultado;
  if (sessao.estado === "concluida" && r) {
    const partes = [el("div", {},
      el("p", { classe: "classe", texto: nome(r.classe) }),
      p(`Confiança do modelo: ${pct(r.confianca)}`))];
    if (r.subtipo) partes.push(p(`Subtipo mais provável: ${nome(r.subtipo)}` + (r.subtipo_confianca != null ? ` (${pct(r.subtipo_confianca)})` : "")));
    partes.push(...barras("Classes", r.probabilidades), ...barras("Subtipos", r.subtipo_probabilidades));
    if (r.por_quadro?.length) {
      partes.push(el("div", { classe: "grupo" }, el("h3", { texto: "Por foto" }),
        ...r.por_quadro.map((q, i) => p(`Foto ${i + 1}: ${nome(q.classe)} (${pct(q.confianca)})`))));
    }
    alvo.replaceChildren(...partes);
  } else if (sessao.estado === "sem_ia") {
    const partes = [p("A IA ainda não foi instalada no servidor. As fotos ficaram salvas.")];
    if (estado?.ia?.estado === "pronta") partes.push(botaoAnalisar("Analisar agora"));
    alvo.replaceChildren(...partes);
  } else if (sessao.estado === "erro") {
    alvo.replaceChildren(p(sessao.mensagem), botaoAnalisar("Tentar analisar de novo"));
  } else {
    alvo.replaceChildren(p({ analisando: "Analisando as fotos…", capturando: "Aguardando as fotos…" }[sessao.estado] ?? "Sem resultado para esta captura."));
  }
}

/* ------------------------------------------------------------------ histórico */
function resumo(s) {
  if (s.estado === "concluida" && s.resultado) return `${nome(s.resultado.classe)} (${pct(s.resultado.confianca)})`;
  return { capturando: "Capturando…", analisando: "Analisando…", sem_ia: "Aguardando a IA", erro: "Análise falhou", incompleta: "Incompleta" }[s.estado];
}

function desenharLista() {
  $("lista-vazia").hidden = sessoes.length > 0;
  $("lista").replaceChildren(...sessoes.map((s) => {
    const mini = s.quadros[0]
      ? el("img", { classe: "mini", src: s.quadros[0].url, alt: "", loading: "lazy" })
      : el("span", { classe: "mini" });
    const b = el("button", { classe: "item", type: "button", "aria-current": String(s.id === sessao?.id) }, mini,
      el("span", {}, el("strong", { texto: resumo(s) }), el("span", { classe: "suave", texto: quando(s.criada_em) })));
    b.onclick = () => { receberSessao(s, true); window.scrollTo({ top: 0, behavior: "smooth" }); };
    return el("li", {}, b);
  }));
}

function receberSessao(nova, mostrar = false) {
  const i = sessoes.findIndex((s) => s.id === nova.id);
  if (i >= 0) sessoes[i] = nova; else sessoes = [nova, ...sessoes];
  // Captura nova (inclusive pelo botão do aparelho) passa a ser a exibida.
  if (mostrar || nova.estado === "capturando" || sessao?.id === nova.id) sessao = nova;
  if (estado) {
    const ativa = estado.captura.ativa;
    if (nova.estado === "capturando") estado.captura.ativa = nova;
    else if (ativa?.id === nova.id) estado.captura.ativa = null;
  }
  desenharTudo();
}

function desenharTudo() {
  $("captura-titulo").textContent = sessao ? `Captura de ${quando(sessao.criada_em)}` : "Captura";
  $("captura-texto").textContent = textoDaSessao();
  desenharQuadros();
  desenharResultado();
  desenharLista();
  atualizarBotao();
}

/* -------------------------------------------------------- ligação com o servidor */
let espera = 500;

function conectar() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/visualizador`);
  ws.binaryType = "blob";
  ws.onopen = async () => {
    servidorOk = true;
    espera = 500;
    try {
      const [e, lista] = await Promise.all([api("/api/estado"), api("/api/sessoes")]);
      estado = e;
      $("endereco").textContent = e.url;
      sessoes = lista;
      if (e.captura.ativa) sessao = e.captura.ativa;
      else if (sessao) sessao = lista.find((s) => s.id === sessao.id) ?? sessao;
      desenharTudo();
    } catch (erro) {
      mostrarErro(erro.message);
    }
    atualizarAoVivo();
  };
  ws.onmessage = ({ data }) => {
    if (data instanceof Blob) return void desenhar(data);
    const msg = JSON.parse(data);
    if (msg.tipo === "estado") {
      estado = { ...msg.estado };
      atualizarAoVivo();
      if (!sessao) desenharTudo();
    } else if (msg.tipo === "sessao") {
      receberSessao(msg.sessao);
    }
  };
  ws.onclose = () => {
    servidorOk = false;
    atualizarAoVivo();
    setTimeout(conectar, espera);
    espera = Math.min(espera * 2, 5000);
  };
}

desenharTudo();
conectar();
