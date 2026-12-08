const $ = (id) => document.getElementById(id);
const canvas = $("video");
const tela = canvas.getContext("2d");

let usuario = null;       // quem entrou
let estado = null;        // último estado enviado pelo servidor
let sessao = null;        // exame mostrado no painel de captura
let servidorOk = false;
let ws = null;
let ultimoQuadro = 0;
let quadrosNoSegundo = 0;
let decodificando = false;
let pedindo = false;
let pacientes = [];       // para os seletores
let medicos = [];
let exameAberto = null;   // exame da página de exame
let laudoAtual = null;    // exame do laudo aberto

/* ---------------------------------------------------------------- utilidades */
function el(tag, { classe, texto, ...atributos } = {}, ...filhos) {
  const n = document.createElement(tag);
  if (classe) n.className = classe;
  if (texto !== undefined) n.textContent = texto;
  for (const [k, v] of Object.entries(atributos)) if (v !== undefined && v !== false) n.setAttribute(k, v === true ? "" : v);
  n.append(...filhos.filter((f) => f !== null && f !== undefined && f !== false));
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
const dataHora = (iso) =>
  new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
const dataBr = (iso) => (iso ? iso.slice(0, 10).split("-").reverse().join("/") : "–");
const hojeIso = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);

const ESTADOS = {
  capturando: "Capturando…", analisando: "Analisando…", sem_ia: "Aguardando a IA",
  erro: "Análise falhou", incompleta: "Incompleta", concluida: "Concluído",
};
const PARECER = { concorda: "Concorda com a IA", discorda: "Discorda da IA", inconclusivo: "Inconclusivo" };
const PARECER_CURTO = { concorda: "Médico concorda", discorda: "Médico discorda", inconclusivo: "Inconclusivo" };

function adiar(fn, ms) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

function mostrarErro(texto) {
  $("erro").textContent = texto || "";
  $("erro").hidden = !texto;
}

let tempoRecado;
function recado(texto) {
  const r = $("recado");
  r.textContent = texto;
  r.hidden = false;
  clearTimeout(tempoRecado);
  tempoRecado = setTimeout(() => { r.hidden = true; }, 4500);
}

class ErroApi extends Error {
  constructor(mensagem, status, campo) {
    super(mensagem);
    this.status = status;
    this.campo = campo;
  }
}

async function api(caminho, { json, ...opcoes } = {}) {
  if (json !== undefined) {
    opcoes.body = JSON.stringify(json);
    opcoes.headers = { "content-type": "application/json" };
  }
  let resposta;
  try {
    resposta = await fetch(caminho, opcoes);
  } catch {
    throw new ErroApi("O servidor não respondeu. Ele está ligado?", 0);
  }
  const corpo = await resposta.json().catch(() => ({}));
  if (resposta.status === 401 && caminho !== "/api/entrar" && usuario) mostrarEntrada("Sua sessão expirou. Entre de novo.");
  if (!resposta.ok) throw new ErroApi(corpo.detail || `Erro ${resposta.status}`, resposta.status, corpo.campo);
  return corpo;
}

function confirmar(titulo, texto, botao = "Excluir") {
  const d = $("dlg-confirmar");
  $("confirmar-titulo").textContent = titulo;
  $("confirmar-texto").textContent = texto;
  $("confirmar-sim").textContent = botao;
  d.returnValue = "";
  d.showModal();
  return new Promise((ok) => d.addEventListener("close", () => ok(d.returnValue === "sim"), { once: true }));
}

function ampliar(url, alt) {
  $("foto-img").src = url;
  $("foto-img").alt = alt;
  $("foto").showModal();
}

document.querySelectorAll("[data-fechar]").forEach((b) => { b.onclick = () => b.closest("dialog").close(); });

/* ------------------------------------------------------------------- entrada */
function mostrarEntrada(mensagem = "") {
  usuario = null;
  $("tela-app").hidden = true;
  $("tela-entrada").hidden = false;
  document.querySelectorAll("dialog[open]").forEach((d) => d.close());
  const f = $("form-entrar");
  f.reset(); // volta ao login de teste
  const erro = f.querySelector(".erro");
  erro.textContent = mensagem;
  erro.hidden = !mensagem;
  ws?.close();
}

$("form-entrar").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.currentTarget;
  const erro = f.querySelector(".erro");
  const botao = f.querySelector("button.botao");
  erro.hidden = true;
  botao.disabled = true;
  try {
    usuario = await api("/api/entrar", { method: "POST", json: { login: f.login.value, senha: f.senha.value } });
    await iniciarApp();
  } catch (er) {
    erro.textContent = er.message;
    erro.hidden = false;
  } finally {
    botao.disabled = false;
  }
});

$("criar-conta").onclick = () => $("dlg-prototipo").showModal();

$("sair").onclick = async () => {
  await api("/api/sair", { method: "POST" }).catch(() => {});
  mostrarEntrada();
};

async function iniciarApp() {
  $("tela-entrada").hidden = true;
  $("tela-app").hidden = false;
  $("usuario-nome").textContent = usuario.nome;
  $("qr").src = "/api/qr.svg";
  await carregarOpcoes().catch((e) => recado(e.message));
  conectar();
  navegar();
}

/* ------------------------------------------------------------------- páginas */
function rota() {
  const [, aba = "captura", id] = location.hash.split("/");
  const valida = ["captura", "exames", "exame", "pacientes", "paciente", "medicos"].includes(aba);
  return { aba: valida ? aba : "captura", id: id ? decodeURIComponent(id) : null };
}

function navegar() {
  if (!usuario) return;
  const { aba, id } = rota();
  document.querySelectorAll("[data-pagina]").forEach((s) => { s.hidden = s.dataset.pagina !== aba; });
  const principal = { exame: "exames", paciente: "pacientes" }[aba] ?? aba;
  document.querySelectorAll(".abas a").forEach((a) => {
    if (a.dataset.aba === principal) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  if (aba !== "captura") window.scrollTo({ top: 0 });
  const acoes = {
    captura: () => { preencherSeletores(); desenharCaptura(); },
    exames: carregarExames,
    exame: () => abrirExame(id),
    pacientes: carregarPacientes,
    paciente: () => abrirFicha(id),
    medicos: carregarMedicos,
  };
  Promise.resolve(acoes[aba]()).catch((e) => recado(e.message));
}
window.addEventListener("hashchange", navegar);

// Atualiza a página aberta quando um exame muda (sem perder o que está sendo digitado).
const recarregarPagina = adiar(() => {
  const { aba, id } = rota();
  if (aba === "exames") carregarExames().catch(() => {});
  if (aba === "paciente") abrirFicha(id).catch(() => {});
}, 400);

/* -------------------------------------------------------- pacientes e médicos */
async function carregarOpcoes() {
  [pacientes, medicos] = await Promise.all([api("/api/pacientes"), api("/api/medicos")]);
  preencherSeletores();
}

function opcoes(select, lista, vazio, rotulo, selecionado) {
  select.replaceChildren(el("option", { value: "", texto: vazio }),
    ...lista.map((x) => el("option", { value: x.id, texto: rotulo(x) })));
  select.value = selecionado != null && lista.some((x) => x.id === Number(selecionado)) ? String(selecionado) : "";
}

const rotuloPaciente = (p) => `${p.nome} · ${p.cpf}`;
const rotuloMedico = (m) => `${m.nome} · CRM ${m.crm}`;

function preencherSeletores() {
  opcoes($("cap-paciente"), pacientes, "Escolha o paciente…", rotuloPaciente, $("cap-paciente").value);
  const medicoAtual = $("cap-medico").value || usuario?.medico_id;
  opcoes($("cap-medico"), medicos, "Sem médico responsável", rotuloMedico, medicoAtual);
  atualizarBotao();
}

function iniciais(nomeCompleto) {
  const partes = nomeCompleto.replace(/^(dra?\.)\s+/i, "").split(/\s+/);
  return ((partes[0]?.[0] ?? "") + (partes.length > 1 ? partes.at(-1)[0] : "")).toUpperCase();
}

async function carregarPacientes() {
  const busca = $("busca-pacientes").value.trim();
  const lista = await api(`/api/pacientes?busca=${encodeURIComponent(busca)}`);
  $("pacientes-vazio").hidden = lista.length > 0;
  $("lista-pacientes").replaceChildren(...lista.map((p) => el("li", {},
    el("a", { classe: "item pessoa", href: `#/paciente/${p.id}` },
      el("span", { classe: "avatar", texto: iniciais(p.nome), "aria-hidden": "true" }),
      el("span", { classe: "item-texto" },
        el("strong", { texto: p.nome }),
        el("span", { classe: "suave", texto: `CPF ${p.cpf} · ${p.idade} anos` }),
        el("span", { classe: "suave", texto: p.n_exames ? `${p.n_exames} exame(s) · último em ${dataBr(p.ultimo_exame)}` : "Nenhum exame" }))))));
}

async function carregarMedicos() {
  const busca = $("busca-medicos").value.trim();
  const lista = await api(`/api/medicos?busca=${encodeURIComponent(busca)}`);
  $("medicos-vazio").hidden = lista.length > 0;
  $("lista-medicos").replaceChildren(...lista.map((m) => {
    const b = el("button", { classe: "item pessoa", type: "button" },
      el("span", { classe: "avatar", texto: iniciais(m.nome), "aria-hidden": "true" }),
      el("span", { classe: "item-texto" },
        el("strong", { texto: m.nome }),
        el("span", { texto: `CRM ${m.crm}` }),
        el("span", { classe: "suave", texto: `CPF ${m.cpf} · ${m.idade} anos · ${m.n_exames} exame(s)` })));
    b.onclick = () => abrirFormPessoa("medico", m.id);
    return el("li", {}, b);
  }));
}

$("busca-pacientes").addEventListener("input", adiar(() => carregarPacientes().catch((e) => recado(e.message)), 250));
$("busca-medicos").addEventListener("input", adiar(() => carregarMedicos().catch((e) => recado(e.message)), 250));
$("novo-paciente").onclick = () => abrirFormPessoa("paciente", null, (p) => { location.hash = `#/paciente/${p.id}`; });
$("novo-medico").onclick = () => abrirFormPessoa("medico");
$("cap-novo-paciente").onclick = () => abrirFormPessoa("paciente", null, (p) => {
  $("cap-paciente").value = String(p.id);
  atualizarBotao();
});

/* Formulário de paciente/médico (o mesmo para criar e editar) */
let formPessoa = null;

function limparErros(f) {
  f.querySelectorAll("[aria-invalid]").forEach((c) => c.removeAttribute("aria-invalid"));
  f.querySelector(".erro").hidden = true;
}

async function abrirFormPessoa(tipo, id = null, aoSalvar = null) {
  const f = $("form-pessoa");
  f.reset();
  limparErros(f);
  const rotulo = tipo === "medico" ? "médico" : "paciente";
  $("pessoa-titulo").textContent = `${id ? "Editar" : "Novo"} ${rotulo}`;
  $("campo-crm").hidden = tipo !== "medico";
  $("pessoa-excluir").hidden = !id || tipo !== "medico";
  f.nascimento.max = hojeIso();
  if (id) {
    const p = await api(`/api/${tipo}s/${id}`);
    f.nome.value = p.nome;
    f.cpf.value = p.cpf_completo;
    f.nascimento.value = p.nascimento;
    if (tipo === "medico") f.crm.value = p.crm;
  }
  formPessoa = { tipo, id, aoSalvar };
  $("dlg-pessoa").showModal();
  f.nome.focus();
}

// CPF vai sendo formatado enquanto é digitado: 00000000000 -> 000.000.000-00
$("form-pessoa").cpf.addEventListener("input", (e) => {
  const d = e.target.value.replace(/\D/g, "").slice(0, 11);
  e.target.value = d.replace(/^(\d{3})(\d)/, "$1.$2").replace(/^(\d{3})\.(\d{3})(\d)/, "$1.$2.$3").replace(/\.(\d{3})(\d{1,2})$/, ".$1-$2");
});

$("form-pessoa").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.currentTarget;
  const { tipo, id, aoSalvar } = formPessoa;
  limparErros(f);
  const dados = { nome: f.nome.value, cpf: f.cpf.value, nascimento: f.nascimento.value, crm: tipo === "medico" ? f.crm.value : "" };
  const botao = f.querySelector("button:not([type])");
  botao.disabled = true;
  try {
    const salvo = await api(id ? `/api/${tipo}s/${id}` : `/api/${tipo}s`, { method: id ? "PUT" : "POST", json: dados });
    $("dlg-pessoa").close();
    recado(id ? "Cadastro atualizado." : "Cadastro criado.");
    await carregarOpcoes();
    if (aoSalvar) aoSalvar(salvo);
    else navegar();
  } catch (er) {
    const erro = f.querySelector(".erro");
    erro.textContent = er.message;
    erro.hidden = false;
    const campo = er.campo && f.elements[er.campo];
    if (campo) {
      campo.setAttribute("aria-invalid", "true");
      campo.focus();
    }
  } finally {
    botao.disabled = false;
  }
});

$("pessoa-excluir").onclick = async () => {
  const { id } = formPessoa;
  const f = $("form-pessoa");
  if (!(await confirmar("Excluir médico?", `${f.nome.value} será removido do sistema.`))) return;
  try {
    await api(`/api/medicos/${id}`, { method: "DELETE" });
    $("dlg-pessoa").close();
    recado("Médico excluído.");
    await carregarOpcoes();
    navegar();
  } catch (er) {
    const erro = f.querySelector(".erro");
    erro.textContent = er.message;
    erro.hidden = false;
  }
};

/* Ficha do paciente */
async function abrirFicha(id) {
  const p = await api(`/api/pacientes/${id}`);
  const novaCaptura = el("button", { classe: "botao compacto", type: "button", texto: "Nova captura" });
  novaCaptura.onclick = () => {
    $("cap-paciente").value = String(p.id);
    location.hash = "#/captura";
  };
  const editar = el("button", { classe: "botao secundario compacto", type: "button", texto: "Editar" });
  editar.onclick = () => abrirFormPessoa("paciente", p.id, () => abrirFicha(p.id));
  const excluir = el("button", { classe: "botao perigo compacto", type: "button", texto: "Excluir" });
  excluir.onclick = async () => {
    const n = p.exames.length;
    const texto = `Isso apaga o cadastro de ${p.nome}${n ? ` e ${n} exame(s) com as fotos` : ""}. Não dá para desfazer.`;
    if (!(await confirmar("Excluir paciente?", texto))) return;
    try {
      await api(`/api/pacientes/${p.id}`, { method: "DELETE" });
      recado("Paciente e exames excluídos.");
      if ($("cap-paciente").value === String(p.id)) $("cap-paciente").value = "";
      await carregarOpcoes();
      location.hash = "#/pacientes";
    } catch (er) {
      recado(er.message);
    }
  };

  $("ficha").replaceChildren(
    el("a", { classe: "voltar", href: "#/pacientes", texto: "← Pacientes" }),
    el("div", { classe: "ficha-topo cartao" },
      el("span", { classe: "avatar grande", texto: iniciais(p.nome), "aria-hidden": "true" }),
      el("div", { classe: "ficha-dados" },
        el("h2", { classe: "titulo-pagina", texto: p.nome }),
        el("dl", { classe: "dados" },
          el("div", {}, el("dt", { texto: "CPF" }), el("dd", { texto: p.cpf })),
          el("div", {}, el("dt", { texto: "Nascimento" }), el("dd", { texto: `${dataBr(p.nascimento)} (${p.idade} anos)` })),
          el("div", {}, el("dt", { texto: "Cadastrado em" }), el("dd", { texto: dataBr(p.criado_em) })))),
      el("div", { classe: "ficha-acoes" }, novaCaptura, editar, excluir)),
    el("h3", { classe: "subtitulo", texto: `Exames (${p.exames.length})` }),
    p.exames.length
      ? el("ul", { classe: "lista linha-do-tempo" }, ...p.exames.map((s) => itemExame(s, true)))
      : el("p", { classe: "vazio", texto: "Nenhum exame ainda. Use “Nova captura”." }));
}

/* --------------------------------------------------------------------- exames */
function resumo(s) {
  if (s.estado === "concluida" && s.resultado) return `${nome(s.resultado.classe)} (${pct(s.resultado.confianca)})`;
  return ESTADOS[s.estado];
}

function etiquetas(s) {
  const lista = [];
  if (s.resultado?.classe === "encaminhar_ao_dermatologista") lista.push(el("span", { classe: "etiqueta alerta", texto: "Encaminhar" }));
  if (s.parecer) lista.push(el("span", { classe: `etiqueta ${s.parecer}`, texto: PARECER_CURTO[s.parecer] }));
  else if (s.estado === "concluida") lista.push(el("span", { classe: "etiqueta pendente", texto: "Sem parecer" }));
  return el("span", { classe: "etiquetas" }, ...lista);
}

function itemExame(s, naFicha = false) {
  const mini = s.quadros[0]
    ? el("img", { classe: "mini", src: s.quadros[0].url, alt: "", loading: "lazy" })
    : el("span", { classe: "mini" });
  const titulo = naFicha ? dataHora(s.criada_em) : s.paciente?.nome ?? "Sem paciente";
  const detalhe = naFicha ? s.local_lesao || "Local não informado" : [dataHora(s.criada_em), s.local_lesao].filter(Boolean).join(" · ");
  return el("li", {}, el("a", { classe: "item", href: `#/exame/${s.id}` }, mini,
    el("span", { classe: "item-texto" },
      el("strong", { texto: titulo, classe: s.paciente || naFicha ? undefined : "sem-paciente" }),
      el("span", { classe: "suave", texto: detalhe }),
      el("span", { texto: resumo(s) }),
      etiquetas(s))));
}

async function carregarExames() {
  const sem = $("filtro-exames").value === "sem";
  const lista = await api(`/api/sessoes?limite=200${sem ? "&sem_paciente=true" : ""}`);
  $("exames-vazio").hidden = lista.length > 0;
  $("lista-exames").replaceChildren(...lista.map((s) => itemExame(s)));
}
$("filtro-exames").onchange = () => carregarExames().catch((e) => recado(e.message));

function barras(titulo, probabilidades) {
  const itens = Object.entries(probabilidades ?? {}).sort((a, b) => b[1] - a[1]);
  if (!itens.length) return [];
  return [el("div", { classe: "grupo" }, el("h3", { texto: titulo }), ...itens.map(([c, v]) =>
    el("div", { classe: "barra" }, el("span", { texto: nome(c) }), el("span", { texto: pct(v) }), el("i", { style: `--v:${v * 100}%` }))))];
}

function botaoAnalisar(s, texto) {
  const b = el("button", { classe: "botao secundario", type: "button", texto });
  b.onclick = async () => {
    b.disabled = true;
    try {
      receberSessao(await api(`/api/sessoes/${s.id}/analisar`, { method: "POST" }));
    } catch (e) {
      recado(e.message);
      b.disabled = false;
    }
  };
  return b;
}

function blocoResultado(s) {
  const p = (texto) => el("p", { classe: "suave", texto });
  const r = s.resultado;
  if (s.estado === "concluida" && r) {
    const partes = [el("div", {},
      el("p", { classe: `classe ${r.classe === "encaminhar_ao_dermatologista" ? "alerta" : ""}`, texto: nome(r.classe) }),
      p(`Confiança do modelo: ${pct(r.confianca)}`))];
    if (r.subtipo) partes.push(p(`Subtipo mais provável: ${nome(r.subtipo)}` + (r.subtipo_confianca != null ? ` (${pct(r.subtipo_confianca)})` : "")));
    partes.push(...barras("Classes", r.probabilidades), ...barras("Subtipos", r.subtipo_probabilidades));
    if (r.por_quadro?.length) {
      partes.push(el("div", { classe: "grupo" }, el("h3", { texto: "Por foto" }),
        ...r.por_quadro.map((q, i) => p(`Foto ${i + 1}: ${nome(q.classe)} (${pct(q.confianca)})`))));
    }
    return partes;
  }
  if (s.estado === "sem_ia") {
    const partes = [p("A IA ainda não foi instalada no servidor. As fotos ficaram salvas.")];
    if (estado?.ia?.estado === "pronta") partes.push(botaoAnalisar(s, "Analisar agora"));
    return partes;
  }
  if (s.estado === "erro") return [p(s.mensagem), botaoAnalisar(s, "Tentar analisar de novo")];
  if (s.estado === "incompleta") return [p(s.mensagem || "Faltaram fotos nesta captura.")];
  return [p({ analisando: "Analisando as fotos…", capturando: "Aguardando as fotos…" }[s.estado] ?? "Sem resultado para este exame.")];
}

function cartao(titulo, ...filhos) {
  return el("section", { classe: "cartao" }, el("h3", { classe: "cartao-titulo", texto: titulo }), ...filhos);
}

async function abrirExame(id) {
  let s;
  try {
    s = await api(`/api/sessoes/${encodeURIComponent(id)}`);
  } catch (e) {
    $("exame").replaceChildren(el("a", { classe: "voltar", href: "#/exames", texto: "← Exames" }), el("p", { classe: "vazio", texto: e.message }));
    return;
  }
  const f = el("form", { classe: "cartao formulario", id: "form-exame", novalidate: true },
    el("h3", { classe: "cartao-titulo", texto: "Dados do exame" }),
    el("label", { classe: "campo" }, el("span", { texto: "Paciente" }), el("select", { name: "paciente_id" })),
    el("label", { classe: "campo" }, el("span", { texto: "Médico responsável" }), el("select", { name: "medico_id" })),
    el("label", { classe: "campo" }, el("span", { texto: "Local da lesão" }),
      el("input", { name: "local_lesao", maxlength: "80", list: "locais", placeholder: "Ex.: costas, ombro esquerdo" })),
    el("fieldset", { classe: "parecer", id: "bloco-parecer" },
      el("legend", { texto: "Parecer do médico" }),
      el("div", { classe: "opcoes" },
        ...[["", "Sem parecer"], ["concorda", "Concordo com a IA"], ["discorda", "Discordo da IA"], ["inconclusivo", "Inconclusivo"]].map(([v, t]) =>
          el("label", { classe: "opcao" }, el("input", { type: "radio", name: "parecer", value: v }), el("span", { texto: t })))),
      el("label", { classe: "campo" }, el("span", { texto: "Observações e conduta" }),
        el("textarea", { name: "parecer_texto", maxlength: "600", rows: "4", placeholder: "Ex.: bordas regulares; acompanhar em 6 meses." })),
      el("p", { classe: "suave", id: "parecer-aviso" })),
    el("p", { classe: "erro", role: "alert", hidden: true }),
    el("button", { classe: "botao", texto: "Salvar" }));
  f.addEventListener("submit", salvarExame);

  const laudo = el("button", { classe: "botao", type: "button", id: "abrir-laudo", texto: "Ver laudo" });
  laudo.onclick = () => abrirLaudo(exameAberto);
  const excluir = el("button", { classe: "botao perigo", type: "button", texto: "Excluir exame" });
  excluir.onclick = excluirExame;

  $("exame").replaceChildren(
    el("a", { classe: "voltar", id: "exame-voltar" }),
    el("div", { classe: "cabecalho" },
      el("h2", { classe: "titulo-pagina", texto: `Exame de ${dataHora(s.criada_em)}` }),
      el("span", { classe: "etiqueta", id: "exame-estado" })),
    el("div", { classe: "exame-grade" },
      el("div", { classe: "coluna" },
        cartao("Fotos", el("div", { classe: "fotos", id: "exame-fotos" })),
        cartao("Resultado da IA", el("div", { classe: "resultado", id: "exame-resultado" }),
          el("p", { classe: "ressalva", texto: "Protótipo acadêmico (TCC). Não é diagnóstico e não substitui a avaliação de um dermatologista." }))),
      el("div", { classe: "coluna" }, f,
        el("section", { classe: "cartao acoes-exame" }, el("p", { classe: "suave", id: "laudo-aviso" }), laudo, excluir))));
  preencherFormExame(s);
  atualizarExame(s);
}

function preencherFormExame(s) {
  const f = $("form-exame");
  opcoes(f.paciente_id, pacientes, "Sem paciente", rotuloPaciente, s.paciente_id);
  opcoes(f.medico_id, medicos, "Sem médico responsável", rotuloMedico, s.medico_id);
  f.local_lesao.value = s.local_lesao;
  f.parecer.value = s.parecer ?? "";
  f.parecer_texto.value = s.parecer_texto;
}

function atualizarExame(s) {
  exameAberto = s;
  const voltar = $("exame-voltar");
  voltar.href = s.paciente ? `#/paciente/${s.paciente.id}` : "#/exames";
  voltar.textContent = s.paciente ? `← Ficha de ${s.paciente.nome}` : "← Exames";
  const etiqueta = $("exame-estado");
  etiqueta.textContent = ESTADOS[s.estado];
  etiqueta.className = `etiqueta ${s.estado === "concluida" ? "concorda" : s.estado === "erro" || s.estado === "incompleta" ? "alerta" : "pendente"}`;

  const fotos = $("exame-fotos");
  if (s.quadros.length) {
    fotos.replaceChildren(...s.quadros.map((q) => {
      const b = el("button", { classe: "foto", type: "button", "aria-label": `Ampliar foto ${q.indice}` },
        el("img", { src: q.url, alt: `Foto ${q.indice}` }));
      b.onclick = () => ampliar(q.url, `Foto ${q.indice}`);
      return b;
    }));
  } else {
    fotos.replaceChildren(el("p", { classe: "suave", texto: "Sem fotos." }));
  }
  $("exame-resultado").replaceChildren(...blocoResultado(s));

  const temResultado = s.estado === "concluida";
  $("bloco-parecer").disabled = !temResultado;
  $("parecer-aviso").textContent = !temResultado
    ? "O parecer fica disponível depois do resultado da IA."
    : s.parecer_em ? `Registrado em ${dataHora(s.parecer_em)}.` : "";

  const podeLaudo = Boolean(s.paciente) && !["capturando", "analisando"].includes(s.estado);
  $("abrir-laudo").disabled = !podeLaudo;
  $("laudo-aviso").textContent = !s.paciente ? "Vincule um paciente para emitir o laudo."
    : podeLaudo ? "Laudo para imprimir, salvar em PDF ou enviar." : "Aguarde o fim da captura.";
}

async function salvarExame(e) {
  e.preventDefault();
  const f = e.currentTarget;
  const erro = f.querySelector(".erro");
  erro.hidden = true;
  const dados = {
    paciente_id: f.paciente_id.value ? Number(f.paciente_id.value) : null,
    medico_id: f.medico_id.value ? Number(f.medico_id.value) : null,
    local_lesao: f.local_lesao.value,
  };
  if (!$("bloco-parecer").disabled) {
    dados.parecer = f.parecer.value || null;
    dados.parecer_texto = f.parecer_texto.value;
  }
  const botao = f.querySelector("button.botao");
  botao.disabled = true;
  try {
    const s = await api(`/api/sessoes/${exameAberto.id}`, { method: "PATCH", json: dados });
    recado("Exame salvo.");
    preencherFormExame(s);
    atualizarExame(s);
  } catch (er) {
    erro.textContent = er.message;
    erro.hidden = false;
  } finally {
    botao.disabled = false;
  }
}

async function excluirExame() {
  const s = exameAberto;
  const de = s.paciente ? ` de ${s.paciente.nome}` : "";
  if (!(await confirmar("Excluir exame?", `O exame${de} de ${dataHora(s.criada_em)} e as fotos serão apagados.`))) return;
  try {
    await api(`/api/sessoes/${s.id}`, { method: "DELETE" });
    recado("Exame excluído.");
    if (sessao?.id === s.id) sessao = null;
    location.hash = s.paciente ? `#/paciente/${s.paciente.id}` : "#/exames";
  } catch (er) {
    recado(er.message);
  }
}

/* ---------------------------------------------------------------------- laudo */
const RESSALVA = "Protótipo acadêmico (TCC). O resultado da IA é uma triagem e não é diagnóstico: não substitui a avaliação "
  + "presencial de um dermatologista. Desempenho medido em imagens dermatoscópicas do HAM10000; com as imagens deste aparelho ainda não foi avaliado.";

function laudoHtml(s) {
  const campo = (rotulo, valor) => el("div", {}, el("dt", { texto: rotulo }), el("dd", { texto: valor }));
  const r = s.resultado;
  const p = s.paciente;
  const m = s.medico;
  const resultado = r
    ? [el("p", { classe: "laudo-classe", texto: nome(r.classe) }),
      el("p", { classe: "laudo-suave", texto: `Confiança do modelo: ${pct(r.confianca)}` }),
      r.subtipo ? el("p", { texto: `Subtipo mais provável: ${nome(r.subtipo)}${r.subtipo_confianca != null ? ` (${pct(r.subtipo_confianca)})` : ""}` }) : null,
      el("div", { classe: "laudo-barras" }, ...Object.entries(r.subtipo_probabilidades ?? r.probabilidades ?? {})
        .sort((a, b) => b[1] - a[1])
        .map(([c, v]) => el("div", { classe: "barra" }, el("span", { texto: nome(c) }), el("span", { texto: pct(v) }), el("i", { style: `--v:${v * 100}%` }))))]
    : [el("p", { classe: "laudo-suave", texto: s.mensagem || "Este exame ainda não tem resultado da IA." })];
  const parecer = s.parecer
    ? [el("p", { classe: "laudo-parecer", texto: PARECER[s.parecer] }),
      s.parecer_texto ? el("p", { texto: s.parecer_texto }) : null,
      s.parecer_em ? el("p", { classe: "laudo-suave", texto: `Registrado em ${dataHora(s.parecer_em)}` }) : null]
    : [el("p", { classe: "laudo-suave", texto: "Ainda sem parecer registrado." })];

  return el("article", { classe: "laudo" },
    el("header", {}, el("h1", { texto: "Laudo de dermatoscopia" }),
      el("p", { classe: "laudo-suave", texto: "Dermatoscópio de baixo custo com triagem por IA · protótipo acadêmico (TCC)" })),
    el("section", {}, el("h2", { texto: "Paciente" }), el("dl", { classe: "col3" },
      campo("Nome", p?.nome ?? "Sem paciente"), campo("CPF", p?.cpf ?? "–"),
      campo("Nascimento", p ? `${dataBr(p.nascimento)} (${p.idade} anos)` : "–"))),
    el("section", {}, el("h2", { texto: "Exame" }), el("dl", { classe: "col2" },
      campo("Data", dataHora(s.criada_em)), campo("Local da lesão", s.local_lesao || "Não informado"),
      campo("Médico responsável", m?.nome ?? "Não informado"), campo("CRM", m?.crm ?? "–"))),
    el("section", {}, el("h2", { texto: "Imagens capturadas" }), el("div", { classe: "laudo-fotos" },
      ...s.quadros.map((q) => el("figure", {}, el("img", { src: q.url, alt: `Foto ${q.indice}` }), el("figcaption", { texto: `Foto ${q.indice}` }))))),
    el("section", {}, el("h2", { texto: "Resultado da IA" }), ...resultado),
    el("section", {}, el("h2", { texto: "Parecer do médico" }), ...parecer),
    el("div", { classe: "assinatura" }, el("span", { texto: m ? `${m.nome} · CRM ${m.crm}` : "Médico responsável" })),
    el("p", { classe: "laudo-ressalva", texto: RESSALVA }),
    el("footer", { texto: `Exame ${s.id} · emitido em ${dataHora(new Date().toISOString())} por ${usuario.nome}` }));
}

function textoLaudo(s) {
  const r = s.resultado;
  const linhas = [
    "Laudo de dermatoscopia (protótipo TCC)",
    `Paciente: ${s.paciente.nome} (CPF ${s.paciente.cpf})`,
    `Exame: ${dataHora(s.criada_em)}${s.local_lesao ? ` · ${s.local_lesao}` : ""}`,
    r ? `Resultado da IA: ${nome(r.classe)} (${pct(r.confianca)})${r.subtipo ? ` · subtipo provável: ${nome(r.subtipo)}` : ""}`
      : "Resultado da IA: ainda não disponível",
    `Parecer médico: ${s.parecer ? PARECER[s.parecer] + (s.parecer_texto ? ` · ${s.parecer_texto}` : "") : "não registrado"}`,
  ];
  if (s.medico) linhas.push(`Médico: ${s.medico.nome} · CRM ${s.medico.crm}`);
  linhas.push("", "O PDF do laudo segue em anexo.", "Triagem por IA em protótipo acadêmico: não é diagnóstico.");
  return linhas.join("\n");
}

const urlPdf = (s, baixar) => `/api/sessoes/${s.id}/laudo.pdf${baixar ? "?baixar=1" : ""}`;

const podeCompartilharArquivo = (() => {
  try {
    return Boolean(navigator.canShare?.({ files: [new File(["x"], "x.pdf", { type: "application/pdf" })] }));
  } catch {
    return false;
  }
})();

function abrirLaudo(s) {
  laudoAtual = s;
  $("laudo-conteudo").replaceChildren(laudoHtml(s));
  $("laudo-compartilhar").hidden = !podeCompartilharArquivo;
  $("dlg-laudo").showModal();
}

function baixarPdf() {
  const a = el("a", { href: urlPdf(laudoAtual, true), download: "" });
  document.body.append(a);
  a.click();
  a.remove();
}

function abrirLink(href) {
  const a = el("a", { href, target: "_blank", rel: "noopener" });
  document.body.append(a);
  a.click();
  a.remove();
}

$("laudo-imprimir").onclick = async () => {
  const copia = laudoHtml(laudoAtual);
  $("impressao").replaceChildren(copia);
  // Espera as fotos carregarem, senão saem em branco no papel.
  await Promise.all([...copia.querySelectorAll("img")].map((i) => i.decode().catch(() => {})));
  window.print();
};
$("laudo-pdf").onclick = () => { baixarPdf(); recado("Baixando o laudo em PDF…"); };
$("laudo-email").onclick = () => {
  baixarPdf();
  const assunto = `Laudo de dermatoscopia · ${laudoAtual.paciente.nome}`;
  setTimeout(() => abrirLink(`mailto:?subject=${encodeURIComponent(assunto)}&body=${encodeURIComponent(textoLaudo(laudoAtual))}`), 400);
  recado("PDF baixado: anexe ao e-mail.");
};
$("laudo-whatsapp").onclick = () => {
  baixarPdf();
  abrirLink(`https://wa.me/?text=${encodeURIComponent(textoLaudo(laudoAtual))}`);
  recado("PDF baixado: anexe na conversa do WhatsApp.");
};
$("laudo-compartilhar").onclick = async () => {
  try {
    const resposta = await fetch(urlPdf(laudoAtual, true));
    if (!resposta.ok) throw new Error("Não foi possível gerar o PDF.");
    const arquivo = new File([await resposta.blob()], `laudo_${laudoAtual.id}.pdf`, { type: "application/pdf" });
    await navigator.share({ files: [arquivo], title: "Laudo de dermatoscopia", text: textoLaudo(laudoAtual) });
  } catch (er) {
    if (er.name !== "AbortError") recado(er.message);
  }
};
window.addEventListener("afterprint", () => $("impressao").replaceChildren());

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
  const via = estado?.dispositivo?.video === "udp" ? " (UDP)" : "";
  $("m-fps").textContent = quadrosNoSegundo ? `${quadrosNoSegundo} quadros/s${via}` : "–";
  quadrosNoSegundo = 0;
  if (usuario) atualizarAoVivo();
}, 1000);

/* -------------------------------------------------------------------- captura */
function atualizarBotao() {
  const ativa = estado?.captura?.ativa;
  const semPaciente = !$("cap-paciente").value;
  const b = $("capturar");
  b.disabled = pedindo || !servidorOk || !estado?.dispositivo?.conectado || Boolean(ativa) || semPaciente;
  b.textContent = ativa ? "Capturando…" : semPaciente ? "Escolha o paciente para iniciar" : "Iniciar captura";
}
$("cap-paciente").onchange = atualizarBotao;

function textoDaSessao() {
  const total = estado?.captura?.total ?? 5;
  const intervalo = estado?.captura?.intervalo_s ?? 2;
  if (!sessao) {
    return `Encoste na pele, ajuste o foco e inicie: ${total} fotos, uma a cada ${intervalo} s (${total * intervalo} s no total).`;
  }
  const de = sessao.paciente ? ` · ${sessao.paciente.nome}` : " · sem paciente (vincule na página do exame)";
  return ({
    capturando: `Mantenha firme. ${sessao.quadros.length} de ${sessao.total} fotos recebidas.`,
    analisando: "Fotos recebidas. A IA está analisando…",
    sem_ia: "Fotos salvas no servidor.",
    erro: "Fotos salvas, mas a análise falhou.",
    incompleta: `${sessao.mensagem} Tente de novo.`,
    concluida: "Captura e análise concluídas.",
  }[sessao.estado] ?? "") + de;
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

$("capturar").addEventListener("click", async () => {
  pedindo = true;
  atualizarBotao();
  mostrarErro("");
  try {
    const dados = {
      paciente_id: Number($("cap-paciente").value) || null,
      medico_id: Number($("cap-medico").value) || null,
      local_lesao: $("cap-local").value,
    };
    receberSessao(await api("/api/capturar", { method: "POST", json: dados }), true);
  } catch (e) {
    mostrarErro(e.message);
  } finally {
    pedindo = false;
    atualizarBotao();
  }
});

function desenharResultado() {
  const alvo = $("resultado");
  if (!sessao) {
    const aviso = {
      nao_instalada: "A IA ainda não foi instalada no servidor. As fotos são salvas e podem ser analisadas depois.",
      carregando: "Carregando a IA…", erro: `A IA não carregou: ${estado?.ia?.mensagem}`,
    }[estado?.ia?.estado];
    alvo.replaceChildren(el("p", { classe: "suave", texto: aviso ?? "Aparece aqui depois da captura." }));
    return;
  }
  const partes = blocoResultado(sessao);
  if (!["capturando", "analisando"].includes(sessao.estado)) {
    partes.push(el("a", { classe: "botao secundario", href: `#/exame/${sessao.id}`, texto: "Abrir exame: parecer e laudo" }));
  }
  alvo.replaceChildren(...partes);
}

function desenharCaptura() {
  $("captura-titulo").textContent = sessao ? `Captura de ${quando(sessao.criada_em)}` : "Nova captura";
  $("captura-texto").textContent = textoDaSessao();
  desenharQuadros();
  desenharResultado();
  atualizarBotao();
}

function receberSessao(nova, mostrar = false) {
  // Captura nova (inclusive pelo botão do aparelho) passa a ser a exibida.
  if (mostrar || nova.estado === "capturando" || sessao?.id === nova.id) sessao = nova;
  if (estado) {
    const ativa = estado.captura.ativa;
    if (nova.estado === "capturando") estado.captura.ativa = nova;
    else if (ativa?.id === nova.id) estado.captura.ativa = null;
  }
  desenharCaptura();
  const { aba, id } = rota();
  if (aba === "exame" && id === nova.id && $("exame-estado")) atualizarExame(nova);
  else recarregarPagina();
}

/* -------------------------------------------------------- ligação com o servidor */
let espera = 500;

function conectar() {
  if (ws && ws.readyState <= WebSocket.OPEN) return;
  const atual = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/visualizador`);
  ws = atual;
  atual.binaryType = "blob";
  atual.onopen = async () => {
    servidorOk = true;
    espera = 500;
    try {
      const e = await api("/api/estado");
      estado = e;
      $("endereco").textContent = e.url;
      if (e.captura.ativa) sessao = e.captura.ativa;
      else if (sessao) sessao = await api(`/api/sessoes/${sessao.id}`).catch(() => null);
      desenharCaptura();
    } catch (erro) {
      mostrarErro(erro.message);
    }
    atualizarAoVivo();
  };
  atual.onmessage = ({ data }) => {
    if (data instanceof Blob) return void desenhar(data);
    const msg = JSON.parse(data);
    if (msg.tipo === "estado") {
      estado = { ...msg.estado };
      atualizarAoVivo();
      if (!sessao) desenharCaptura();
    } else if (msg.tipo === "sessao") {
      receberSessao(msg.sessao);
    } else if (msg.tipo === "excluida") {
      if (sessao?.id === msg.id) {
        sessao = null;
        desenharCaptura();
      }
      recarregarPagina();
    }
  };
  atual.onclose = () => {
    if (ws !== atual) return;
    ws = null;
    servidorOk = false;
    if (!usuario) return; // saiu do sistema: não reconecta
    atualizarAoVivo();
    // Sem resposta do servidor ou acesso vencido: /api/eu decide.
    setTimeout(() => { if (usuario) api("/api/eu").then(conectar, (e) => { if (e.status !== 401) conectar(); }); }, espera);
    espera = Math.min(espera * 2, 5000);
  };
}

/* ---------------------------------------------------------------------- início */
(async () => {
  try {
    usuario = await api("/api/eu");
    await iniciarApp();
  } catch (e) {
    mostrarEntrada(e.status === 401 ? "" : e.message);
  }
})();
